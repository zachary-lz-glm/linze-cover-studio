"""Shot-aware local re-lighting. Geometry is immutable. Face geometry stays in RAM."""

import os
import select
import subprocess
import time

import cv2
import numpy as np
from audio_chain import keys, scalar
from picture_setup import SDK, status
from portrait_scan import COLUMNS, FACETS
from scipy.ndimage import gaussian_filter1d, median_filter, uniform_filter1d
from studio import need


def ramp(x, a, b):
    u = np.clip((x - a) / (b - a), 0, 1)
    return u * u * (3 - 2 * u)


def smooth_tracks(rows, fps):
    """Fill tiny gaps for framing, taper treatment before an unreliable detection."""
    n = len(rows)
    need(rows.shape == (n, COLUMNS) and n > 1, "定位时钟异常")
    valid = (
        (np.isfinite(rows[:, :15]).all(1))
        & (rows[:, 14] > 0.56)
        & (rows[:, 2] > 15)
        & (rows[:, 3] > 18)
    )
    if valid.sum() < 2:
        return np.zeros((n, COLUMNS + 3), np.float32)
    safe = valid & np.isfinite(rows[:, 15:]).all(1)
    x = np.arange(n)
    width = np.maximum(1, np.nan_to_num(rows[:, 2]))
    filled = np.zeros_like(rows)
    for k, series in enumerate(rows.T):
        known = valid if k < 15 else safe
        if not known.any():
            continue
        y = np.interp(x, x[known], series[known])
        robust = median_filter(y, 3, mode="nearest")
        filled[:, k] = gaussian_filter1d(
            robust, max(0.5, fps * (0.055 if k in (2, 3) else 0.025)), mode="nearest"
        )
    # Distractor or face drifting out from behind the microphone.
    disagreement = np.hypot(filled[:, 8] - rows[:, 8], filled[:, 9] - rows[:, 9]) / width
    motion = np.hypot(*np.gradient(filled[:, 8:10], axis=0).T) / np.maximum(filled[:, 2], 20) * fps
    trusted = valid & (disagreement < 0.24)
    mesh = uniform_filter1d(safe.astype(float), max(3, round(fps * 0.18)), mode="nearest")
    weight = ramp(filled[:, 14], 0.56, 0.88) * ramp(filled[:, 2], 18, 41)
    weight *= 1 - 0.52 * ramp(motion, 5, 12)
    score = uniform_filter1d(trusted.astype(float), max(3, round(fps * 0.18)), mode="nearest")
    weight *= ramp(score, 0.36, 0.95)
    eye = filled[:, 6:8] - filled[:, 4:6]
    baseline = np.linalg.norm(eye, axis=1)
    aspect = baseline / np.maximum(filled[:, 2], 1)
    tilt = eye[:, 0] / np.maximum(baseline, 0.01)
    # Fade before a steep profile or dropout. Never brighten a missing face.
    validity = trusted & ramp(tilt, 0.50, 0.68).astype(bool) & (aspect > 0.13) & (aspect < 0.76)
    projection = ramp(aspect, 0.13, 0.31) * (1 - ramp(aspect, 0.63, 0.76)) * ramp(tilt, 0.50, 0.68)
    quality = gaussian_filter1d(weight * projection, max(0.8, 0.063 * fps))
    margin = uniform_filter1d(validity.astype(float), max(3, round(0.21 * fps)))
    quality *= ramp(margin, 0.42, 1.0) * validity
    # A mesh gap may not switch the lighting on/off. Only the exclusion shape changes.
    mesh_blend = gaussian_filter1d(mesh, max(0.8, fps * 0.09))
    return np.column_stack((filled, quality, mesh_blend * safe, mesh_blend)).astype("float32")


class Pixel:
    def __init__(self, size=288):
        self.size = size
        command = [str(SDK / "linze-gpu"), str(SDK), str(size), ".32", ".135", ".065"]
        self.worker = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
        self.calls = 0

    def run(self, x):
        z = cv2.cvtColor(
            cv2.resize(x, (self.size, self.size), interpolation=cv2.INTER_CUBIC),
            cv2.COLOR_RGB2RGBA,
        )
        data = memoryview(z).cast("B")
        source = self.worker.stdin.fileno()
        dest = self.worker.stdout.fileno()
        read = bytearray()
        deadline = time.monotonic() + 10
        while data or len(read) < z.nbytes:
            wait = max(0, deadline - time.monotonic())
            ready, write, _ = select.select([dest], [source] if data else [], [], wait)
            if not ready and not write:
                raise ValueError("GPUPixel 没有在时限内返回图像")
            if write:
                data = data[os.write(source, data[:8192]) :]
            if ready:
                chunk = os.read(dest, min(65536, z.nbytes - len(read)))
                if not chunk:
                    raise ValueError("GPUPixel 输出中断")
                read.extend(chunk)
        out = np.frombuffer(read, np.uint8).reshape(z.shape)
        self.calls += 1
        if self.calls == 1:
            need(np.max(abs(out[:, :, 3].astype(float) - 255)) <= 1, "滤镜通道异常")
            need(float(np.mean(cv2.absdiff(z, out))) < 28, "滤镜色彩或帧方向异常")
        delta = out[:, :, :3].astype(np.float32) - z[:, :, :3]
        return cv2.resize(delta, (x.shape[1], x.shape[0]), interpolation=cv2.INTER_LINEAR)

    def close(self):
        try:
            self.worker.stdin.close()
            self.worker.wait(timeout=4)
        except (OSError, subprocess.TimeoutExpired):
            self.worker.terminate()
            self.worker.wait(timeout=5)
        self.worker.stdout.close()


def portrait_settings(c):
    keys(c, "strength clarity fill backend")
    engine = c.get("backend", "auto")
    need(engine in ("auto", "gpupixel", "local", "off"), "未知人像处理器")
    return (
        0 if engine == "off" else scalar(c.get("strength", 0.78), 0, 1),
        scalar(c.get("clarity", 0.65), 0, 1),
        scalar(c.get("fill", 0.70), 0, 1),
        engine,
    )


class Portrait:
    def __init__(self, rows, fps, cfg):
        self.amount, self.clarity, self.fill, self.mode = portrait_settings(cfg)
        self.track = smooth_tracks(rows, fps)
        self.native = None
        self.calls = 0
        self.using_mesh = 0
        self.level = None
        self.reasons = []
        self.lift = []
        self.total = len(rows)
        self.applied = 0
        if self.amount and self.mode in ("auto", "gpupixel"):
            if status()["gpupixel"]:
                try:
                    self.native = Pixel()
                except OSError as err:
                    if self.mode == "gpupixel":
                        raise
                    self.reasons.append(str(err))
            elif self.mode == "gpupixel":
                raise ValueError("当前环境未安装 GPUPixel")
            else:
                self.reasons.append("按本机条件使用保边柔肤与分区补光")

    def report(self):
        return {
            "frames": self.total,
            "enabled": self.applied,
            "gpu_frames": self.calls,
            "contour_frames": self.using_mesh,
            "skipped": self.total - self.applied,
            "median_skin_change": round(float(np.median(self.lift)), 3) if self.lift else 0,
            "reasons": self.reasons,
            "geometry": "unchanged",
        }

    def close(self):
        if self.native is not None:
            self.native.close()
            self.native = None

    def apply(self, rgb, index, rect, cut=False, guide=False):
        face = self.track[index]
        if cut:
            self.level = None
        if not self.amount or face[-3] <= 0.025:
            return rgb
        x, y, w, _h = rect
        zoom = rgb.shape[1] / w
        a, b, fw, fh = face[:4]
        center = (np.array([a + fw * 0.5, b + fh * 0.51]) - [x, y]) * zoom
        fw = float(fw * zoom)
        fh = float(fh * zoom)
        if min(fw, fh) < 32 or fw > rgb.shape[1] * 0.91:
            return rgb
        radius = int(np.ceil(max(fw, fh) * 0.91))
        l, t = np.maximum(0, np.rint(center - radius)).astype(int)
        r, d = np.minimum(rgb.shape[1::-1], np.rint(center + radius)).astype(int)
        if min(r - l, d - t) < 1.4 * radius:
            return rgb
        x0, y0 = center - [l, t]
        crop = rgb[t:d, l:r]
        original = crop.astype(np.float32)
        rows, cols = crop.shape[:2]
        base_pts = (face[4:14].reshape(-1, 2) - [x, y]) * zoom - [l, t]
        le, re, nose, lm, rm = base_pts
        unit = re - le
        distance = np.linalg.norm(unit)
        if distance < fw * 0.13 or distance > fw * 0.76:
            return rgb
        ca, sa = unit / distance
        if ca < 0.5:
            return rgb
        yy, xx = np.ogrid[:rows, :cols]
        xx = xx.astype("float32")
        yy = yy.astype("float32")

        def ellipse(c, rx, ry):
            u, v = xx - np.float32(c[0]), yy - np.float32(c[1])
            return ((u * ca + v * sa) / rx) ** 2 + ((v * ca - u * sa) / ry) ** 2

        region = ellipse((x0, y0), fw * 0.54, fh * 0.52)
        mask = (1 - ramp(region, 0.53, 1.07)).astype("float32")
        features = np.minimum(
            ellipse(le, fw * 0.24, fh * 0.131), ellipse(re, fw * 0.24, fh * 0.131)
        )
        block = 1 - ramp(
            np.minimum(features, ellipse((lm + rm) * 0.5, fw * 0.38, fh * 0.184)),
            0.63,
            1.32,
        )
        # In a live cover the hand and microphone usually enter from below the mouth.
        below = ramp(
            yy,
            float(min(lm[1], rm[1]) - fh * 0.06),
            float(max(lm[1], rm[1]) + fh * 0.10),
        )
        block = np.maximum(block, below * 0.97)
        q = float(face[-2])
        if q > 0.04:
            self.using_mesh += 1
            geometry = (face[15:-3].reshape(-1, 2) - [x, y]) * zoom - [l, t]
            start = 0
            shape = np.zeros((rows, cols), np.uint8)
            protect = np.zeros_like(shape)
            for i, part in enumerate(FACETS[:4]):
                p = np.round(geometry[start : start + len(part)]).astype(np.int32)
                hull = cv2.convexHull(p)
                cv2.fillConvexPoly(shape if i == 0 else protect, hull, 255)
                start += len(part)
            expand = max(1, round(0.035 * fw))
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * expand + 1, 2 * expand + 1))
            a = cv2.GaussianBlur(shape, (0, 0), max(1.3, fw * 0.058)).astype("float32") / 255
            b = (
                cv2.GaussianBlur(cv2.dilate(protect, kernel), (0, 0), max(1.3, fw * 0.032)).astype(
                    "float32"
                )
                / 255
            )
            mask *= 1 - q * 0.84 * (1 - a)
            block = np.maximum(block, q * b)
        rr, gg, bb = cv2.split(original)
        lum = 0.2126 * rr + 0.7152 * gg + 0.0722 * bb
        skin = ramp(rr - bb, 9, 36) * ramp(rr - gg, 3, 18) * (1 - ramp(rr - gg, 69, 96))
        skin *= ramp(gg - bb, -17, 2) * ramp(lum, 38, 88) * (1 - ramp(lum, 190, 236))
        skin = cv2.GaussianBlur(skin.astype("float32"), (0, 0), max(0.65, fw * 0.011))
        m = (mask * skin * (1 - block)).astype(np.float32)
        bright = m > 0.31
        if bright.sum() < max(18, 0.005 * fw * fh):
            return rgb
        strength_scale = ramp(float(bright.sum()) / (fw * fh), 0.005, 0.058)
        level = float(np.median(lum[bright]))
        if self.level is None or abs(level - self.level) > 43:
            self.level = level
        self.level = self.level * 0.87 + level * 0.13
        trust = float(face[-3]) * (0.65 + 0.35 * float(face[-1]))
        strength = self.amount * trust * strength_scale
        ad = max(0.30, min(1.13, (210 - self.level) / 68))
        if self.native is not None:
            try:
                delta = self.native.run(crop)
                self.calls += 1
            except (ValueError, OSError) as e:
                self.close()
                if self.mode == "gpupixel":
                    raise
                self.reasons.append(str(e))
                delta = None
        else:
            delta = None
        if delta is None:
            soft = cv2.bilateralFilter(crop, 7, 19, 2.3).astype(np.float32)
            delta = (soft - original) * 0.41 + np.array([3.5, 6, 7.5], np.float32)
        # Preserve the image's own fine detail. Bound the operator and never warp eyes or mouth.
        broad = cv2.GaussianBlur(original, (0, 0), max(1.1, fw * 0.032))
        fine = original - cv2.GaussianBlur(original, (0, 0), 1.05)
        hue = (lum[:, :, None] - original) * np.array([0.019, 0.025, 0.033], np.float32)
        toward = np.clip((nose[0] - x0) / fw, -0.33, 0.33)
        direction = np.clip(1.0 + toward * (xx - x0) / fw, 0.82, 1.18)
        exposure = ad * self.fill * (0.46 + 0.6 * (1 - ramp(lum, 95, 203))) * direction
        correction = (
            delta * 0.53 + hue + exposure[:, :, None] * np.array([11, 14, 16.5], np.float32)
        )
        correction += fine * 0.15
        beautified = m[:, :, None] * np.clip(correction, -6, 19)
        detail = original - broad
        sharp = detail * 0.19 + fine * 0.18
        detailmask = mask * ramp(lum, 25, 70) * (1 - ramp(lum, 200, 240)) * (1 - 0.89 * below)
        out = beautified + np.clip(sharp, -5.0, 5.0) * detailmask[:, :, None] * self.clarity
        out *= strength
        changed = np.clip(np.rint(original + out), 0, 255).astype(np.uint8)
        self.lift.append(float(np.mean(out[bright], axis=0).mean()))
        self.applied += 1
        if guide:
            changed = (np.dstack([mask, m, block]) * 255).clip(0, 255).astype(np.uint8)
        rgb[t:d, l:r] = changed
        return rgb
