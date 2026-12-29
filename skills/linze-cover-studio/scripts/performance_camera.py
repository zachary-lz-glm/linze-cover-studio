"""Plan a continuous live performance around phrases, changes of posture and the last release."""

from fractions import Fraction

import numpy as np
from cinema_motion import constrained_rail, design
from scipy.ndimage import gaussian_filter1d as smooth
from scipy.ndimage import maximum_filter1d, median_filter, minimum_filter1d
from studio import need, seconds


def available(info, track, faces):
    """A distant or partial face is a reason to keep a wider stage shot."""
    w, h = info["upright"]
    if w <= h or h < 720 or len(faces) < 10:
        return False
    ok = np.isfinite(faces[:, :15]).all(1) & (faces[:, 14] > 0.66)
    if ok.mean() < 0.76:
        return False
    data = track[np.isfinite(track[:, 3])]
    if len(data) < 3:
        return False
    scale = np.median(data[:, 7] - data[:, 4])
    native = np.percentile(faces[ok, 2], 20)
    return bool(0.29 <= scale <= 0.76 and native >= 34 and native < 0.116 * h)


def impulses(voice, take, auto, captions):
    """Choose phrase boundaries without cross-cutting the recording or guessing words."""
    from studio import RATE

    start, end = take
    length = end - start
    step = RATE // 20
    samples = voice[: len(voice) // step * step].reshape(-1, step, 2)
    envelope = smooth(10 * np.log10(np.mean(samples**2, axis=(1, 2)) + 1e-10), 1.4)
    loud = np.percentile(envelope, 80)

    def db(at, until):
        section = envelope[max(0, int(at * 20)) : int(until * 20)]
        return float(np.median(section)) if len(section) else loud

    def gap(at):
        return float(np.clip((loud - db(at - 0.33, at + 0.06) - 5.0) / 18.0, 0, 1))

    choices = []
    # Preserve the visible preparation and landing of a breath. A long rest can
    # begin a wide shot before the next attack, without cutting the sound.
    quiet = envelope < loud - 15.0
    intervals = np.diff(np.r_[False, quiet, False].astype(int))
    for left, right in zip(np.flatnonzero(intervals == 1), np.flatnonzero(intervals == -1)):
        width = (right - left) * 0.05
        if width < 0.72 or left == 0 or right == len(envelope):
            continue
        at = left * 0.05 + min(0.35, width * 0.46)
        if 3.9 < length - right * 0.05 < 8.5:
            at = right * 0.05 - 0.19
        choices.append([at, 1.29 + min(0.81, width * 0.40)])
    for k, c in enumerate(captions):
        at = seconds(c[0]) - start
        if at < 1.0:
            continue
        silence = max(0, at - (seconds(captions[k - 1][1]) - start)) if k else 0.25
        # A change in the music should be visible slightly before the next sung attack.
        incoming = db(at + 0.1, at + 0.95) - db(at - 1.2, at - 0.4)
        rank = 0.44 + min(0.80, silence * 0.82) + gap(at) * 0.55 + min(0.45, abs(incoming) / 17.0)
        if at > length * 0.65 and db(at + 0.25, at + 1.05) < loud - 6:
            rank += 0.42
        if 3.9 < length - at < 9 and silence > 0.85:
            rank += 0.92
        if silence > 1.65 and at > 1.7 and k and length - at > 8:
            choices.append([at - silence + 0.115, rank + 0.36])
        choices.append([at - min(0.23, 0.07 + 0.17 * silence), rank])
    for row in auto[1:]:
        at = seconds(row[0]) - start
        if not any(abs(at - c[0]) < 1.25 for c in choices):
            choices.append([at, 0.23 + 0.68 * gap(at)])
    from scipy.signal import find_peaks

    for idx in find_peaks(-envelope, distance=25, prominence=6.0)[0]:
        at = float(idx) * 0.05
        if not any(abs(at - c[0]) < 0.80 for c in choices):
            choices.append([at, 0.22 + 0.67 * gap(at)])
    if length < 9:
        return [start]
    # Dynamic programming over the whole phrase list. Penalise redundant cuts and tiny tails.
    nodes = sorted(
        [[0.0, 0.0]]
        + [v for v in choices if v[0] >= 4.5 and length - v[0] >= 3.9]
        + [[length, 0.0]]
    )
    scores = [0.0] + [-1e8] * (len(nodes) - 1)
    previous = [0] * len(nodes)
    for i, (t, value) in enumerate(nodes):
        for j in range(i):
            d = t - nodes[j][0]
            if d < (4.1 if i == len(nodes) - 1 else 4.6 if length - t < 7.0 else 5.45):
                continue
            # Keep pauses and gestures. A slow phrase can hold over the next downbeat.
            cost = (max(0.0, d - 9.75) / 4.05) ** 2 + (
                0.38
                if d < 7.10 and i < len(nodes) - 1 and not (length - t < 7.0 and d >= 4.6)
                else 0.0
            )
            score = scores[j] + value - (1.20 if i < len(nodes) - 1 else 0.0) - cost
            if score > scores[i]:
                scores[i] = score
                previous[i] = j
    indices = []
    i = len(nodes) - 1
    while i:
        i = previous[i]
        indices.append(i)
    return [start + nodes[i][0] for i in indices[::-1]]


def choose(voice, take, auto, captions, track, faces, body, dims):
    _start, end = take
    w, h = dims
    ok = np.isfinite(faces[:, :15]).all(1) & (faces[:, 14] > 0.66)
    scale = float(np.median(faces[ok, 2]))
    data = track[np.isfinite(track[:, 3])]
    cover = np.nanmedian(track[:, 7] - track[:, 4])
    max_width = min(w, h * 9 / 16)
    close = np.clip(max(1080 / 5.2, scale * 4.72) / max_width, 0.305, 0.585)
    medium = min(0.63, close * 1.30)
    wide = min(0.99, max(medium * 1.30, 1.36 * cover))
    moments = impulses(voice, take, auto, captions)
    answer = []
    for j, (a, z) in enumerate(zip(moments, moments[1:] + [end], strict=True)):
        people = track[(track[:, 0] >= a) & (track[:, 0] < z) & np.isfinite(track[:, 3])]
        travel = np.ptp(people[:, 3]) * w if len(people) > 1 else 0
        gesture = 0.0
        lean = 0.0
        if len(people) > 2:
            lean = float(np.percentile(people[:, 4], 93) - np.median(data[:, 4])) / max(0.05, cover)
        if body is not None and len(body):
            segment = body[(body[:, 0] >= a) & (body[:, 0] < z), 1:].reshape(-1, 13, 3)
            if len(segment):
                hands = segment[:, 5:9]
                score = np.where(
                    (hands[:, :, 2] > 0.57) & (segment[:, :1, 2] > 0.5),
                    abs(hands[:, :, 0] - segment[:, :1, 0]) * w / scale,
                    0,
                )
                gesture = np.percentile(score.max(axis=1), 96)
        # Choose by event, not shot parity. Give the final quiet statement a clean landing.
        last = j == len(moments) - 1
        if last and j and z - a < 10 and gesture < 3.55:
            size = (close * 1.055, close * 0.93)
        elif (
            j
            and gesture > 3.20
            and (lean < 0.188 or gesture > 3.68)
            and (not answer or max(answer[-1][1:3]) < wide * 0.91)
        ):
            size = (max(0.66, wide * 0.985), max(0.67, wide * 1.035))
        elif j == 0:
            size = (close * 1.055, medium if travel > 4 * scale or gesture > 2.8 else close * 0.97)
        elif lean > 0.16 or gesture > 2.15 or travel > 5.6 * scale:
            size = (medium * 1.06, medium * 0.96)
        else:
            size = (close * 1.14, close)
        size = [float(min(0.99, max(0.28, x))) for x in size]
        if (
            answer
            and z - answer[-1][0] > 13
            and abs(size[0] - answer[-1][2]) < 0.091
            and not last
            and (gesture > 1.8 or lean > 0.12 or travel > scale * 3)
        ):
            if gesture > 3.29 and lean < 0.18:
                size = (min(0.94, wide), min(0.95, wide * 0.98))
            else:
                if answer[-1][2] > medium * 0.94 and answer[-1][1] > close * 1.2:
                    size = (close * 1.025, close * 0.975)
                else:
                    size = (min(0.634, medium * 1.24), min(0.611, medium * 1.03))
        if (
            answer
            and abs(size[0] - answer[-1][2]) < 0.076
            and (not last or abs(size[0] - answer[-1][2]) < 0.045)
            and a - answer[-1][0] < 13
        ):
            # No jump cut just for a small difference in scale.
            answer[-1][2] = float(max(min(answer[-1][1] + 0.13, size[1]), answer[-1][1] - 0.13))
        else:
            answer.append([float(a), *map(float, size), 0.469])
    return answer


def grip_room(center, width, face_x, eyes, face_width, pose, fps, limit):
    """Reserve space beyond a likely side-on grip. This is not a microphone detector."""
    if pose is None:
        return center, width
    margins = []
    for sign in (-1, 1):
        extra = np.zeros_like(center)
        for wrist, index in ((5, 7), (6, 8)):
            wx, wy, wc = pose[:, wrist].T
            ix, iy, ic = pose[:, index].T
            # Both observations must belong to the same hand, near the mouth
            # and clearly on one side of the face. A distant gesture is handled separately.
            near = (
                (np.minimum(wc, ic) > 0.58)
                & (sign * (wx - face_x) > 0.56 * face_width)
                & (sign * (ix - face_x) > 0.43 * face_width)
                & (sign * (ix - face_x) < 1.84 * face_width)
                & (iy > eyes - 0.84 * face_width)
                & (iy < eyes + 1.52 * face_width)
                & (wy > eyes - 0.84 * face_width)
                & (wy < eyes + 2.08 * face_width)
                & (abs(wx - ix) < 0.97 * face_width)
                & (abs(wy - iy) < face_width)
            )
            reach = np.maximum(sign * (wx - center), sign * (ix - center)) + 1.5 * face_width
            risk = np.where(near, reach / width, 0)
            risk = median_filter(risk, 2 * max(1, round(0.05 * fps)) + 1, mode="nearest")
            extra = np.maximum(extra, np.where(risk > 0.485, risk - 0.36, 0))
        if extra.any():
            # Open gradually before the gesture, independently within each shot.
            extra = maximum_filter1d(extra, max(3, round(1.40 * fps)), mode="nearest")
            extra = smooth(np.minimum(extra, 0.18), max(0.5, 0.42 * fps), mode="nearest")
        margins.append(extra)
    left, right = margins
    # Add pixels on the side at risk. Never take space away from the opposite hand.
    scale = np.minimum(width, np.maximum(0, limit - width) / np.maximum(left + right, 1e-9))
    return center + 0.5 * (right - left) * scale, width + (left + right) * scale


def compose(cues, take, track, info, faces, body, protect=(), grip_log=None):
    w, h = info["upright"]
    fps = float(Fraction(info["video"]["avg_frame_rate"]))
    start, end = take
    times = start + np.arange(len(faces)) / fps
    valid = np.isfinite(faces[:, :15]).all(1) & (faces[:, 14] > 0.66)
    need(valid.sum() >= 2 and len(faces) == round((end - start) * fps), "无法可靠对齐面部轨迹")
    data = track[np.isfinite(track[:, 3])]
    need(len(data) >= 2 and len(cues) > 0, "跟踪或镜头数据为空")
    points = [seconds(row[0]) for row in cues] + [end]
    need(
        abs(points[0] - start) < 0.0001 and min(np.diff(points)) >= 0.4,
        "镜头时码必须递增且从首帧开始",
    )

    def face(k):
        return np.interp(times, times[valid], faces[valid, k])

    def person(k):
        return np.interp(times, data[:, 0], data[:, k])

    def blur(x, period):
        return smooth(x, max(0.1, period * fps), mode="nearest")

    def robust(x):
        return median_filter(x, max(3, round(0.055 * fps) * 2 + 1), mode="nearest")

    top = person(4) * h
    torso = (person(7) - person(4)) * h
    fallback_x = person(3) * w
    fx = blur(robust(face(0) + face(2) * 0.5), 0.055)
    eye_y = blur(robust((face(5) + face(7)) * 0.5), 0.071)
    weight = np.clip(blur(valid.astype(float), 0.13) * 1.35, 0, 1)
    weight *= np.clip(1.6 - abs(fx - fallback_x) / np.maximum(0.22 * torso, 10), 0, 1)
    fx = fx * weight + (1.0 - weight) * fallback_x
    eye_y = eye_y * weight + (1.0 - weight) * (top + torso * 0.11)
    width = blur(
        np.clip(robust(face(2)), 0.58 * np.median(face(2)), 1.42 * np.median(face(2))), 0.49
    )
    gaze = blur(
        np.clip((face(8) - (face(4) + face(6)) * 0.5) / np.maximum(width * 0.16, 1), -1, 1)
        * weight,
        0.245,
    )
    shoulders = (person(5) + person(6)) * 0.5 * w
    wrists = None
    if body is not None and len(body) >= 4:
        wrists = np.stack([np.interp(times, body[:, 0], c) for c in body[:, 1:].T], axis=1).reshape(
            -1, 13, 3
        )
        wrists[:, :, :2] *= [w, h]
        at = np.searchsorted(body[:, 0], times)
        gap = np.minimum(
            abs(body[at.clip(0, len(body) - 1), 0] - times),
            abs(body[(at - 1).clip(0, len(body) - 1), 0] - times),
        )
        wrists[gap > 0.145, :, 2] = 0
    result = []
    for j, (cue, a, b) in enumerate(zip(cues, points, points[1:])):
        need(len(cue) in (3, 4), "镜头需要起止幅度")
        w0, w1 = map(float, cue[1:3])
        seat = float(cue[3]) if len(cue) == 4 else 0.47
        need(
            0.31 <= seat <= 0.66 and 0.25 <= min(w0, w1) <= max(w0, w1) <= 1,
            "景别或主体位置超出范围",
        )
        ia = int(np.searchsorted(times, a - 1e-7))
        ib = int(np.searchsorted(times, b - 1e-7))
        sub = slice(ia, ib)
        if max(w0, w1) > 0.646 or ib - ia < 10:
            result.extend(
                design([[a, w0, w1, seat]], [a, b], track, [w, h], faces[sub], protect, body)
            )
            continue
        t = times[sub]
        z = (t - a) / (b - a)
        ease = z**3 * (10 + z * (-15 + 6 * z))
        want = (w0 + (w1 - w0) * ease) * h * 9 / 16
        x = fx[sub]
        y = eye_y[sub]
        fw = width[sub]
        d = gaze[sub]
        left = x - fw * (0.97 + 0.87 * np.maximum(-d, 0))
        right = x + fw * (0.97 + 0.87 * np.maximum(d, 0))
        if wrists is not None:
            for hand in (5, 6, 7, 8):
                px, py, conf = wrists[sub, hand].T
                release = (t > end - 1.42) & (py - y < np.minimum(1.48 * want, fw * 6.62))
                visible = (
                    (conf > 0.37)
                    & ((py - y < np.minimum(want * 1.085, fw * 5.15)) | release)
                    & (py > y - 2.25 * fw)
                )
                px = robust(px)
                pad = fw * np.where(release, 0.91, 0.62 if hand > 6 else 0.46)
                left = np.where(visible, np.minimum(left, px - pad), left)
                right = np.where(visible, np.maximum(right, px + pad), right)
        else:
            left = np.minimum(left, person(5)[sub] * w)
            right = np.maximum(right, person(6)[sub] * w)
        for at, _, (x0, _y0, x1, _y1) in protect:
            at = seconds(at)
            if a <= at < b:
                mask = abs(t - at) < 0.30
                left[mask] = np.minimum(left[mask], x0 * w)
                right[mask] = np.maximum(right[mask], x1 * w)
        anticipation = max(3, round(0.31 * fps))
        left = minimum_filter1d(left, anticipation, mode="nearest")
        right = maximum_filter1d(right, anticipation, mode="nearest")
        # The app's right-hand action column can cover an outstretched fingertip.
        # Anticipate only a real extension, not every small movement around the mic.
        reach = blur(np.clip(((right - x) / fw - 2.72) / 1.10, 0, 1), 0.19)
        wide = (right - left) / (0.78 - 0.046 * reach)
        guard = blur(maximum_filter1d(wide, max(3, round(fps * 1.22)), mode="nearest"), 0.45)
        wanted = np.maximum(want, guard)
        # Widen on repeated direction changes, before the hand would touch the controls.
        window = max(3, int(1.52 * fps))
        sweep = maximum_filter1d(x, window) - minimum_filter1d(x, window)
        # Give quick reversals room in frame, while keeping the intended medium close-up.
        wanted = np.maximum(wanted, np.minimum(h * 0.33, blur(sweep * 2.06, 0.74)))
        limit = min(w, h * 9 / 16)
        if j == len(cues) - 1 and wrists is not None:
            # Relax a close shot before the microphone is lowered rather than chasing the hand.
            last = wrists[sub, 5:9]
            down = (last[:, :, 2] > 0.45) & (last[:, :, 1] > y[:, None] + 0.86 * want[:, None])
            if np.any(down[t > end - 1.25]):
                f = np.clip((t - (end - 2.45)) / 2.12, 0, 1)
                wanted = np.maximum(
                    wanted,
                    want + (np.maximum(0.0, np.median(fw) * 6.40 - want)) * f * f * (3 - 2 * f),
                )
        actual = np.clip(
            constrained_rail(
                wanted, np.minimum(wide * 0.95, limit), np.full_like(t, limit), fps, 0.88, 12
            ),
            min(1080 / 5.55, limit),
            limit,
        )
        goal = (
            0.55 * x
            + 0.34 * shoulders[sub]
            + 0.11 * (left + right) * 0.5
            + actual * (0.50 - seat)
            + fw * d * 0.24
        )
        if j == len(cues) - 1 and wrists is not None:
            fall = np.clip((t - (end - 1.82)) / 1.28, 0, 1)
            low_hand = np.where(
                (wrists[sub, 5:9, 2] > 0.45)
                & (wrists[sub, 5:9, 1] > y[:, None] + 0.72 * want[:, None]),
                wrists[sub, 5:9, 0],
                x[:, None],
            )
            goal += blur(fall * 0.25 * (np.min(low_hand, axis=1) - x), 0.23)
        low = right - actual * (0.363 - 0.099 * reach)
        high = left + actual * 0.448
        mid = (low + high) / 2
        low = np.minimum(low, mid)
        high = np.maximum(high, mid)
        low = np.maximum(low, x - 0.158 * actual)
        high = np.minimum(high, x + 0.147 * actual)
        center = constrained_rail(goal, low, high, fps, 0.962, 22)
        center = blur(center, 0.157)
        # Slow pans when possible. Correct only genuine edge risk over a short interval.
        margin = np.maximum(low - center, 0) - np.maximum(center - high, 0)
        center += blur(margin, 0.209) * 0.46
        if wrists is not None:
            original = actual
            center, actual = grip_room(center, actual, x, y, fw, wrists[sub], fps, limit)
            change = actual / original - 1
            if grip_log is not None and change.max() > 0.01:
                peak = int(np.argmax(change))
                grip_log.append(
                    {
                        "source_s": round(float(t[peak]), 4),
                        "film_s": round(float(t[peak] - start), 4),
                        "extra_width": round(float(change[peak]), 4),
                    }
                )
        center = np.clip(center, actual * 0.5, w - actual * 0.5)
        high = actual * 16 / 9
        target = y + 0.156 * high
        bottom = person(7)[sub] * h
        # On a lean avoid displaying a sliver of the shoe on a waist-up shot.
        target = np.minimum(target, np.maximum(y + 0.074 * high, bottom - 0.685 * high))
        if j == len(cues) - 1 and wrists is not None:
            # Leave the resting grip above the caption and account area as the singer lowers the mic.
            palms = wrists[sub, 5:9]
            low_y = np.max(np.where(palms[:, :, 2] > 0.44, palms[:, :, 1], y[:, None]), axis=1)
            follow = blur(np.maximum(0.0, low_y + 0.84 * fw - (target + 0.225 * high)), 0.21)
            release = np.clip((t - (end - 1.86)) / 1.04, 0, 1)
            target += np.minimum(0.090 * high, follow) * release * release * (3 - 2 * release)
        vertical = constrained_rail(
            target,
            y + 0.049 * high,
            np.minimum(top[sub] + 0.399 * high, y + 0.251 * high),
            fps,
            0.83,
            16,
        )
        cy = np.clip(blur(vertical, 0.10), high * 0.5, h - high * 0.5)
        indices = np.unique(np.r_[np.arange(0, len(t), max(1, round(fps / 10))), len(t) - 1])
        sample = [
            [float(t[k]), float(center[k] / w), float(cy[k] / h), float(high[k] / h)]
            for k in indices
        ]
        sample[0][0] = a
        if b > sample[-1][0] + 1e-8:
            sample.append([b, *sample[-1][1:]])
        else:
            sample[-1][0] = b
        result.append(sample)
    return result
