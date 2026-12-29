"""Real local calibration, no access to artists' source files or to the network."""

import json
import re
import sys
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import runtime as rt
import soundfile as sf
from studio import FACE_TASK, RATE, call, doctor, exe, extra, need, read


def verify_versions(core_only):
    """Check the full set of runtime pins, not optional packages in an editor or global Python."""
    if rt.OWNER:
        key = "mac"
    else:
        key = rt.platform_key()
    groups = json.loads((rt.HERE / "locks" / f"{key}.json").read_text(encoding="utf-8"))
    result = {}
    mismatches = []
    for section in ["core"] if core_only else ["core", "review", "separation"]:
        path = rt.vpython(section)
        info = json.loads(
            call(
                [
                    path,
                    "-I",
                    "-B",
                    "-c",
                    'import sys,json,importlib.metadata as m;print(json.dumps([sys.version.split()[0],{x.metadata["Name"]:x.version for x in m.distributions()}]))',
                ]
            )
        )
        prefix = "3.11." if section == "separation" else "3.12."
        if not info[0].startswith(prefix):
            mismatches.append(f"{section} Python {info[0]}")
        found = {re.sub(r"[-_.]+", "-", k.lower()): v for k, v in info[1].items()}
        for pin in groups[section]:
            name, version = pin.split("==")
            if section == "separation" and key != "mac" and name in ("torch", "torchaudio"):
                version += "+cpu"
            if found.get(name) != version:
                mismatches.append(section + " " + name + " 需要 " + version)
        result[section] = {"python": info[0], "packages": len(groups[section])}
    need(not mismatches, "依赖版本不匹配 " + "、".join(mismatches[:6]))
    return result


def step(label):
    if "--install-progress" in sys.argv:
        print("      · " + label, file=sys.stderr, flush=True)


def validate(core_only=False):
    step("正在加载声音工具与编码器")
    from audio_chain import correct, process
    from camera import title
    from frame_scan import detector
    from listening import analyze, stats
    from posting import check_copy

    status = doctor()
    must = (
        ["媒体与混音", "跨平台选帧", "中文字体", "一键试剪组件"]
        if core_only
        else list(status["readiness"])
    )
    missing = [name for name in must if not status["readiness"][name]]
    need(
        not missing,
        "尚未就绪 " + "、".join(missing) + "。请从完整安装包重试，详情见 doctor",
    )
    checks = {"运行依赖": verify_versions(core_only)}
    # Exercise the actual filters and codecs, writing only to the null muxer.
    call(
        [
            exe("ffmpeg"),
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=160x90:r=25:d=0.4",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo:d=0.4",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            "-vf",
            "showinfo,blackdetect,freezedetect",
            "-af",
            "ebur128=peak=true",
            "-f",
            "null",
            "-",
        ]
    )
    checks["编解码"] = status["tools"]
    step("正在测试选帧、中文字体、局部校音与混音")
    face = detector()
    _, boxes = face.detect(np.zeros((320, 320, 3), dtype="uint8"))
    need(boxes is None or not len(boxes), "空白画面误检")
    glyph, _ = title("中文排版测试", None if not rt.OWNER else str(rt.asset(rt.FONT)))
    need(float(glyph.max()) > 0.45, "配套字体无法排版")
    checks["选帧与文字"] = "YuNet 和中文排版可用"
    step("正在核对内置原包、分区模型和空间处理")
    from acoustics import reflected
    from bundled import activate
    from stage import Performer, Stage, words

    activate()
    from scenedetect import AdaptiveDetector, FrameTimecode
    from tinytag import TinyTag

    black = np.zeros((192, 192, 3), dtype="uint8")
    live = Stage({"look": "live"}, (0.0, 2.0))
    ramp = np.tile(np.arange(192, dtype=np.uint8)[None, :, None], (192, 1, 3))
    sample = live.apply(ramp, 0.0, True)
    need(
        live.person is None
        and sample.shape == ramp.shape
        and np.array_equal(sample, live.apply(ramp, 0.5, False))
        and not np.array_equal(ramp, sample),
        "整幅自然调色未通过",
    )
    checks["现场调色"] = "整幅色表与固定光场，两帧一致，未使用人物遮罩"
    mask = Performer().mask(black)
    need(mask.shape == (192, 192) and np.isfinite(mask).all(), "人物模型无法运行")
    need(
        not AdaptiveDetector().process_frame(FrameTimecode(0, fps=30.0), black),
        "切镜初帧异常",
    )
    need(float(words("字幕")[0].max()) > 0.45, "字幕排版异常")
    noise = np.random.default_rng(27).normal(0, 0.03, (RATE, 2)).astype("float32")
    wet = reflected(noise)
    need(wet.shape == noise.shape and np.isfinite(wet).all(), "WPE 形状或数值异常")
    checks["内置组件"] = {
        "原包与许可": len(status["bundled_files"]),
        "已调用": "PP-HumanSeg、PySceneDetect、NARA-WPE、TinyTag",
    }
    with TemporaryDirectory(prefix="linze-test-") as tmp:
        folder = Path(tmp)
        source = folder / "校准 1.wav"
        times = np.arange(2 * RATE) / RATE
        x = np.repeat((0.18 * np.sin(2 * np.pi * 227 * times))[:, None], 2, axis=1).astype(
            "float32"
        )
        sf.write(source, x, RATE, subtype="FLOAT")
        need(TinyTag.get(source).channels == 2, "本地曲库读标失败")
        wave = read(source)
        need(wave.shape == x.shape and np.abs(x - wave).max() < 1e-6, "双声道解码有误")
        eq = process(wave, {"eq": [[227, 1.1, -2.0]], "dynamic_bands": [[180, 280, -20, 1.2]]})
        need(stats(eq)["LUFS"] < stats(wave)["LUFS"] - 1, "EQ 或响度测量异常")
        tuned, audit = correct(
            wave,
            [
                {
                    "start": 0.4,
                    "end": 1.6,
                    "solo": True,
                    "why": "校准信号",
                    "shape": "pchip",
                    "curve": [[0.6, 18], [1.4, 18]],
                }
            ],
        )
        move = audit[0]["measured_median_change_cents"]
        quiet = (times < 0.4) | (times >= 1.6)
        need(
            14 <= move <= 21 and np.array_equal(wave[quiet], tuned[quiet]),
            "校音幅度或保护区异常",
        )
        checks["限定区间校音"] = {"目标音分": 18, "实测音分": move, "区外改变采样数": 0}
        if not core_only:
            step("正在检查字幕时码和人像模型")
            srt = folder / "字幕.srt"
            srt.write_text("1\n00:00:00,100 --> 00:00:01,400\n字幕核对\n", encoding="utf-8")
            result = extra(
                {
                    "mode": "subtitles",
                    "path": str(srt),
                    "duration": 2,
                    "quotes": ["字幕核对"],
                }
            )
            need(result["quote_ranges_s"] == [[[0.1, 1.4]]], "字幕时码不符")
            checks["字幕"] = "已定位测试短句"
            face_result = extra({"mode": "load_test", "model": str(FACE_TASK)})
            need(face_result["blank_faces"] == 0, "人像模型异常")
            checks["人像细节"] = "MediaPipe 已运行"
            step("正在用 pYIN 复核基频，首次运行需准备计算缓存")
            p = extra(
                {
                    "mode": "voice",
                    "source": str(source),
                    "span": [0.2, 0.95],
                    "limits": [100, 480],
                }
            )
            hz = p["tracks"]["before"]["median_hz"]
            need(abs(hz - 227) < 3, "pYIN 复核超出校准容差")
            checks["元音复核_Hz"] = hz
            step("正在用 HTDemucs 分离校准信号并检查回加结果")
            out = folder / "separated"
            analyze(Namespace(action="split", source=source, span=None, stream=None, out=out))
            vocals, rate = sf.read(out / "vocals.wav")
            bed, rate2 = sf.read(out / "bed.wav")
            need(
                rate == rate2 == RATE and vocals.shape == bed.shape == x.shape,
                "分离时长异常",
            )
            err = float(np.abs(vocals + bed - x).max())
            need(err < 1e-6, "分离轨相加异常")
            checks["HTDemucs回加最大绝对误差"] = err
    if not core_only:
        voice = status["vocal_tools"]
        picture = status["picture_tools"]
        if picture["gpupixel"]:
            import picture_setup

            step("正在往返测试 GPUPixel 和姿态模型")
            picture_setup.verify()
            checks["GPUPixel"] = picture_setup.LIB_HASH[:12]
        if picture["pose"]:
            import picture_setup

            code = """import sys,mediapipe as mp,numpy as np
from mediapipe.tasks.python import vision
with open(sys.argv[1],"rb") as f:
    opts=vision.PoseLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_buffer=f.read()))
with vision.PoseLandmarker.create_from_options(opts) as model:
    result=model.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=np.zeros((288,288,3),np.uint8)))
    if result.pose_landmarks:raise ValueError("空白图误检")
"""
            call(
                [
                    rt.vpython("review"),
                    "-I",
                    "-B",
                    "-c",
                    code,
                    picture_setup.original(picture_setup.POSE_NAME),
                ]
            )
            checks["姿态模型"] = "已加载并通过空白帧检查"
        matte = all(status["temporal_matte"].values())
        if matte:
            import matte_runtime

            matte_runtime.verify()
            checks["RVM 连续两帧"] = matte_runtime.MODEL_HASH[:12]
        enhanced = (
            matte
            and all(voice[k] for k in ("host", "signalsmith", "archive", "inference_environment"))
            and picture["pose"]
            and picture["gpupixel"]
        )
        if enhanced:
            import voicekit

            node = voicekit.host_check()
            call([node, voicekit.SERVER, "--help"])
            call(
                [
                    rt.vpython("vocal"),
                    "-I",
                    "-B",
                    "-c",
                    "import torch,torchaudio,torchcrepe,torchfcpe",
                ]
            )
            checks["修音扩展"] = "原件、模型环境、宿主签名与 MCP 入口通过。实际编辑看演唱工程记录。"
    check_copy("xhs", {"title": "试音", "text": "", "tags": ["试音"]}, "试音")
    try:
        check_copy("xhs", {"title": "试音", "tags": ["现场", "现场"]}, "试音")
    except ValueError:
        checks["发帖校对"] = "允许纯话题正文，拦截重复标签"
    else:
        raise ValueError("话题检查异常")
    return {
        "status": "passed",
        "release": rt.RELEASE,
        "scope": "core" if core_only else "full",
        "studio_extensions": False if core_only else bool(enhanced),
        "checks": checks,
        "note": "校准确认工具能运行。真实音色、口型、封面和文案仍需随素材验收。",
    }
