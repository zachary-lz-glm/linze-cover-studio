"""A continuous full-frame colour transform for live footage.

No foreground mask enters this path. The same input colour is treated the same
way on a shirt, microphone and sign. Spatial variation is limited to a fixed
broad exposure roll-off at the edges of the frame.
"""

from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.interpolate import PchipInterpolator


def ramp(values, lo, hi):
    z = np.clip((values - lo) / (hi - lo), 0, 1)
    return z * z * (3 - 2 * z)


@lru_cache(maxsize=4)
def palette():
    size = 41
    # Pillow's table index varies fastest along red.
    blue, green, red = np.mgrid[0:size, 0:size, 0:size].astype(np.float32) * 255 / (size - 1)
    rgb = np.stack([red, green, blue], axis=-1)
    y = rgb @ np.float32([0.2126, 0.7152, 0.0722])
    vivid = ramp(np.ptp(rgb, axis=-1), 48, 121)
    warm = ramp(red - blue, 51, 102) * ramp(red - green, 37, 81)
    cool = ramp(blue - red, 35, 135)
    white = ramp(y, 129, 217)
    saturation = 1.015 - 0.405 * vivid - 0.06 * warm
    curve = PchipInterpolator(
        [0, 16, 48, 90, 128, 175, 215, 237, 255], [4, 14, 42, 93, 136, 182, 218, 234, 248]
    )
    mapped = curve(y) * (1.0 - 0.03 * vivid)
    balanced = (rgb - y[..., None]) * saturation[..., None] + mapped[..., None]
    balanced[..., 0] += 1.0 - 4.4 * white - 1.7 * cool
    balanced[..., 1] += 1.2 + 2.0 * cool
    balanced[..., 2] += 3.8 + 4.2 * white - 2.1 * vivid + cool
    return ImageFilter.Color3DLUT(
        size, np.clip(balanced.reshape(-1, 3) / 255.0, 0, 1).astype(np.float32)
    )


class LiveTone:
    def __init__(self):
        self.map = palette()
        self.field = None

    def draw(self, rgb, strength, detail=0.0):
        if strength == 0:
            return rgb
        h, w = rgb.shape[:2]
        if self.field is None or self.field.shape != rgb.shape:
            y, x = np.mgrid[0:1:480j, 0:1:270j].astype(np.float32)
            edge = 0.092 * ramp(np.abs(x - 0.48), 0.18, 0.60)
            head = 0.212 * (1.0 - ramp(y, 0, 0.328))
            foot = 0.132 * ramp(y, 0.6, 1.0)
            field = cv2.resize(1.0 - 0.96 * (edge + head + foot), (w, h))
            self.field = cv2.merge([field] * 3)
        graded = np.asarray(Image.fromarray(rgb).filter(self.map))
        result = cv2.multiply(graded, self.field, dtype=cv2.CV_8U)
        if detail:
            # Optional whole-picture microcontrast, capped to avoid a hard outline.
            lum = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
            diff = cv2.subtract(
                lum, cv2.GaussianBlur(lum, (0, 0), max(0.65, w / 675)), dtype=cv2.CV_16S
            )
            gain = np.rint(np.clip(diff * (0.36 * detail), -3.0, 3.0)).astype(np.int16)
            result = cv2.add(result, cv2.merge([gain] * 3), dtype=cv2.CV_8U)
        return cv2.addWeighted(rgb, 1.0 - strength, result, strength, 0.0)


class EdgeReview:
    """Compare identical coordinates before and after stage light, without a segmentation model."""

    SIZE = (306, 544)

    def __init__(self, start):
        self.start = float(start)
        self.frames = self.measured = self.points = self.dark = self.flagged = 0
        self.peaks = {}

    def observe(self, before, after, frame, timestamp):
        # Leave out the intended edge falloff. Sample ~40k points on a 1080x1920 frame.
        h, w = before.shape[:2]
        grid = np.s_[round(h * 0.15) : round(h * 0.88) : 6, round(w * 0.05) : round(w * 0.95) : 6]
        a = np.ascontiguousarray(before[grid])
        self.frames += 1
        if a.size == 0:
            return
        y = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
        contrast = cv2.subtract(y, cv2.erode(y, np.ones((5, 5), np.uint8)))
        pale = cv2.inRange(a, (122, 122, 122), (255, 255, 255))
        edges = (pale > 0) & (y >= 158) & (contrast >= 38)
        count = int(np.count_nonzero(edges))
        if count < 64:
            return
        self.measured += 1
        self.points += count
        z = cv2.cvtColor(np.ascontiguousarray(after[grid]), cv2.COLOR_RGB2GRAY)
        change = edges & (cv2.subtract(y, z) > 32)
        dark = int(np.count_nonzero(change))
        self.dark += dark
        if dark < 12 or dark / count < 0.03:
            return
        self.flagged += 1
        t = float(timestamp) - self.start
        slot = int(t)
        peak = (dark / count, int(frame), float(timestamp))
        if slot in self.peaks and peak[0] <= self.peaks[slot][0]:
            return
        # Only a handful of low-resolution thumbnails survive. A long scene under
        # strong lighting must not retain hundreds of full camera frames.
        if slot not in self.peaks and len(self.peaks) >= 15:
            weakest = min(self.peaks, key=lambda k: (self.peaks[k][0], -k))
            if self.peaks[weakest][0] >= peak[0]:
                return
            del self.peaks[weakest]
        raw = cv2.resize(before, self.SIZE, interpolation=cv2.INTER_AREA)
        marked = cv2.resize(after, self.SIZE, interpolation=cv2.INTER_AREA)
        rows, cols = np.nonzero(change)
        y = ((grid[0].start + 6 * rows + 0.5) * self.SIZE[1] / h).astype(int)
        x = ((grid[1].start + 6 * cols + 0.5) * self.SIZE[0] / w).astype(int)
        dots = np.zeros(marked.shape[:2], np.uint8)
        dots[y, x] = 1
        marked[cv2.dilate(dots, np.ones((3, 3), np.uint8)) > 0] = (249, 47, 78)
        self.peaks[slot] = (*peak, raw, marked)

    def report(self):
        # Separate nearby peaks so the review list covers distinct parts of the performance.
        marks = []
        for ratio, frame, at, _, _ in sorted(self.peaks.values(), key=lambda p: (-p[0], p[1])):
            if all(abs(at - m["source_s"]) >= 1.0 for m in marks):
                marks.append(
                    {
                        "frame": frame,
                        "source_s": round(at, 4),
                        "film_s": round(at - self.start, 4),
                        "darkened_fraction": round(ratio, 5),
                    }
                )
            if len(marks) == 5:
                break
        return {
            "frames": self.frames,
            "measured_frames": self.measured,
            "edge_samples": self.points,
            "darkened_samples": self.dark,
            "review_frames": self.flagged,
            "moments": sorted(marks, key=lambda m: m["frame"]),
            "note": "仅比较舞台调光前后的浅色边缘。招牌和衣料都会计入。无采样时无法判断，仍须复看压制片。",
        }

    def sheet(self, folder, marks):
        """Show the actual encoded frame next to the lighting change, never mark the movie."""
        from runtime import FONT, asset
        from studio import call, exe, need

        if not marks:
            return None
        w, h = self.SIZE
        picks = "+".join(f"eq(n,{m['frame']})" for m in marks)
        content = call(
            [
                exe("ffmpeg"),
                "-v",
                "error",
                "-nostdin",
                "-xerror",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                folder / "review.mp4",
                "-map",
                "0:v:0",
                "-an",
                "-vf",
                f"select='{picks}',scale={w}:{h}:flags=area:in_color_matrix=bt709:out_range=full,format=rgb24",
                "-fps_mode",
                "passthrough",
                "-frames:v",
                len(marks),
                "-f",
                "rawvideo",
                "pipe:1",
            ]
        )
        need(len(content) == len(marks) * w * h * 3, "未读到对应的成片帧")
        encoded = np.frombuffer(content, np.uint8).reshape(-1, h, w, 3)
        pairs = {frame: (a, b) for _, frame, _, a, b in self.peaks.values()}
        canvas = Image.new("RGB", (3 * w + 84, 124 + (h + 76) * len(marks)), "#f7f4ec")
        draw = ImageDraw.Draw(canvas)
        title = ImageFont.truetype(str(asset(FONT)), 30)
        face = ImageFont.truetype(str(asset(FONT)), 21)
        draw.text((30, 14), "舞台亮边复查", "#192e33", title)
        draw.text(
            (251, 23), "红点标记调光后变暗的采样点，请核对衣缘、话筒和灯牌。", "#50575b", face
        )
        for j, text in enumerate(("调光前", "调光后 · 变化位置", "压制成片")):
            draw.text((30 + j * (w + 12), 79), text, "#81482f", face)
        for j, (mark, film) in enumerate(zip(marks, encoded, strict=True)):
            y = 122 + j * (h + 76)
            for i, rgb in enumerate((*pairs[mark["frame"]], film)):
                canvas.paste(Image.fromarray(rgb), (30 + i * (w + 12), y))
            text = (
                f"成片 {mark['film_s']:.3f} 秒　/　原片 {mark['source_s']:.3f} 秒"
                f"　/　成片帧号 {mark['frame']}（从 0 计）"
            )
            draw.text((30, y + h + 10), text, "#343f46", face)
        name = "亮边复查.jpg"
        canvas.save(folder / name, quality=94, subsampling=0)
        return name
