"""Self-contained, synchronized local three-way player for verified same-take prints."""

import base64
import html
import io
import json
import re
from pathlib import Path

import numpy as np
import pyloudnorm as ln
import soundfile as sf
from audio_chain import amp, level
from mastering import peak
from studio import RATE, dump, load, local, need, newdir

TEMPLATE = Path(__file__).with_name("listen_studio.html")


def points(take, captions, moves, marks=None):
    start, end = take
    length = end - start
    lines = []
    for a, z, text in captions:
        if a < end and z > start:
            lines.append([max(0, a - start), min(z - start, length), str(text)])
    if marks is None:
        moments = [(r["start"] + r["end"]) * 0.5 for r in moves]
        focus = length * 0.36
        if moments:
            focus = min(moments, key=lambda a: abs(a - focus))
        centers = [min(3, length * 0.125), focus, length * 0.66, max(length - 4, length * 0.86)]
        titles = ["第一句", "校音处" if moments else "前半段", "后半段", "收尾"]
        marks = []
        for center, title in zip(centers, titles):
            span = min(length * 0.35, 7)
            lo = max(0, min(center - span * 0.49, length - span))
            marks.append([lo, lo + span, title])
    need(len(marks) == 4, "三版试听请指定四处选段")
    for a, z, label in marks:
        need(
            np.isfinite(a)
            and np.isfinite(z)
            and 0 <= a < z <= length + 0.0001
            and z - a > 0.25
            and isinstance(label, str)
            and 1 <= len(label.strip()) <= 10,
            "试听标记越界或名称过长",
        )
    return lines, marks


def render(dest, paths, poster, song, take, captions, moves, marks=None):
    frames = round((take[1] - take[0]) * RATE)
    need(RATE <= frames <= RATE * 120, "长音频使用分段 compare 试听")
    need(len(paths) == 3 and not dest.exists(), "需要三条独立声轨和全新的试听路径")
    tracks = []
    peaks = []
    for p in paths:
        x, sr = sf.read(local(p), always_2d=True, dtype="float32")
        need(
            sr == RATE and x.shape == (frames, 2) and np.isfinite(x).all(),
            "三条试听必须同起点、同长度、48 kHz 双声道",
        )
        track = level(x, -16.0)
        need(
            all(np.max(abs(v - track)) > 1e-5 for v in tracks), "两版声音没有可用差异，请勿重复展示"
        )
        peaks.append(peak(track))
        tracks.append(track)
    trim = min(1, amp(-1.25) / max(peaks))
    wav = []
    lufs = []
    meter = ln.Meter(RATE)
    for x in tracks:
        buf = io.BytesIO()
        sf.write(buf, x * trim, RATE, subtype="PCM_16", format="WAV")
        buf.seek(0)
        audio, rate = sf.read(buf)
        need(rate == RATE and len(audio) == frames, "内嵌音轨复查失败")
        lufs.append(round(float(meter.integrated_loudness(audio)), 3))
        wav.append(base64.b64encode(buf.getvalue()).decode())
    need(max(lufs) - min(lufs) < 0.03, "三轨响度未对齐")
    lines, marks = points(take, captions, moves, marks)
    values = np.array([np.mean(x**2) ** 0.38 for x in np.array_split(tracks[2], 164)])
    waves = np.round(np.clip(values / np.percentile(values, 99.6), 0.05, 1), 3).tolist()
    picture = local(poster).read_bytes()
    need(
        picture.startswith(b"\xff\xd8\xff") and len(picture) < 8 * 1024**2,
        "封面须为本次已校对的 JPEG",
    )

    def js(obj):
        return (
            json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            .replace("<", r"\u003c")
            .replace(">", r"\u003e")
        )

    values = {
        "TITLE": html.escape(song or "现场翻唱"),
        "DURATION": str(frames / RATE),
        "FRAMES": str(frames),
        "LYRICS": js(lines),
        "WAVE": js(waves),
        "SPANS": js(marks),
        "SOURCES": js(wav),
        "IMAGE": "data:image/jpeg;base64," + base64.b64encode(picture).decode(),
    }
    page = re.sub(
        r"@@([A-Z]+)@@", lambda m: values[m.group(1)], TEMPLATE.read_text(encoding="utf-8")
    )
    with dest.open("x", encoding="utf-8") as file:
        file.write(page)
    return {
        "player": str(dest),
        "samples": frames,
        "marks": marks,
        "LUFS": lufs,
        "note": "本文件含私人演唱录音和封面，不进发帖包。三个档位保持同一时钟。",
    }


def auto(work, output, title, brief, take, report):
    if report["quality"] != "studio" or report["samples"] / RATE > 120:
        return None
    files = [work / f for f in ("untreated.wav", "natural.wav", report["master"])]
    result = render(
        work / "三版同响度试听.html",
        files,
        output / "小红书封面.jpg",
        title,
        take,
        brief.get("captions", []),
        report["voices"][0]["moves"],
        brief.get("listen_marks"),
    )
    (work / "listening.json").write_text(dump(result), encoding="utf-8")
    return result["player"]


def make(a):
    folder = Path(a.work)
    report = load(folder / "audit.json")
    cfg = load(folder / "camera.json")
    need(report.get("quality") == "studio", "请选择录音棚级工作目录")
    take = cfg["take"]
    need(abs(take[0] - report["source_start"]) < 1 / RATE, "请勿混用不同时钟的工程")
    files = [folder / f for f in ("untreated.wav", "natural.wav", report["master"])]
    if a.previous_work:
        before = Path(a.previous_work)
        old = load(before / "audit.json")
        need(
            old["samples"] == report["samples"] and old["source_start"] == report["source_start"],
            "旧版时轴不符",
        )
        f, sr = sf.read(local(before / "untreated.wav"))
        r, rr = sf.read(files[0])
        need(
            sr == rr == RATE and f.shape == r.shape and np.max(abs(f - r)) < 1e-5,
            "两版原声控制不符",
        )
        need(
            old["master"] in ("polished.wav", "mix.wav")
            and old.get("quality", "natural") == "natural",
            "中间档只接收已核自然精修",
        )
        files[1] = before / old["master"]
    marks = [[float(l), float(r), text] for l, r, text in a.mark] if a.mark else None
    title = a.song or (
        load(folder / "result.json").get("title") if (folder / "result.json").exists() else ""
    )
    need(isinstance(title, str) or title is None, "歌名应是文本")
    output = newdir(a.out)
    data = render(
        output / "三版同响度试听.html",
        files,
        folder.parent / "preview/小红书封面.jpg",
        title,
        take,
        cfg.get("captions", []),
        report["voices"][0]["moves"],
        marks,
    )
    (output / "检查.json").write_text(dump(data), encoding="utf-8")
    return data
