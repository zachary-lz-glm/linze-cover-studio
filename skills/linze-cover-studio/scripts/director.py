"""Continuous single-source portrait reframing with bounded motion and hand clearance."""

import csv
from fractions import Fraction
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, minimum_filter1d

from stage import Performer
from studio import need, seconds


def component(mask):
    import cv2

    _, labels, stats, _ = cv2.connectedComponentsWithStats((mask > 0.49).astype("uint8"))
    h, w = mask.shape
    parts = []
    for i, (left, top, width, height, area) in enumerate(stats[1:], 1):
        if area >= w * h * 0.007 and height >= h * 0.19:
            parts.append((area, i, left, top, width, height))
    if not parts:
        return None
    area, i, _l, t, width, height = max(parts)
    y, x = np.nonzero(labels == i)
    head = x[y <= t + height * 0.165]
    if not len(head):
        return None
    middle = np.median(head)
    arms = x[y < t + height * 0.68]
    return (
        middle / w,
        t / h,
        np.percentile(arms, 0.3) / w,
        np.percentile(arms, 99.7) / w,
        (t + height) / h,
        len(parts),
        area / (h * w),
    )


def scan(src, info, take, box, csvfile=None):
    import cv2

    from frame_scan import sample

    engine = Performer()
    from scenedetect import AdaptiveDetector, FrameTimecode

    fps = Fraction(info["video"]["avg_frame_rate"])
    l, t, r, b = box
    w, h = info["upright"]
    need(0 <= l < r <= 1 and 0 <= t < b <= 1, "主角活动范围无效")
    cv2.setNumThreads(2)
    detector = AdaptiveDetector(min_scene_len=max(5, round(float(fps) * 0.4)))
    records, cuts = [], []
    prev = None
    for i, (stamp, rgb, _) in enumerate(sample(src, info, *take, 0.0, (0, 0, 1, 1), 768)):
        sh, sw = rgb.shape[:2]
        img = cv2.resize(rgb, (320, max(2, round(320 * h / w))), interpolation=cv2.INTER_AREA)
        for hit in detector.process_frame(
            FrameTimecode(i, fps=fps), cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
        ):
            cuts.append(records[hit.frame_num][0] if hit.frame_num < len(records) else stamp)
        gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
        change = cv2.absdiff(gray, prev).mean() if prev is not None else 0.0
        prev = gray
        if i % 3 == 0:
            roi = rgb[round(t * sh) : round(b * sh), round(l * sw) : round(r * sw)]
            need(min(roi.shape[:2]) > 10, "人物范围过小")
            found = component(engine.mask(roi))
        else:
            found = None
        obs = [None] * 7
        if found is not None:
            cx, top, left, right, foot, count, area = found
            obs = [
                l + cx * (r - l),
                t + top * (b - t),
                l + left * (r - l),
                l + right * (r - l),
                t + foot * (b - t),
                count,
                area,
            ]
        records.append([stamp, float(gray.mean()), float(change), *obs])
    need(len(records) >= 5, "可用画面过少")
    if csvfile:
        with Path(csvfile).open("x", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "source_s",
                    "luma",
                    "delta",
                    "head_x",
                    "top",
                    "left",
                    "right",
                    "bottom",
                    "people",
                    "area",
                ]
            )
            writer.writerows(records)
    track = np.array(records, dtype=float)
    reliable = np.isfinite(track[::3, 3])
    return track, {
        "frames": len(track),
        "observations": int(reliable.sum()),
        "coverage": round(float(reliable.mean()), 3),
        "multiple": int((track[:, 8] > 1).sum()),
        "cuts": cuts,
    }


def motion(cues, take, observations, dims, protect=()):
    """Ease across phrase boundaries. Restrict changes of view to the specified cuts."""
    w, h = dims
    lo, hi = take
    need(cues and abs(seconds(cues[0][0]) - lo) < 0.001, "第一个镜头需与选段同步开始")
    scale = h * 9 / (16 * w)
    times = np.array([seconds(c[0]) for c in cues] + [hi])
    need(np.all(np.diff(times) >= 0.4), "镜头时码必须递增并覆盖选段")
    good = observations[np.isfinite(observations[:, 3])]
    need(len(good) >= 2, "主角跟踪不足，先明确活动区域或手动分镜")
    shots = []
    for row, first, last in zip(cues, times, times[1:]):
        need(len(row) in (3, 4), "分镜按开始秒、起幅、落幅、可选人物横向位置填写")
        _, size0, size1 = row[:3]
        seat = row[3] if len(row) == 4 else 0.474
        need(0.33 <= seat <= 0.66, "请给人物两侧留出空间")
        need(0.25 <= min(size0, size1) and max(size0, size1) <= 1, "景别使用原图高度比例")
        # Plan at a constant internal rate independent of output FPS.
        t = np.linspace(first, last, max(4, round((last - first) * 20) + 1))
        k = (t - first) / (last - first)
        smooth = k * k * k * (10 + k * (-15 + k * 6))
        ht = size0 + (size1 - size0) * smooth
        x, top, left, right, foot = [np.interp(t, good[:, 0], good[:, i]) for i in range(3, 8)]
        # Look ahead for a hand, elbow or microphone moving toward the edge.
        min_x = minimum_filter1d(left, 13, mode="nearest")
        max_x = maximum_filter1d(right, 13, mode="nearest")
        for when, _, (l, u, r, v) in protect:
            if first <= when < last:
                near = abs(t - when) <= 0.23
                min_x[near] = np.minimum(min_x[near], l)
                max_x[near] = np.maximum(max_x[near], r)
        ht = np.minimum(np.maximum(ht, (max_x - min_x) / (0.733 * scale)), 1.0)
        ht = np.minimum(gaussian_filter1d(maximum_filter1d(ht, 11), 5), min(1.0, 1 / scale))
        span = ht * scale
        focus = 0.72 * x + 0.28 * (min_x + max_x) * 0.5
        mid = gaussian_filter1d(focus + (0.5 - seat) * span, 7.6, mode="nearest")
        # Soft positional preference first, then enforce the visible margins.
        mid = np.maximum(mid, max_x - 0.32 * span)
        mid = np.minimum(mid, min_x + 0.425 * span)
        mid = gaussian_filter1d(mid, 4.0, mode="nearest")
        mid = np.minimum(np.maximum(mid, span * 0.5), 1.0 - span * 0.5)
        sky = gaussian_filter1d(top, 9.0, mode="nearest")
        high = sky - 0.234 * ht
        wide = ht > 0.78
        high[wide] = np.maximum(high[wide], gaussian_filter1d(foot, 6)[wide] + 0.063 - ht[wide])
        high = np.minimum(np.maximum(high, 0), 1.0 - ht)
        # Sampling the smooth trajectory avoids reacting to detector jitter frame by frame.
        points = np.unique(np.r_[np.arange(0, len(t) - 1, 5), len(t) - 1])
        if len(points) > 2 and points[-1] - points[-2] < 3:
            points = np.delete(points, -2)
        shots.append(
            [
                [float(t[i]), float(mid[i]), float(high[i] + 0.5 * ht[i]), float(ht[i])]
                for i in points
            ]
        )
    return shots


def framing_area(src, info, take):
    """Find a dominant performer region before high-rate analysis. No face identification."""
    from frame_scan import sample

    w, h = info["upright"]
    if w <= h:
        return [0.0, 0.0, 1.0, 1.0]
    engine = Performer()
    locations = []
    for _, rgb, _ in sample(
        src, info, *take, max(0.32, (take[1] - take[0]) / 22.0), (0, 0, 1, 1), 770
    ):
        detected = component(engine.mask(rgb))
        if detected:
            locations.append(detected[0])
    need(locations, "未发现主角，请用 box 指定活动范围")
    center = float(np.median(locations))
    extent = max(
        0.91 * h / w, 2 * np.percentile(abs(np.array(locations) - center), 85) + 0.52 * h / w
    )
    width = min(1.0, float(extent))
    left = min(max(0.0, center - 0.5 * width), 1.0 - width)
    return [left, 0.0, left + width, 1.0]


def phrase_cues(voice, take, data, dims):
    """Prefer the next phrase or gesture rather than mechanically cutting every bar."""
    from scipy.signal import find_peaks

    from studio import RATE

    a, b = take
    w, h = dims
    unit = RATE // 20
    sig = voice[: len(voice) // unit * unit].reshape(-1, unit, 2)
    db = 10 * np.log10(np.mean(sig * sig, axis=(1, 2)) + 1e-9)
    db = gaussian_filter1d(db, 1.3)
    att = np.percentile(db, 72)
    local = np.clip((db - att + 24) / 20, 0, 1)
    energy = gaussian_filter1d(local, 9)
    strength = np.clip(np.diff(energy, prepend=energy[0]) * 15 + 1 - energy, 0, 2)
    valleys = find_peaks(-db, distance=50, prominence=6)[0]
    spans = np.flatnonzero(np.isfinite(data[:, 3]))
    height = float(np.percentile(data[spans, 7] - data[spans, 4], 70)) if len(spans) else 0.6
    widest = min(1.0, w * 16 / (9 * h))
    wide = min(widest, max(0.65, 1.52 * height))
    mid = min(wide, max(0.515, 0.94 * height, 1920 / (3.55 * h)))
    if w <= h or height > 0.72 or b - a < 5:
        return [[a, widest, widest]], []
    boundaries = [0]
    # Separate voice phrases but avoid a short terminal shot.
    for k in sorted(valleys, key=lambda j: float(strength[j] + (att - db[j]) * 0.05), reverse=True):
        if min(abs(np.array(boundaries) - k)) >= 5.4 * 20 and len(db) - k > 3.6 * 20:
            boundaries.append(int(k))
    boundaries.sort()
    shots, light = [], []
    for j, k in enumerate(boundaries):
        next_k = boundaries[j + 1] if j + 1 < len(boundaries) else len(db)
        left, right = a + k / 20, a + next_k / 20
        window = data[(data[:, 0] >= left) & (data[:, 0] < right) & np.isfinite(data[:, 3])]
        moving = (
            len(window) > 2
            and np.percentile(window[:, 3], 95) - np.percentile(window[:, 3], 5)
            > 0.43 * wide * h * 9 / w / 16
        )
        if moving or (j % 2 and wide - mid > 0.12):
            shots.append([left, wide, min(widest, wide * 1.009), 0.54])
        else:
            shots.append([left, min(widest, mid * 1.13), mid, 0.49])
        light.append([left, round(0.20 + 0.60 * float(energy[k:next_k].mean()), 3)])
    if len(light) == 1:
        light = [[a, 0.39], [b, 0.67]]
    return shots, light


def audit_motion(times, rects, track, info, plan):
    """Measure actual face position and camera motion, excluding planned angle changes."""
    w, h = info["upright"]
    x, y, cw, ch = rects.T
    center = np.column_stack((x + cw / 2, y + ch / 2))
    speed = np.linalg.norm(np.diff(center, axis=0), axis=1) / cw[1:] * float(Fraction(plan["fps"]))
    keep = np.ones(len(speed), bool)
    for cut in plan["cuts"]:
        j = np.searchsorted(times, cut - 1e-7) - 1
        if 0 <= j < len(keep):
            keep[j] = False
    valid = track[np.isfinite(track[:, 3])]
    need(len(valid) > 0 and keep.any(), "无可用运镜样本")
    index = (
        np.rint((valid[:, 0] - times[0]) * float(Fraction(plan["fps"])))
        .astype(int)
        .clip(0, len(times) - 1)
    )
    head = (valid[:, 3] * w - x[index]) / cw[index]
    top = (valid[:, 4] * h - y[index]) / ch[index]
    left = (valid[:, 5] * w - x[index]) / cw[index]
    right = (valid[:, 6] * w - x[index]) / cw[index]
    boundary = (left < 0.04) | (right > 0.86) | (top < 0.09)
    outside = (left < 0) | (right > 1) | (top < 0) | (top > 0.75)
    return {
        "observed": len(valid),
        "out_of_frame": int(outside.sum()),
        "review_times": valid[boundary | outside, 0].round(3).tolist(),
        "head_x_p05_p95": np.percentile(head, [5, 95]).round(3).tolist(),
        "max_pan_widths_s": round(float(max(speed[keep])), 3),
        "p95_pan_widths_s": round(float(np.percentile(speed[keep], 95)), 3),
        "note": "每三帧的人物上身包围框估计。误检、快速手势和平台控件需看成片。",
    }
