"""Opt-in read-only diagnostics. All samples, crops and face landmarks stay in memory."""

import json
import math
import sys

import numpy as np

from studio import call, dump, exe, local, need, probe, read


def f0(audio, rate, low, high):
    import librosa

    # Segment boundaries must be on a common time axis; pYIN cannot align lyrics.
    size = max(1280, math.ceil(rate * 3 / low / 2) * 2)
    need(len(audio) >= size + 4 * 80, "区间太短。加上元音前后约 0.15 秒再复查")
    hz, voiced, p = librosa.pyin(
        audio, fmin=low, fmax=high, sr=rate, frame_length=size, hop_length=80, center=False
    )
    return hz, voiced & np.isfinite(hz) & (p >= 0.35), p


def pitch_review(req):
    low, high = req["limits"]
    need(45 <= low < high <= 1600, "复听时先核对人声音域")
    a, b = req["span"]
    need(0.12 <= b - a <= 30, "请选择 0.12 到 30 秒同一乐句")
    sr = 16000
    entries = [("before", req["source"], a)]
    if req.get("after"):
        entries.append(("after", req["after"], a))
    if req.get("reference"):
        offset = req.get("ref_time")
        entries.append(("reference", req["reference"], a if offset is None else offset))
    else:
        need(req.get("ref_time") is None, "没有参考文件")
    estimates = {}
    problems = []
    for name, path, t in entries:
        x = read(path, [t, t + (b - a)], rate=sr)
        need(abs(len(x) - round(sr * (b - a))) <= 2, "解码后片段不足，检查各轨时钟原点")
        if np.linalg.norm(x.sum(axis=1)) < 0.45 * np.linalg.norm(x):
            problems.append(name + " 左右相消，先检查声道再判断音高")
        estimates[name] = f0(x.mean(axis=1), sr, low, high)
    n = min(len(row[0]) for row in estimates.values())
    both = np.logical_and.reduce([v[:n] for _, v, _ in estimates.values()])
    count = int(both.sum())
    data = {
        "seconds": [a, b],
        "engine": "librosa.pyin",
        "hop_ms": 5,
        "common_frames": count,
        "total_frames": n,
        "common_fraction": round(count / n, 3),
        "tracks": {},
        "warnings": problems,
    }
    if count < 8 or count / n < 0.45:
        problems.append("同一位置的可靠有声帧不足。先查单唱、串音与实唱时差，不输出偏差结论。")
        data["status"] = "review"
        return data
    clean = {k: f[:n][both] for k, (f, _, _) in estimates.items()}
    for name, values in clean.items():
        cents = 1200 * np.log2(values / np.median(values))
        lo, hi = np.percentile(cents, [10, 90])
        data["tracks"][name] = {
            "median_hz": round(float(np.median(values)), 2),
            "span_cents": round(float(hi - lo), 1),
        }
        if hi - lo > 105 or np.any(abs(np.diff(cents)) > 900):
            problems.append(name + " 含换音、滑音或八度歧义，缩小到同一元音复查")
    if "after" in clean:
        base = data["tracks"]["before"]["span_cents"]
        if base >= 14 and data["tracks"]["after"]["span_cents"] < base * 0.65:
            problems.append("候选起伏明显减小，同响度复核是否压平自然颤动")
    if "reference" in clean:
        for name in ("before", "after"):
            if name not in clean:
                continue
            delta = 1200 * np.log2(clean[name] / clean["reference"])
            if np.median(abs(delta)) > 180:
                problems.append("音区、换声或参考字可能不同，不据此直接校正")
            data["tracks"][name].update(
                median_signed_cents=round(float(np.median(delta)), 1),
                median_abs_cents=round(float(np.median(abs(delta))), 1),
            )
    data.update(
        status="review" if problems else "measured",
        note="仅本窗口共同有声帧的统计。正值相对参考偏高；不代表整首音准，也不是要移动的音分数。",
    )
    return data


def subtitles(req):
    import re

    import pysubs2

    path = local(req["path"])
    need(
        path.suffix.lower() in (".srt", ".ass", ".ssa", ".vtt"),
        "支持 SRT、ASS、SSA、VTT。先把 LRC 对回实唱再处理",
    )
    subs = pysubs2.load(str(path), encoding="utf-8-sig")
    end = req.get("duration")
    events = [e for e in subs if not e.is_comment and not getattr(e, "is_drawing", False)]
    need(events, "没有可读字幕事件")
    alerts = []
    beyond = []
    previous = 0
    seen = set()

    def norm(t):
        return "".join(c.casefold() for c in t if c.isalnum())

    lines = []
    for n, e in enumerate(events, 1):
        tags = []
        entry = (e.start, e.end, norm(e.plaintext))
        if not entry[2] or e.end <= e.start or e.start < 0:
            tags.append("空行或时序无效")
        if end is not None and e.end > round(end * 1000) + 2:
            beyond.append(n)
            tags.append("超过视频末尾")
        if e.start < previous:
            tags.append("时序重叠，复核是否刻意叠唱")
        if e.end - e.start < 300:
            tags.append("不足 0.3 秒")
        if entry in seen:
            tags.append("重复事件")
        if len(e.plaintext.splitlines()) > 2:
            tags.append("超过两行")
        if re.search(
            r"\b(?:https?|file)://|(?:/Users/|/Volumes/|/home/|[a-zA-Z]:[\\/]|\\\\[^\\]+\\)",
            e.plaintext,
        ):
            tags.append("疑似路径或链接")
        if tags:
            alerts.append({"cue": n, "s": e.start / 1000, "flags": tags})
        previous = max(previous, e.end)
        seen.add(entry)
        lines.append(entry)
    hits = []
    for phrase in req.get("quotes", []):
        key = norm(phrase)
        need(key, "核对的文字不能为空")
        match = []
        for i, (s, e, t) in enumerate(lines):
            combined = t
            for j in range(i, min(i + 4, len(lines))):
                if j > i:
                    if lines[j][0] - lines[j - 1][1] > 1400:
                        break
                    combined += lines[j][2]
                at = combined.find(key)
                if at >= 0 and at < len(t):
                    match.append([s / 1000, lines[j][1] / 1000])
                    break
        hits.append(match)
    return {
        "cues": len(lines),
        "last_end_s": previous / 1000,
        "events_to_check": alerts,
        "quote_ranges_s": hits,
        "status": "review" if alerts or not all(hits) else "measured",
        "note": "只按成片字幕定位，未核对听感、是否同一表演者或文字使用权。叠唱、字幕样式和快闪逐处看。",
    }


def load_test(req):
    import mediapipe as mp
    from mediapipe.tasks.python import vision

    opts = vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_buffer=local(req["model"]).read_bytes()),
        num_faces=1,
        output_face_blendshapes=True,
    )
    with vision.FaceLandmarker.create_from_options(opts) as task:
        blank = np.zeros((128, 128, 3), dtype="uint8")
        result = task.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=blank))
        return {"blank_faces": len(result.face_landmarks)}


def details(req):
    import cv2
    import mediapipe as mp
    from mediapipe.tasks.python import vision

    src = local(req["source"])
    info = probe(src)
    w, h = info["upright"]
    model = local(req["model"])
    cv2.setNumThreads(2)
    opts = vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_buffer=model.read_bytes()),
        output_face_blendshapes=True,
        num_faces=1,
    )
    out = []
    with vision.FaceLandmarker.create_from_options(opts) as task:
        for row in req["rows"]:
            l, t, r, b = row["rect"]
            # Analyse the chosen face only. Never export the crop or infer an identity.
            extent = min(w, h, round(2.8 * max((r - l) * w, (b - t) * h)))
            cx = (l + r) * w / 2
            cy = (t + b) * h / 2
            x = max(0, min(w - extent, int(cx - extent / 2)))
            y = max(0, min(h - extent, int(cy - extent / 2)))
            check = {"time": row["time"], "flags": []}
            if row["native_face_px"] < 48:
                check["flags"].append("原生脸部细节很少，放大不能恢复眼褶")
            if extent < 32:
                check["flags"].append("脸框过小，回到原片")
                out.append(check)
                continue
            # Timestamp rounding must not silently choose a later frame.
            data = call(
                [
                    exe("ffmpeg"),
                    "-nostdin",
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "file,pipe",
                    "-ss",
                    max(0, row["time"] - 0.0003),
                    "-i",
                    src,
                    "-map",
                    f"0:{info['video']['index']}",
                    "-frames:v",
                    1,
                    "-vf",
                    f"format=rgb24,crop={extent}:{extent}:{x}:{y},scale=256:256:flags=bicubic",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ]
            )
            if len(data) != 256 * 256 * 3:
                check["flags"].append("未取得对应帧")
                out.append(check)
                continue
            crop = np.frombuffer(data, "uint8").reshape(256, 256, 3)
            result = task.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop))
            if not result.face_landmarks or not result.face_blendshapes:
                check["flags"].append("遮挡或未可靠检出，人工看前后帧")
                out.append(check)
                continue
            nose = result.face_landmarks[0][1]
            if (
                abs(x + nose.x * extent - cx) > 0.55 * (r - l) * w
                or abs(y + nose.y * extent - cy) > 0.58 * (b - t) * h
            ):
                check["flags"].append("脸框与定位不一致，先核对人物")
                out.append(check)
                continue
            scores = {v.category_name: float(v.score) for v in result.face_blendshapes[0]}
            blink = max(scores["eyeBlinkLeft"], scores["eyeBlinkRight"])
            jaw = scores["jawOpen"]
            check.update(blink_proxy=round(blink, 3), jaw_open_proxy=round(jaw, 3))
            if blink > 0.52:
                check["flags"].append("疑似眨眼或闭眼，连看相邻帧")
            if jaw > 0.37:
                check["flags"].append("开口幅度大，检查是否卡在发力中途")
            out.append(check)
    return out


if __name__ == "__main__":
    try:
        from performance import compare_performance

        payload = json.load(sys.stdin)
        print(
            dump(
                {
                    "result": {
                        "load_test": load_test,
                        "voice": pitch_review,
                        "performance": compare_performance,
                        "subtitles": subtitles,
                        "details": details,
                    }[payload["mode"]](payload)
                }
            )
        )
    except (ImportError, KeyError, OSError, RuntimeError, ValueError, TypeError, IndexError) as e:
        print(dump({"error": str(e)[:350]}))
        sys.exit(2)
