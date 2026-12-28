"""Stage blocking for a real, continuous performance. All spatial values are native pixels."""

import numpy as np
from scipy import sparse
from scipy.ndimage import (
    gaussian_filter1d,
    maximum_filter1d,
    median_filter,
    minimum_filter1d,
)
from scipy.sparse.linalg import spsolve
from studio import need, seconds


def constrained_rail(goal, lo, hi, hz, glide, force=16):
    """Penalize acceleration and changes in acceleration; give boundary samples priority."""
    n = len(goal)
    eye = sparse.eye(n, format="csc")

    def difference(level):
        return sparse.diags(
            [
                (-1.0) ** (level - i) * float(v)
                for i, v in enumerate([[1, 1], [1, 2, 1], [1, 3, 3, 1]][level - 1])
            ],
            list(range(level + 1)),
            (n - level, n),
            format="csc",
        )

    system = eye
    for order, factor in ((1, 0.30), (2, 0.55), (3, 0.17)):
        d = difference(order)
        system = system + (hz * glide) ** (2 * order) * factor * (d.T @ d)
    s = spsolve(system, goal)
    for power in (force / 4, force):
        nearest = np.clip(s, lo, hi)
        penalties = (np.abs(s - nearest) > 0.35) * float(power)
        if not penalties.any():
            break
        s = spsolve(system + sparse.diags(penalties, format="csc"), goal + penalties * nearest)
    return s


def anchors(track, faces, take):
    """Face guides fall back smoothly to the segmented head, never a guessed identity."""
    good = track[np.isfinite(track[:, 3])]
    valid = np.isfinite(faces[:, :15]).all(axis=1) & (faces[:, 14] > 0.66)
    face_times = take[0] + np.arange(len(faces)) * (take[1] - take[0]) / len(faces)
    return good, face_times, valid


def design(cues, take, track, dims, faces, protect=(), body=None):
    w, h = dims
    lo, hi = take
    need(len(cues) > 0 and abs(seconds(cues[0][0]) - lo) < 0.001, "第一个镜头需对齐选段")
    good, face_times, valid = anchors(track, faces, take)
    need(len(good) >= 2, "单人构图缺少跟踪观测")
    ts = [seconds(c[0]) for c in cues] + [hi]
    need(np.all(np.diff(ts) >= 0.4), "镜头存在重叠或不足 0.4 秒")
    result = []
    for cue, begin, end in zip(cues, ts, ts[1:]):
        need(len(cue) in (3, 4), "镜头需提供开始、起幅和落幅")
        size0, size1 = map(float, cue[1:3])
        seat = float(cue[3]) if len(cue) == 4 else 0.475
        need(
            0.31 <= seat <= 0.66 and 0.25 <= min(size0, size1) <= max(size0, size1) <= 1,
            "人物相对位置或景别无效",
        )
        rate = 20
        t = np.linspace(begin, end, max(9, round((end - begin) * rate) + 1))
        fx, top, left, right, foot = [
            np.interp(t, good[:, 0], good[:, k]) * s for k, s in zip(range(3, 8), [w, h, w, w, h])
        ]
        torso = (foot - top).clip(min=1)
        left = minimum_filter1d(median_filter(left, 3), 11, mode="nearest")
        right = maximum_filter1d(median_filter(right, 3), 11, mode="nearest")
        eye = top + 0.11 * torso
        direction = np.zeros(len(t))
        facewidth = 0.084 * torso
        if valid.sum() >= 2:

            def face(a, t=t):
                return np.interp(t, face_times[valid], a[valid])

            centers = face(faces[:, 0] + faces[:, 2] * 0.5)
            y = face((faces[:, 5] + faces[:, 7]) * 0.5)
            width = face(faces[:, 2])
            turn = face(
                (faces[:, 8] - (faces[:, 4] + faces[:, 6]) * 0.5) / np.maximum(faces[:, 2], 1)
            )
            reliability = gaussian_filter1d(np.interp(t, face_times, valid.astype(float)), 2)
            reliability *= np.clip(1.5 - np.abs(centers - fx) / (0.21 * torso), 0, 1)
            fx += 0.85 * reliability * (centers - fx)
            eye += 0.88 * reliability * (y - eye)
            facewidth += reliability * (width - facewidth)
            direction = gaussian_filter1d(np.clip(turn / 0.16, -1, 1) * reliability, 7)
        # Reserve space on the performance side even when a slender microphone vanishes from the matte.
        eye = median_filter(eye, 3)
        fx = median_filter(fx, 3)
        left = np.minimum(left, fx - facewidth * (0.88 + np.maximum(-direction, 0) * 0.96))
        right = np.maximum(right, fx + facewidth * (0.88 + np.maximum(direction, 0) * 0.96))
        for at, _, (x0, _y0, x1, _y1) in protect:
            at = seconds(at)
            if begin <= at < end:
                active = abs(t - at) < 0.30
                left[active] = np.minimum(left[active], x0 * w)
                right[active] = np.maximum(right[active], x1 * w)
        # Leave room before the arm opens. Feet constrain wide shots only.
        wide = min(size0, size1) > 0.646
        medium = max(size0, size1) <= 0.608 and np.median(torso) < 0.75 * h and w > h
        foot_floor = foot.copy()
        if body is not None and len(body) >= 4:
            pts = body[:, 1:].reshape(-1, 13, 3)
            visible = [1, 2, 3, 4, 5, 6, 7, 8] + ([9, 10, 11, 12] if wide else [])
            for idx in visible:
                px, py, confidence = pts[:, idx].T
                okay = (confidence > 0.54) & (px >= 0) & (px <= 1) & (py >= 0) & (py <= 1)
                if okay.sum() < 2:
                    continue
                locations = body[okay, 0]
                ix = np.searchsorted(locations, t)
                dist = np.minimum(
                    abs(t - locations[ix.clip(0, len(locations) - 1)]),
                    abs(t - locations[(ix - 1).clip(0, len(locations) - 1)]),
                )
                reliable = dist < 0.14
                projected = median_filter(np.interp(t, locations, px[okay]) * w, 3)
                padding = facewidth * (
                    0.52
                    if idx >= 9
                    else 0.61
                    if idx in (7, 8) and wide
                    else 0.37
                    if idx >= 5
                    else 0.26
                )
                low = np.where(reliable, projected - padding, np.inf)
                high = np.where(reliable, projected + padding, -np.inf)
                left = np.minimum(left, minimum_filter1d(low, 13))
                right = np.maximum(right, maximum_filter1d(high, 13))
                if idx >= 9:
                    bottom_y = np.interp(t, locations, py[okay]) * h + 0.19 * facewidth
                    foot_floor = np.maximum(foot_floor, np.where(reliable, bottom_y, 0))
        # A changing pose should not repeatedly zoom the frame. Plan space for the whole gesture.
        z = (t - begin) / (end - begin)
        ease = z**3 * (10 + z * (-15 + 6 * z))
        wanted = (size0 + (size1 - size0) * ease) * h * 9 / 16
        envelope = (right - left) / 0.774
        floor = maximum_filter1d(envelope, 17, mode="nearest")
        needed = gaussian_filter1d(floor, 9, mode="nearest")
        limit = min(w, h * 9 / 16)
        # Allow room for wrist, mic and lead space even if the hand enters on a cut.
        width = np.minimum(limit, np.maximum(wanted, needed))
        if wide:
            width = np.minimum(limit, np.maximum(width, maximum_filter1d(floor, 23) * 0.97))
        width = np.clip(
            constrained_rail(
                width, np.minimum(floor, limit), np.full_like(t, limit), rate, 0.67, 7
            ),
            0.25 * limit,
            limit,
        )
        # Cut above the ankle deliberately on medium shots. Compress the torso side of
        # the frame before sacrificing the vocalist's gesture. Never exceed the source.
        if medium:
            clearance = minimum_filter1d(foot_floor - eye, 11, mode="nearest")
            upper = np.clip(gaussian_filter1d(clearance, 7) * 1.16 * 9 / 16, 0.39 * limit, limit)
            width = np.minimum(width, np.maximum(upper, gaussian_filter1d(floor, 7) * 0.90))
            width = np.clip(
                constrained_rail(
                    width,
                    np.minimum(floor * 0.89, limit),
                    np.full_like(t, limit),
                    rate,
                    0.54,
                    3,
                ),
                0.25 * limit,
                limit,
            )
        # Keep the projected eyes between 30 and 39 percent through a lean. Begin walking room in advance.
        high = width * 16 / 9
        fore = gaussian_filter1d(fx, 4, mode="nearest")
        ahead = gaussian_filter1d(np.gradient(fore) * rate, 4, mode="nearest")
        natural = seat - direction * 0.048
        center = (0.78 * fx + 0.22 * (left + right) / 2) + (0.5 - natural) * width + ahead * 0.085
        minc = right - (0.317 if wide else 0.345) * width
        maxc = left + 0.435 * width
        bound = (minc + maxc) * 0.5
        minc = np.minimum(minc, bound)
        maxc = np.maximum(maxc, bound)
        cx = constrained_rail(center, minc, maxc, rate, 0.50, 26)
        # A brief smooth correction is preferable to hard clamping at the edge.
        for _ in range(2):
            drift = np.maximum(0, minc - cx) - np.maximum(0, cx - maxc)
            cx += gaussian_filter1d(drift, 2.5, mode="nearest")
        # Anticipate a fast reversal without a whip on the microphone hand.
        cx = gaussian_filter1d(cx, 3.8, mode="nearest")
        cx = np.clip(cx, 0.5 * width, w - 0.5 * width)
        full = np.clip((high / h - 0.62) / 0.125, 0, 1)
        full = full**2 * (3 - 2 * full)
        target = eye + 0.178 * high
        lower = maximum_filter1d(foot_floor, 9, mode="nearest") - 0.44 * high
        if medium:
            target = np.minimum(target, np.maximum(eye + 0.058 * high, foot_floor - 0.69 * high))
        else:
            target += full * np.maximum(0, lower - target)
        miny = np.maximum(0.5 * high, eye + 0.065 * high)
        maxy = np.minimum(h - 0.5 * high, top + 0.39 * high)
        vertical = constrained_rail(target, np.minimum(miny, maxy), maxy, rate, 0.77)
        if wide:
            vertical += gaussian_filter1d(np.maximum(0, lower - vertical), 5)
        cy = np.clip(gaussian_filter1d(vertical, 2.9, mode="nearest"), high * 0.5, h - high * 0.5)
        # Sample at 10 Hz, including the actual end; the renderer interpolates continuous curves.
        points = np.unique(np.r_[np.arange(0, len(t), 2), len(t) - 1])
        result.append(
            [[float(t[k]), float(cx[k] / w), float(cy[k] / h), float(high[k] / h)] for k in points]
        )
    return result


def phrase_plan(take, captions, auto, track, dims):
    """Choose motivated boundaries, with extra room for energetic holds and the last release."""
    start, end = take
    w, h = dims
    if w <= h or end - start < 7:
        return auto
    data = track[np.isfinite(track[:, 3])]
    size = np.median(data[:, 7] - data[:, 4])
    if size > 0.78:
        return auto
    bounds = [start]
    if captions:
        for l, r, _ in captions:
            moment = seconds(l)
            if moment - bounds[-1] >= 5.85 and end - moment >= 4.1:
                bounds.append(moment)
        if len(bounds) < 2:
            bounds = [float(s[0]) for s in auto]
    else:
        bounds = [float(s[0]) for s in auto]
    if not bounds or abs(bounds[0] - start) > 0.001:
        bounds = [start]
    # A phone shot with a distant singer has little native detail to trade for closeness.
    close = np.clip(max(0.87 * size, 1920 / (4.0 * h)), 0.39, 0.70)
    wide = min(0.99, max(close * 1.32, 1.38 * size))
    if wide - close < 0.105:
        return auto
    answer = []
    for i, (a, b) in enumerate(zip(bounds, bounds[1:] + [end])):
        obs = data[(data[:, 0] >= a) & (data[:, 0] < b)]
        stretch = float(np.ptp(obs[:, 3])) * w if len(obs) > 2 else 0
        if i % 2 == 1 and i < len(bounds) - 1:
            near, far = wide, min(0.99, wide * 1.035)
        elif i == len(bounds) - 1 and i > 1 and (i - 1) % 2 == 0:
            near, far = min(0.99, wide * 1.07), max(close * 1.25, 0.93 * wide)
        else:
            near = min(0.92, close * (1.135 if stretch > 0.36 * h else 1.10))
            far = close
        if i % 4 == 1 and near > close * 1.2:
            near, far = far, near
        answer.append([a, float(near), float(far), 0.473])
    return answer


def clearance(times, rects, faces, body, dims):
    """Report actual detections. No extrapolated hand or foot counts as observed."""
    w, h = dims
    n = len(times)
    need(len(faces) == n, "画面与人像时钟不同")
    good = np.isfinite(faces[:, :15]).all(axis=1) & (faces[:, 14] > 0.66)
    x, y, cw, ch = rects.T
    fx = (faces[:, 0] + 0.5 * faces[:, 2] - x) / cw
    eyes = (0.5 * (faces[:, 5] + faces[:, 7]) - y) / ch
    at_edge = good & ((fx < 0.13) | (fx > 0.80) | (eyes < 0.125) | (eyes > 0.56))
    report = {
        "face_frames": int(good.sum()),
        "contour_frames": int(np.isfinite(faces[:, 15:]).all(1).sum()),
        "face_review": times[at_edge].round(3).tolist(),
        "body_samples": len(body),
    }
    if len(body) == 0:
        report["note"] = "未获得可靠肢体采样，逐段核对手势与鞋尖。"
        return report
    frames = np.interp(body[:, 0], times, np.arange(n)).round().astype(int)
    p = body[:, 1:].reshape(-1, 13, 3)
    rx = (p[:, :, 0] * w - x[frames, None]) / cw[frames, None]
    ry = (p[:, :, 1] * h - y[frames, None]) / ch[frames, None]
    certain = (
        (p[:, :, 2] > 0.65)
        & (p[:, :, 0] >= 0)
        & (p[:, :, 0] <= 1)
        & (p[:, :, 1] >= 0)
        & (p[:, :, 1] <= 1)
    )
    hand = certain[:, 5:9] & (
        (rx[:, 5:9] < 0.035) | (rx[:, 5:9] > 0.90) | (ry[:, 5:9] < 0) | (ry[:, 5:9] > 1)
    )
    whole = (ch[frames, None] > 0.676 * h) & certain[:, 9:]
    feet = whole & ((rx[:, 9:] < 0) | (rx[:, 9:] > 1) | (ry[:, 9:] < 0) | (ry[:, 9:] > 1))
    report.update(
        hand_samples=int(certain[:, 5:9].any(1).sum()),
        wide_samples=int(whole.any(1).sum()),
        hand_review=body[hand.any(1), 0].astype(float).round(3).tolist(),
        wide_feet_out=body[feet.any(1), 0].astype(float).round(3).tolist(),
        note="原片秒。腕与食指按左右安全区检查，宽景检查可见跟部和脚尖。姿态估计只用于定位复看点。",
    )
    return report
