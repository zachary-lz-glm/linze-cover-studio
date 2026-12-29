#!/usr/bin/env python3
"""Local, opt-in tools for Lin Ze's performance workflow. Paths are always local."""

import argparse
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import runtime as rt
from runtime import FACE_TASK, MODEL
from runtime import ROOT as RUNTIME
from runtime import executable as exe

BASE = Path(__file__).resolve().parent
RATE = 48000


def need(value, msg):
    if not value:
        raise ValueError(msg)


def local(p):
    path = Path(p).expanduser().resolve(strict=True)
    need(path.is_file(), f"需要本地常规文件 {path}")
    return path


def newdir(p):
    dest = Path(p).expanduser().absolute()
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    return dest


def load(p):
    return json.loads(
        local(p).read_text(encoding="utf-8-sig"),
        parse_constant=lambda s: need(False, "无效数值 " + s),
    )


def dump(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False, indent=2)


def call(cmd, data=None):
    p = subprocess.run([str(v) for v in cmd], input=data, capture_output=True, check=False)
    need(
        not p.returncode,
        p.stderr.decode(errors="replace")[-1100:] or f"进程退出 {p.returncode}",
    )
    return p.stdout


def seconds(arg):
    need(not isinstance(arg, bool), "时间需要用秒数或分秒表示")
    parts = str(arg).split(":")
    need(1 <= len(parts) <= 3, f"时间格式错误 {arg}")
    total = 0.0
    for i, n in enumerate(parts):
        t = float(n)
        need(
            math.isfinite(t)
            and t >= 0
            and (i == 0 or t < 60)
            and (i == len(parts) - 1 or n.isdigit()),
            f"无效时间 {arg}",
        )
        total = total * 60 + t
    return total


def window(args, duration):
    lo, hi = map(seconds, args) if args else (0.0, duration)
    need(
        0 <= lo < hi <= duration + 0.002,
        f"时间越界 {lo:g}–{hi:g}，片长 {duration:g} 秒",
    )
    return lo, min(hi, duration)


def probe(src):
    path = local(src)
    raw = json.loads(
        call(
            [
                exe("ffprobe"),
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-show_entries",
                "format=duration,start_time:stream=index,codec_type,codec_name,width,height,sample_aspect_ratio,avg_frame_rate,r_frame_rate,start_time,duration,color_transfer,color_space,color_primaries,pix_fmt,sample_rate,channels,channel_layout:stream_disposition=attached_pic:stream_side_data=rotation",
                "-of",
                "json",
                path,
            ]
        )
    )
    streams = raw["streams"]
    videos = [
        x
        for x in streams
        if x["codec_type"] == "video" and not x.get("disposition", {}).get("attached_pic")
    ]
    audio = [x for x in streams if x["codec_type"] == "audio"]
    result = {
        "container_start_s": float(raw["format"].get("start_time", 0)),
        "file": path.name,
        "duration": float(raw["format"]["duration"]),
        "audio": audio,
        "flags": [],
    }
    if len(audio) != 1:
        result["flags"].append(
            "无音轨" if not audio else "多路音轨，先核对每路内容和延时，stream 用绝对索引"
        )
    if videos:
        v = videos[0]
        rotation = next(
            (int(d["rotation"]) for d in v.get("side_data_list", []) if "rotation" in d),
            0,
        )
        w, h = v["width"], v["height"]
        if rotation % 180:
            w, h = h, w
        result.update(
            video=v,
            upright=[w, h],
            rotation=rotation,
            max_crop_width=round(min(w, h * 9 / 16), 1),
        )
        if v.get("color_transfer") in ("smpte2084", "arib-std-b67"):
            result["flags"].append("HDR 先作实际色彩管理")
        if v["avg_frame_rate"] != v["r_frame_rate"]:
            result["flags"].append("帧率不同，检查逐帧时间戳")
        if len(videos) > 1:
            result["flags"].append("多视频流，确认主机位")
    for stream in audio:
        origin = float(stream.get("start_time", result["container_start_s"]))
        reference = float(videos[0].get("start_time", 0)) if videos else result["container_start_s"]
        stream["relative_start_s"] = round(origin - reference, 7)
        if abs(origin) > 0.001 or abs(origin - reference) > 0.001:
            result["flags"].append(
                f"音轨 {stream['index']} 有非零起点。分析时钟从解码样本 0 开始，勿重复补偿容器时间戳"
            )
    return result


def read(src, span=None, stream=None, rate=RATE, channels=2):
    import numpy as np

    info = probe(src)
    tracks = [a for a in info["audio"] if stream is None or a["index"] == stream]
    need(len(tracks) == 1, "需指向唯一音轨。多轨源用 --stream 选择，或先按时间戳拆轨")
    lo, hi = window(span, info["duration"])
    # Seek in decoded audio, independent of packet PTS and codec priming.
    count = round((hi - lo) * rate)
    frame = round(lo * rate)
    filt = f"aresample={rate},atrim=start_sample={frame}:end_sample={frame + count},asetpts=N/SR/TB"
    data = call(
        [
            exe("ffmpeg"),
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            local(src),
            "-map",
            f"0:{tracks[0]['index']}",
            "-af",
            filt,
            "-ac",
            channels,
            "-ar",
            rate,
            "-f",
            "f32le",
            "pipe:1",
        ]
    )
    z = np.frombuffer(data, dtype="<f4").reshape(-1, channels)
    need(len(z) > 0 and np.isfinite(z).all(), "无有效音频数据")
    return z


REVIEW = rt.vpython("review")


def extra(payload):
    need(
        REVIEW.is_file(),
        "缺少可选复核环境，先用内置诊断和人工核对。见 references/tools.md",
    )
    env = dict(os.environ, PYTHONUTF8="1", PYTHONNOUSERSITE="1")
    env.setdefault("NUMBA_CACHE_DIR", str(RUNTIME / "review/cache/numba"))
    env.setdefault("MPLCONFIGDIR", str(RUNTIME / "review/cache/mpl"))
    env.setdefault("NUMBA_NUM_THREADS", "1")
    proc = subprocess.run(
        [str(REVIEW), "-B", str(BASE / "review_worker.py")],
        input=dump(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        env=env,
    )
    if not proc.stdout:
        raise ValueError("可选复核未完成 " + proc.stderr[-350:])
    parsed = json.loads(proc.stdout)
    need(
        proc.returncode == 0 and "result" in parsed,
        parsed.get("error", "可选复核不可用"),
    )
    return parsed["result"]


def doctor():
    import matte_runtime
    import picture_setup
    import voicekit

    versions = {}
    for n in ("ffmpeg", "ffprobe"):
        try:
            versions[n] = call([exe(n), "-version"]).decode().splitlines()[0]
        except (OSError, ValueError):
            versions[n] = None
    mods = {
        n: importlib.util.find_spec(n) is not None
        for n in [
            "numpy",
            "scipy",
            "pyloudnorm",
            "parselmouth",
            "soundfile",
            "cv2",
            "PIL",
        ]
    }
    dep = rt.vpython("separation")
    cached = rt.verified(MODEL / rt.VOICE, rt.VOICE)
    ok = False
    if dep.is_file():
        ok = (
            subprocess.run(
                [
                    str(dep),
                    "-B",
                    "-c",
                    'import importlib.util as u;assert all(u.find_spec(m) for m in ("demucs","torch","torchaudio","soundfile"))',
                ],
                stderr=subprocess.DEVNULL,
                check=False,
            ).returncode
            == 0
        )
    packages = {}
    if REVIEW.is_file():
        status = subprocess.run(
            [
                str(REVIEW),
                "-B",
                "-c",
                "import importlib.metadata as m,json;print(json.dumps({d.metadata['Name'].lower():d.version for d in m.distributions() if d.metadata['Name'].lower() in ('librosa','pysubs2','mediapipe')}))",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if status.returncode == 0:
            packages = json.loads(status.stdout)
    try:
        encoders = call([exe("ffmpeg"), "-hide_banner", "-encoders"]).decode(errors="replace")
        filters = call([exe("ffmpeg"), "-hide_banner", "-filters"]).decode(errors="replace")
    except (ValueError, OSError):
        encoders = filters = ""
    missing = [
        item
        for item in (
            "aac",
            "libx264",
            "ebur128",
            "freezedetect",
            "blackdetect",
            "select",
            "showinfo",
            "scale",
            "atrim",
        )
        if not re.search(r"\b" + item + r"\b", encoders + "\n" + filters)
    ]
    detector = rt.verified(rt.asset(rt.DETECTOR), rt.DETECTOR)
    face = rt.verified(FACE_TASK, rt.LANDMARKER)
    core = bool(all(versions.values()) and all(mods.values()) and not missing)
    import bundled

    try:
        vendor_files = sorted(bundled.inventory())
    except (ValueError, OSError):
        vendor_files = []
    checks = {
        "一键试剪组件": bool(vendor_files),
        "媒体与混音": core,
        "人声分离": ok and cached,
        "元音复核": "librosa" in packages,
        "字幕核对": "pysubs2" in packages,
        "人像细节": face and "mediapipe" in packages,
        "跨平台选帧": detector and mods["cv2"],
        "中文字体": rt.verified(rt.asset(rt.FONT), rt.FONT),
        "片头与歌词字体": all(
            (rt.HERE.parent / "assets/performance" / f).is_file()
            and rt.sha(rt.HERE.parent / "assets/performance" / f) == h
            for f, h in rt.PERFORMANCE_PINS.items()
        ),
    }
    return {
        "release": rt.RELEASE,
        "recording_quality": "studio",
        "vocal_tools": voicekit.status(),
        "picture_tools": picture_setup.status(),
        "temporal_matte": matte_runtime.status(),
        "setup": "personal" if rt.OWNER else "portable",
        "readiness": checks,
        "unavailable": [k for k, v in checks.items() if not v],
        "next": "用 selftest 核验实跑结果"
        if all(checks.values())
        else "按安装说明修复缺项。只使用通过复核的部分。",
        "vision": rt.has_vision(),
        "missing_ffmpeg_features": missing,
        "review_packages": packages,
        "bundled_files": vendor_files,
        "core_ready": core,
        "python": sys.executable,
        "tools": versions,
        "modules": mods,
        "separation_runtime": ok,
        "cached_htdemucs": cached,
        "offline_only": True,
        "optional_review_interpreter": REVIEW.is_file(),
        "local_landmarker_model": face,
    }


def cli():
    p = argparse.ArgumentParser(description="林泽翻唱工作室 · 按需调用，不联网、不覆盖既有输出")
    cmds = p.add_subparsers(dest="action", required=True)

    def cmd(key, doc):
        return cmds.add_parser(key, help=doc, description=doc)

    cmd("doctor", "只读检查本机工具及分轨条件")
    q = cmd("compare-runs", "复核两次 onecut 的输入、时间轴、参数和音画数据")
    q.add_argument("left")
    q.add_argument("right")

    q = cmd("selftest", "以校准信号实测本机能力，不读用户作品、不生成成片")
    q.add_argument("--install-progress", action="store_true", help=argparse.SUPPRESS)
    q.add_argument("--require-studio", action="store_true", help="要求声音与画面增强组件全部就绪")
    q.add_argument("--core-only", action="store_true", help="只验证基础工具")

    q = cmd("review-plan", "只读 audit.json，检查选段和试听窗口是否包含实际记录的校音位置")
    q.add_argument("audit")
    q.add_argument("--take", nargs=2, type=seconds, metavar=("START", "END"), help="分轨内选段起止")
    q.add_argument(
        "--window",
        nargs=2,
        type=seconds,
        action="append",
        metavar=("START", "END"),
        help="相对本选段的试听起止，可重复",
    )

    def source(q, audio=True):
        q.add_argument("source")
        q.add_argument("--range", dest="span", metavar=("START", "END"), nargs=2, type=seconds)
        if audio:
            q.add_argument("--stream", type=int, help="ffprobe 音频绝对索引")

    q = cmd("peek", "读取本地原片一帧或短音频至管道，禁止直接输出到终端")
    q.add_argument("source")
    q.add_argument("--stream", type=int)
    modes = q.add_mutually_exclusive_group(required=True)
    modes.add_argument("--frame", type=seconds)
    modes.add_argument("--audio", nargs=2, type=seconds)

    def out(q):
        q.add_argument("--out", required=True, help="新的独立输出目录")

    def repertoire(q):
        q.add_argument("--library", help="已授权的本地曲库目录")
        q.add_argument("--index", help="可选的 go-music-dl 本地索引 SQLite 快照")
        q.add_argument("--song")
        q.add_argument("--artist", default="")
        q.add_argument("--version", default="")

    q = cmd("screening", "将同一时轴的旧版与新版做成本地可切换的双画面对照")
    q.add_argument("previous")
    q.add_argument("current")
    q.add_argument("--mark", action="append", nargs=2, metavar=("SECOND", "LABEL"))
    out(q)
    q = cmd("onecut", "从本地原片一键生成连续竖屏试片、双封面与验收记录")
    source(q, audio=False)
    repertoire(q)
    out(q)
    q.add_argument("--brief", help="已听审的原片时码和参数 JSON，可省略")
    q.add_argument("--cache", help="同版 onecut 的 work/stems，核对原片与采样后复用")
    q.add_argument("--reference", help="只作分析的本地参考文件")
    q.add_argument("--ref-range", nargs=2, type=seconds, metavar=("START", "END"))

    q.add_argument(
        "--quality",
        choices=["live", "natural", "studio"],
        help="默认 studio 录音棚精修。live 只统一响度和渐变，natural 保留原自然精修链路",
    )
    q.add_argument(
        "--visual",
        choices=["auto", "performance", "classic"],
        help="自动根据单人横片选现场构图，classic 保留旧版剪辑和排字",
    )
    q.add_argument(
        "--portrait",
        choices=["auto", "gpupixel", "local", "off"],
        help="默认按可信度分区修饰。off 保留运镜，不修饰脸部",
    )
    q.add_argument("--lock-audio", help="仅改画面，复制已审同段 H.264/AAC 成片音轨。需锁定原片区间")
    q.add_argument("--pitch-engine", choices=["auto", "linked", "signalsmith", "opentune"])
    q.add_argument(
        "--verify-host",
        action="store_true",
        help="有校音点时复验 OpenTune 撤销、恢复和重开",
    )
    q.add_argument(
        "--audio-only",
        action="store_true",
        help="同一原片区间只出无损母带与复核记录，不改变画面",
    )

    q = cmd("listen-studio", "把录音棚工程三个同轴档位做成本地对听页")
    q.add_argument("work", help="onecut 输出的 work 目录")
    q.add_argument("--song", help="显示歌名，旧工程需要时补充")
    q.add_argument("--previous-work", help="只用相同取段和相机原声的原自然版作为 B")
    q.add_argument(
        "--mark",
        action="append",
        nargs=3,
        metavar=("FROM", "TO", "LABEL"),
        help="四组，成片秒数",
    )
    out(q)

    q = cmd("open-project", "新开 OpenTune 并另存可编辑的工作副本，保留原始工程")
    q.add_argument("project", help="上次生成的单轨人声 .otproj 工程")
    out(q)

    q = cmd("opentune", "独立分离人声进入本地 OpenTune，按已听审元音导出局部修音")
    q.add_argument("source", help="已确认的独唱分轨 WAV / FLAC / AIFF")
    q.add_argument("--edits", help="控制点数组，时间相对本段人声起点，省略只建工程")
    q.add_argument("--verify", action="store_true", help="撤销、恢复、重开与二次渲染核对")
    out(q)

    q = cmd("find-song", "按歌名、歌手和版本只读搜索本地曲库")
    repertoire(q)
    q = cmd("reference", "对照用户提供的原版，逐帧分析能量，分段核对两次演唱的时码")
    source(q, audio=False)
    repertoire(q)
    q.add_argument("--reference", help="本地音频或含音轨的视频")
    q.add_argument("--ref-range", nargs=2, type=seconds, metavar=("START", "END"))
    q.add_argument(
        "--isolate",
        action="store_true",
        help="另用两路人声交叉核验，需 --out 保存私人工程",
    )
    q.add_argument("--context", nargs=2, type=seconds, help="允许辅助辨认重复段的整首原片范围")
    q.add_argument("--out", help="另存私人帧表和摘要")
    q = cmd("inspect", "只读探测。加 --measure 检查电平、相位和分段动态")
    source(q)
    q.add_argument("--measure", action="store_true")
    q = cmd(
        "bus-check",
        "只读核对限幅前预混与指定分轨；可查伴奏自带垫音与已对齐参考的相关性",
    )
    q.add_argument("mix")
    for name in ["lead", "music", "room", "pad", "reference"]:
        q.add_argument("--" + name, required=name in ("lead", "music"))
    q.add_argument("--range", dest="span", nargs=2, type=seconds, required=True)
    q = cmd("align", "只读比对现场与提供的伴奏，用多个独立锚点检查版本和时钟差")
    source(q)
    q.add_argument("backing")
    q.add_argument("--fine", action="store_true", help="在可用锚点另做短窗瞬态复核")
    q = cmd("split", "用已缓存的本地 Demucs 拆主唱群与乐器，时间从选区 0 秒开始")
    source(q)
    out(q)
    q = cmd("pitch", "只读分析已隔离的单人声，列出可复听的基频区间")
    source(q)
    q.add_argument("--floor", type=float, default=75)
    q.add_argument("--ceiling", type=float, default=750)
    q = cmd("vowel", "只读复核同一稳定元音，比较三个版本共同可靠帧。不修改录音")
    q.add_argument("source")
    q.add_argument("--after")
    q.add_argument("--reference")
    q.add_argument("--ref-time", type=seconds)
    q.add_argument("--range", nargs=2, type=seconds, dest="span", required=True)
    q.add_argument("--limits", nargs=2, type=float, default=[75, 750])
    q = cmd("subtitles", "检查成片字幕事件、时间和拟用于发帖的短句，仅读取")
    q.add_argument("path")
    q.add_argument("--duration", type=seconds)
    q.add_argument("--quote", dest="quotes", action="append", default=[])
    q = cmd(
        "post",
        "只读查看双平台文案风险与实唱引句。仅显式指定 --out 时复制既有文件到本地发帖包",
    )
    q.add_argument("recipe")
    q.add_argument("--verify", action="store_true", help="只读核对两平台已定视频和封面")
    q.add_argument(
        "--lock",
        help="已听看核对的本地 --verify JSON，绑定视频/封面/字幕，改文案不会改变素材指纹",
    )
    q.add_argument("--out", help="新的本地发帖包目录，须和 --lock 一起用")
    q = cmd("mix", "按已听审的逐段参数制作等长的混音与自然修音 WAV")
    q.add_argument("recipe")
    out(q)
    q = cmd("revision", "对照上一版和新版无损母带，检查改动越界、受影响时长及锁定画面")
    q.add_argument("previous")
    q.add_argument("current")
    q.add_argument(
        "--allow",
        nargs=2,
        action="append",
        default=[],
        metavar=("START", "END"),
        type=seconds,
    )
    q.add_argument("--margin", type=float, default=0.0)
    q.add_argument("--epsilon", type=float, default=1e-6)
    q.add_argument("--video", nargs=2, metavar=("OLD", "NEW"))
    q = cmd("compare", "在相同时间轴、相同响度下切换两至五条声音，按实际变量标注")
    q.add_argument("files", nargs="+", metavar="WAV")
    q.add_argument("--labels", nargs="+", help="按顺序标注真实内容，例 上版 只换混音 本轮细修")
    q.add_argument("--range", dest="span", nargs=2, type=seconds, required=True)
    out(q)
    for k, txt in [
        ("plan", "验证取景、连续时间、字幕与保护区，仅读取"),
        ("render", "根据已核对的分镜从单一原片重构竖屏，需同段 WAV"),
    ]:
        q = cmd(k, txt)
        q.add_argument("recipe")
        if k == "render":
            out(q)
    q = cmd("portraits", "只读提名封面候选。支持 Vision 和跨平台 YuNet")
    q.add_argument("source")
    q.add_argument("--range", dest="span", nargs=2, type=seconds)
    q.add_argument("--engine", choices=["auto", "vision", "yunet"], default="auto")
    q.add_argument("--step", type=float, default=0.85)
    q.add_argument("--box", nargs=4, type=float)
    q.add_argument(
        "--details",
        action="store_true",
        help="对候选帧增加 MediaPipe 眨眼、开口与遮挡复核提示",
    )
    q.add_argument("--limit", type=int, default=16, help="单个时段保留的技术候选上限")
    q.add_argument(
        "--moment",
        nargs=3,
        metavar=("NAME", "START", "END"),
        action="append",
        help="分别查看起唱前、间奏、落麦等时段，可重复。仍须属于本首。",
    )
    q = cmd("sheets", "按指定曲目区间取带时码候选表情与动作检查表")
    source(q, audio=False)
    out(q)
    q.add_argument("--step", type=float, default=1.0)
    q.add_argument("--box", nargs=4, type=float, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    q = cmd("check", "只读检查已有成片、交付音轨与同段原声的时间关系")
    q.add_argument("film")
    q.add_argument("--master")
    q.add_argument("--source")
    q.add_argument("--start", type=seconds)
    q.add_argument("--stream", type=int)
    q = cmd("conform", "按复听确认的多点时标校准用户提供的同版伴奏，绝不外推或补段")
    q.add_argument("recipe")
    out(q)
    a = p.parse_args()
    if a.action == "screening":
        from screening import screening

        return screening(a)
    if a.action == "listen-studio":
        from listen_studio import make

        return make(a)
    if a.action == "open-project":
        from opentune import open_copy

        return open_copy(a)
    if a.action == "opentune":
        from mastering import standalone

        return standalone(a)
    if a.action == "onecut":
        from onecut import build

        return build(a)
    if a.action == "find-song":
        from reference import lookup

        need(a.library and a.song, "需指定 --library 与 --song")
        return lookup(a.library, a.song, a.artist, a.version, a.index)
    if a.action == "reference":
        from reference import analyze

        need(not a.isolate or a.out, "分离需指定新的私人目录 --out")
        return analyze(a)
    if a.action == "review-plan":
        from review_plan import review_plan

        return review_plan(a)
    if a.action == "compare-runs":
        from run_check import compare

        return compare(a.left, a.right)
    if a.action == "doctor":
        return doctor()
    if a.action == "selftest":
        from selftest import validate

        need(not (a.core_only and a.require_studio), "不能同时只验基础工具并要求增强组件")
        report = validate(a.core_only)
        need(
            not a.require_studio or report["studio_extensions"],
            "增强组件未配齐，请查看 doctor 后通过 --studio 重试",
        )
        return report
    if a.action == "peek":
        need(not sys.stdout.isatty(), "请将二进制输出交给可见或可听的本地工具管道")
        if a.frame is not None:
            info = probe(a.source)
            need(
                "video" in info and a.frame < info["duration"] and a.stream is None,
                "检查视频时码或参数",
            )
            packet = call(
                [
                    exe("ffmpeg"),
                    "-v",
                    "error",
                    "-nostdin",
                    "-protocol_whitelist",
                    "file,pipe",
                    "-ss",
                    a.frame,
                    "-i",
                    local(a.source),
                    "-map",
                    f"0:{info['video']['index']}",
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale='min(1280,iw)':-2",
                    "-c:v",
                    "mjpeg",
                    "-q:v",
                    "2",
                    "-f",
                    "image2pipe",
                    "pipe:1",
                ]
            )
        else:
            import io

            import soundfile as sf

            need(0 < a.audio[1] - a.audio[0] <= 15, "每次取最多 15 秒")
            stream = io.BytesIO()
            sf.write(
                stream,
                read(a.source, a.audio, a.stream, 24000),
                24000,
                format="WAV",
                subtype="PCM_16",
            )
            packet = stream.getvalue()
        need(packet, "没有足够的数据")
        sys.stdout.buffer.write(packet)
        return None
    if a.action == "vowel":
        return extra({"mode": "voice", **vars(a)})
    if a.action == "subtitles":
        return extra({"mode": "subtitles", **vars(a)})
    if a.action == "bus-check":
        from source_check import bus_check

        return bus_check(a)
    if a.action == "inspect":
        info = probe(a.source)
        if a.span:
            window(a.span, info["duration"])
        if a.measure:
            from listening import stats

            info["measurement"] = stats(read(a.source, a.span, a.stream))
        return info
    if a.action in ("align", "pitch", "split"):
        from listening import analyze

        return analyze(a)
    if a.action == "conform":
        from audio_chain import conform

        return conform(a)
    if a.action == "post":
        from posting import posting

        return posting(a)
    if a.action == "mix":
        from audio_chain import mix

        return mix(a)
    if a.action == "revision":
        from revision import revision

        return revision(a)
    if a.action == "compare":
        from audio_chain import compare

        return compare(a)
    if a.action in ("plan", "render", "sheets", "portraits"):
        from camera import camera

        result = camera(a)
        if a.action == "portraits" and a.details and result["candidates"]:
            try:
                need(len(result["candidates"]) <= 40, "先缩小到 40 张或以内再查细节")
                need(
                    rt.verified(FACE_TASK, rt.LANDMARKER),
                    "人像模型缺失或版本不匹配，请检查工作室安装",
                )
                rows = extra(
                    {
                        "mode": "details",
                        "model": str(FACE_TASK),
                        "source": a.source,
                        "rows": result["candidates"],
                    }
                )
                for candidate, hints in zip(result["candidates"], rows, strict=True):
                    need(hints["time"] == candidate["time"], "候选时码不一致")
                    candidate["detail"] = hints
                result["detail_note"] = "眨眼、开口为复看提示，不用于身份识别、审美评分或自动淘汰。"
            except (OSError, ValueError) as e:
                result["detail_unavailable"] = str(e)
        return result
    from qc import check

    return check(a)


if __name__ == "__main__":
    py = rt.vpython("core")
    if py.is_file() and Path(sys.prefix).resolve() != py.parents[1].resolve():
        args = [
            str(py),
            "-E",
            "-s",
            "-X",
            "utf8",
            "-B",
            str(BASE / "studio.py"),
            *sys.argv[1:],
        ]
        if os.name == "nt":
            sys.exit(subprocess.call(args))
        os.execv(str(py), args)
    if os.name == "nt":
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        obj = cli()
        if obj is None:
            sys.exit(0)
        print(dump(obj))
        if obj.get("status") == "fail":
            sys.exit(1)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        ImportError,
        RuntimeError,
        ArithmeticError,
    ) as e:
        print(dump({"error": str(e), "type": type(e).__name__}), file=sys.stderr)
        sys.exit(2)
