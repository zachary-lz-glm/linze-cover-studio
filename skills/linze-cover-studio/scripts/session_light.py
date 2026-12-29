"""Retain a real venue. Use a temporal foreground and a locked-camera reference only for light masks."""

import cv2
import matte_runtime
import numpy as np
from live_tone import LiveTone
from scipy.ndimage import gaussian_filter1d
from stage import pose_for_frame
from studio import RATE, need


def phrase_lights(stereo, take):
    """Follow held vocal changes at phrase scale; never flash on individual transients."""
    start, end = take
    hop = RATE // 20
    bins = stereo[: len(stereo) // hop * hop].reshape(-1, hop, 2)
    shape = 10 * np.log10(np.mean(bins**2, axis=(1, 2)) + 1e-9)
    db = gaussian_filter1d(shape, 7)
    low, high = np.percentile(db, [22, 91])
    if high - low < 2.2 or high < -59:
        return []
    env = gaussian_filter1d(np.clip((db - low) / (high - low), 0, 1), 12)
    grid = np.linspace(start, end, max(2, int((end - start) / 0.795) + 1))
    val = 0.22 + 0.68 * np.interp((grid - start) * 20, np.arange(len(env)), env)
    for normal in (val, val[::-1]):
        for i in range(1, len(normal)):
            rate = 0.265 * (grid[1] - grid[0])
            normal[i] = np.clip(normal[i], normal[i - 1] - rate, normal[i - 1] + rate)
    return [[float(t), round(float(k), 4)] for t, k in zip(grid, val)]


def smooth(x, a, b):
    z = np.clip((x - a) / (b - a), 0, 1)
    return z * z * (3 - 2 * z)


EDGE = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
K = np.ones((3, 3), np.uint8)
LEVELS = np.arange(256, dtype="float32")


def timeslot(faces, dimensions):
    """Keep the original camera stationary in the temporal model, even across digital punch-ins."""
    width, height = dimensions
    valid = np.isfinite(faces[:, :15]).all(1) & (faces[:, 14] > 0.66)
    need(valid.sum() >= 2, "缺少连续脸部引导")
    x = faces[valid, 0] + faces[valid, 2] * 0.5
    cx = float(np.median(x))
    unit = float(np.median(faces[valid, 2]))
    side = min(
        height, width, max(height * 0.80, np.ptp(np.percentile(x, [1, 99])) + unit * 11, unit * 16)
    )
    size = int(side // 2) * 2
    x0 = int(np.clip(cx - size / 2, 0, width - size)) // 2 * 2
    y0 = int(np.clip(np.percentile(faces[valid, 1], 2) - unit * 2.7, 0, height - size)) // 2 * 2
    return x0, y0, size, min(864, size)


def plate(samples, masks):
    """Median of the venue, used to locate microphone and hand edges only. No pixel is pasted."""
    if len(samples) < 6:
        return None
    small = np.stack([cv2.resize(s, (160, 160), interpolation=cv2.INTER_AREA) for s in samples])
    # Look for camera/lighting changes away from the centre. No fixed plate on a moving camera.
    z = small[:, ::2, ::2].astype("float32")
    spread = np.median(np.abs(z - np.median(z, axis=0)), axis=(0, 3))
    if np.median(spread) > 6.0 or np.mean(spread > 15) > 0.30:
        return None
    # Never treat a long stationary pose as evidence of the background.
    result = np.empty_like(samples[0])
    safe = np.zeros(samples[0].shape[:2], np.uint8)
    for offset in range(0, len(result), 48):
        part = slice(offset, offset + 48)
        block = np.stack([im[part] for im in samples])
        valid = np.stack([m[part] < 22 for m in masks])
        count = np.sum(valid, axis=0)
        block[~valid] = 255
        block.sort(axis=0)
        y, x = np.indices(count.shape)
        mid = block[count // 2, y, x]
        lo = block[count // 5, y, x]
        hi = block[(count * 4) // 5, y, x]
        result[part] = mid
        safe[part] = (
            np.uint8(
                (count >= max(3, len(samples) // 7)) & (np.max(cv2.absdiff(hi, lo), axis=-1) < 36)
            )
            * 255
        )
    if (safe > 0).mean() < 0.54:
        return None
    return result, cv2.GaussianBlur(cv2.erode(safe, K), (7, 7), 1.7)


def reference(src, info, take, rect):
    from frame_scan import sample

    x, y, side, size = rect
    w, h = info["upright"]
    roi = (
        (x + 0.01) / w,
        (y + 0.01) / h,
        min(1, (x + side + 0.01) / w),
        min(1, (y + side + 0.01) / h),
    )
    step = max(0.20, (take[1] - take[0]) / 25.1)
    views = []
    for _, pic, _ in sample(src, info, *take, step, roi, size):
        views.append(pic if pic.shape[:2] == (size, size) else cv2.resize(pic, (size, size)))
        if len(views) == 26:
            break
    if len(views) < 6:
        return None
    worker = matte_runtime.Matte(size)
    try:
        masks = [cv2.dilate(worker.run(im), np.ones((19, 19), np.uint8)) for im in views]
    finally:
        worker.close()
    return plate(views, masks)


def guided(rgb, seed):
    """Align a soft edge to the observed luma, without blurring any picture pixels."""
    lum = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype("float32")
    mask = seed.astype("float32")

    def box(z):
        return cv2.boxFilter(z, -1, (7, 7))

    l = box(lum)
    m = box(mask)
    slope = (box(lum * mask) - l * m) / (box(lum * lum) - l * l + 78.0)
    return np.uint8(np.clip(box(slope) * lum + box(m - slope * l + 0.0), 0, 255) + 0.5)


class Shape:
    def __init__(self, empty):
        self.empty = empty
        if empty is not None:
            background, self.reliable = empty
            self.light = cv2.dilate(background, K)
            self.dark = cv2.erode(background, K)
        self.clean = np.uint8(smooth(LEVELS, 14, 53) * 255)
        self.faint = np.uint8(smooth(LEVELS, 4, 26) * 255)

    def mask(self, src, mask, face, points):
        """Restrict changes to the person, visible fingers and a physically adjacent grip."""
        if self.empty is None:
            return guided(src, cv2.GaussianBlur(mask, (5, 5), 1.18))
        x, y, unit = face
        scale = max(0.48, min(2, unit / 45))
        active = cv2.dilate(mask, np.ones((17, 17), np.uint8))
        grips = np.zeros_like(mask)
        if unit >= 5:
            cv2.ellipse(
                active,
                (round(x), round(y + unit * 0.86)),
                (round(unit * 2.57), round(unit * 2.15)),
                0,
                0,
                360,
                247,
                -1,
            )
            if points is not None:
                for j in (5, 6):
                    group = points[j : j + 3 : 2]
                    if not np.isfinite(group).all() or np.min(group[:, 2]) < 0.19:
                        continue
                    a, b = np.rint(group[:, :2]).astype(np.int32)
                    if np.linalg.norm(a - b) > unit * 2.0:
                        continue
                    # A low-confidence wrist may recover detail only on an independently
                    # verified, changed section of a still stage. Never trust the pose alone.
                    cv2.line(
                        grips, tuple(a), tuple(b + (b - a) // 2), 253, max(3, round(1.1 * unit))
                    )
                    if np.min(group[:, 2]) < 0.40:
                        continue
                    cv2.line(
                        active, tuple(a), tuple(b + (b - a) // 2), 252, max(3, round(1.62 * unit))
                    )
        diff = cv2.max(cv2.subtract(src, self.light), cv2.subtract(self.dark, src))
        r, g, b = cv2.split(diff)
        delta = cv2.medianBlur(cv2.max(r, cv2.max(g, b)), 3)
        gain = cv2.min(self.reliable, cv2.min(cv2.LUT(delta, self.clean), active))
        grip = cv2.min(grips, cv2.min(self.reliable, cv2.LUT(delta, self.faint)))
        gain = cv2.max(gain, grip)
        gain = cv2.morphologyEx(gain, cv2.MORPH_CLOSE, EDGE)
        # Require support from the source. Keep the solid interior even on low-contrast clothing.
        center = cv2.erode(mask, np.ones((9, 9), np.uint8))
        core = cv2.min(cv2.erode(mask, K), cv2.LUT(delta, self.faint))
        mixed = cv2.max(
            cv2.min(mask, cv2.bitwise_not(self.reliable)), cv2.max(gain, cv2.max(core, center))
        )
        _, labels, stats, _ = cv2.connectedComponentsWithStats(
            (mixed > 71).astype("uint8"), connectivity=8
        )
        connected = np.uint8(stats[:, cv2.CC_STAT_AREA] > max(36.0, 68 * scale**2)) * 255
        connected[0] = 0
        mixed = cv2.min(mixed, cv2.dilate(connected[labels], EDGE))
        close = cv2.morphologyEx(mixed, cv2.MORPH_CLOSE, EDGE)
        edge = guided(src, cv2.GaussianBlur(close, (7, 7), 1.1))
        edge = cv2.min(
            edge,
            cv2.max(cv2.LUT(delta, self.faint), cv2.max(center, cv2.bitwise_not(self.reliable))),
        )
        return cv2.addWeighted(edge, 0.89, cv2.GaussianBlur(edge, (0, 0), 1.85), 0.11, 0)


class Session:
    """Temporal masks in the original frame; reframing, light and captions are separate."""

    def __init__(self, rect, empty, faces, body, dims, worker):
        self.rect = rect
        self.key = Shape(empty)
        self.faces = faces
        self.body = body
        self.dims = dims
        self.worker = worker
        self.total = 0
        self.skipped = 0
        self.last = None
        self.alpha = None
        self.tone = LiveTone()
        self.low = 0.0
        self.high = 0.0

    @classmethod
    def create(cls, source, info, take, guides):
        faces, body, _ = guides
        rect = timeslot(faces, info["upright"])
        empty = reference(source, info, take, rect)
        return cls(rect, empty, faces, body, info["upright"], matte_runtime.Matte(rect[-1]))

    def close(self):
        if self.worker is not None:
            self.worker.close()
            self.worker = None

    def get(self, raw, i, t, pos, dim):
        x, y, side, size = self.rect
        roi = raw[y : y + side, x : x + side]
        if size != side:
            roi = cv2.resize(roi, (size, size), interpolation=cv2.INTER_AREA)
        coarse = self.worker.run(roi)
        self.total += 1
        count = np.mean(coarse > 130)
        if not 0.005 < count < 0.94:
            self.skipped += 1
            self.alpha = None
            return None
        f = self.faces[i]
        box = np.array([x, y, side, side], float)
        points = pose_for_frame(self.body, t, box, self.dims, (size, size))
        face = (
            (f[0] + f[2] * 0.5 - x) * size / side,
            ((f[5] + f[7]) * 0.5 - y) * size / side,
            f[2] * size / side,
        )
        if not np.isfinite(face).all() or f[14] < 0.55:
            face = (0.0, 0.0, 0.0)
        mask = self.key.mask(roi, coarse, face, points)
        if self.last is not None:
            weight = cv2.LUT(
                cv2.absdiff(self.last, mask), np.uint8(76 * (1 - smooth(LEVELS, 6, 57)))
            )
            mask = cv2.add(
                cv2.multiply(self.last, weight, scale=1.0 / 255),
                cv2.multiply(mask, cv2.bitwise_not(weight), scale=1.0 / 255),
            )
        self.last = mask
        self.alpha = project(mask, self.rect, pos, dim)
        return self.alpha

    def report(self):
        return {
            "name": "RVM MobileNetV3",
            "frames": self.total,
            "source_checked_edges": self.key.empty is not None,
            "fallback_frames": self.skipped,
            "interior_lift_limit": 6,
            "phrase_level_span": round(self.high - self.low, 4) if self.total else 0,
        }

    def shade(self, rgb, mask, level, strength, detail):
        """Always keep the original full-frame colour. A mask can only add a small interior lift."""
        if not strength:
            return rgb
        base = self.tone.draw(rgb, strength, detail)
        if mask is None:
            return base
        light = float(np.clip(level, 0, 1))
        if self.total <= 1:
            self.high = light
            self.low = light
        self.high = max(self.high, light)
        self.low = min(self.low, light)
        width = base.shape[1]
        small = cv2.resize(mask, (270, 480), interpolation=cv2.INTER_AREA)
        interior = cv2.erode(small, np.ones((9, 9), np.uint8))
        feather = cv2.GaussianBlur(smooth(interior.astype(np.float32), 172, 249), (0, 0), 3)
        feather = cv2.resize(feather, (width, base.shape[0]))
        confidence = cv2.LUT(mask, np.float32(smooth(LEVELS, 175, 242)))
        level_y = cv2.cvtColor(base, cv2.COLOR_RGB2GRAY)
        response = cv2.LUT(
            level_y, np.float32(smooth(LEVELS, 14, 71) * (1 - smooth(LEVELS, 160, 228)))
        )
        amount = feather * confidence * response * (strength * (1.75 + 4.25 * light))
        lift = np.uint8(np.rint(np.clip(amount, 0, 6)))
        return cv2.add(base, cv2.merge([lift, lift, lift]))


def project(mask, rect, pos, dim):
    x, y, side, size = rect
    width, height = dim
    sx, sy, cw, ch = pos
    matrix = np.float32([[cw / width, 0, sx - x], [0, ch / height, sy - y]]) * (size / side)
    return cv2.warpAffine(
        mask,
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_CONSTANT,
    )
