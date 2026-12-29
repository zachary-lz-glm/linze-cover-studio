"""Typography for a real performance. Use the checked title and the actual sung lines only."""

from functools import lru_cache

import cv2
import numpy as np
import runtime as rt
from PIL import Image, ImageDraw, ImageFont
from studio import need

ASSETS = rt.HERE.parent / "assets/performance"
PINS = rt.PERFORMANCE_PINS
BRUSH = "mashanzheng/MaShanZheng-Regular.ttf"
SERIF = "notoserifsc/NotoSerifSC[wght].ttf"


@lru_cache(maxsize=56)
def font(which, size, weight):
    path = rt.asset(rt.FONT) if which == "sans" else ASSETS / (BRUSH if which == "brush" else SERIF)
    face = ImageFont.truetype(str(path), size)
    if which != "brush":
        face.set_variation_by_axes([weight])
    return face


def cjk(text):
    return all(0x3400 <= ord(c) <= 0x9FFF for c in text)


def letters(text, family, size, gap, weight, width):
    need(
        isinstance(text, str) and len(text) <= 96 and text.strip() and text.isprintable(),
        "请提供已核准的单行短句",
    )
    if family == "brush" and not cjk(text):
        family = "serif"
    spaced = cjk(text)
    minimum = 32 if size < 50 else 40
    while size >= minimum:
        use = font(family, size, weight)
        needed = use.getlength(text) + (len(text) - 1) * gap * spaced
        if needed <= width:
            break
        size -= 2
    else:
        raise ValueError("这句太长，请按真实唱法分成两行")
    line = Image.new("L", (int(width) + size * 2, size * 3))
    pen = ImageDraw.Draw(line)
    if spaced:
        for i, ch in enumerate(text):
            pen.text((size + i * (size + gap), size * 1.5), ch, font=use, fill=255, anchor="lm")
    else:
        pen.text((size, size * 1.5), text, font=use, fill=255, anchor="lm")
    box = line.getbbox()
    need(box is not None, "字体无法显示这句")
    return line.crop(box)


def ease(k):
    x = max(0.0, min(1.0, k))
    return x * x * (3 - 2 * x)


class Ink:
    def __init__(self, bitmap, cream=(255, 250, 237), heavy=1.0, lyric=False):
        pix = np.pad(np.asarray(bitmap, dtype=np.uint8), 42)
        self.ink = pix.astype(np.float32) / 255
        if lyric:
            # A soft local shadow keeps the same contrast on a white shirt and a dark stage.
            edge = cv2.dilate(self.ink, np.ones((5, 5), np.uint8))
            core = cv2.GaussianBlur(edge, (0, 0), 1.25)
            halo = cv2.GaussianBlur(edge, (0, 0), 11)
            drop = np.roll(cv2.GaussianBlur(edge, (0, 0), 4), 4, axis=0)
            self.shadow = np.clip(0.41 * core + 0.58 * halo + 0.46 * drop, 0, 0.8)
        else:
            outline = cv2.dilate(self.ink, np.ones((3, 3), np.uint8))
            core = cv2.GaussianBlur(outline, (0, 0), 1.45)
            shade = cv2.GaussianBlur(outline, (0, 0), 6)
            glow = cv2.GaussianBlur(outline, (0, 0), 14)
            self.shadow = np.clip(
                (core * 0.47 + np.roll(shade, 4, axis=0) * 0.65 + glow * 0.54) * heavy, 0, 0.86
            )
        self.color = np.float32(cream)

    def show(self, rgb, x, y, opacity, mask=None, wipe=1.0):
        if opacity < 0.006:
            return
        h, w = self.ink.shape
        x = round(x - w * 0.5)
        y = round(y - h * 0.5)
        l, t = max(0, x), max(0, y)
        r, b = min(rgb.shape[1], x + w), min(rgb.shape[0], y + h)
        if l >= r or b <= t:
            return
        win = np.s_[t - y : b - y, l - x : r - x]
        clip = rgb[t:b, l:r]
        factor = opacity
        if mask is not None:
            factor = factor * (1 - mask[t:b, l:r].astype(np.float32) / 255.0)
        if wipe < 1.0:
            factor = (
                factor
                * np.clip((wipe * 1.32 - (np.arange(l, r, dtype=np.float32) - x) / w) / 0.30, 0, 1)[
                    None, :
                ]
            )
        alpha = (self.ink[win] * factor)[:, :, None]
        shadow = (self.shadow[win] * factor)[:, :, None]
        clip[:] = np.clip(clip * (1 - shadow) * (1 - alpha) + alpha * self.color + 0.5, 0, 255)


class Captions:
    def __init__(self, song, caps, start, end, y=0.712, opening="brush", credit="", align="center"):
        need(align in ("center", "left"), "字幕对齐仅支持 center 或 left")
        self.align = align
        self.coda = start + 0.70 * (end - start)
        need(opening in ("brush", "serif", "none"), "未知片名字体")
        need(
            isinstance(credit, str) and len(credit) <= 12 and (not credit or credit.isprintable()),
            "请核对片头署名",
        )
        self.start = start
        self.title = None
        self.credit = None
        self.lines = []
        self.y = round(1920 * y)
        self.duration = min(3.15, (end - start) * 0.39)
        if song and opening != "none":
            # If the approved first line already contains the song name, never print it twice.
            conflict = next(
                (l for l, r, s in caps if l < start + self.duration and song in s), None
            )
            if conflict is not None:
                self.duration = min(self.duration, max(0, conflict - start - 0.06))
        if song and opening != "none" and self.duration >= 0.8:
            family = opening if len(song) <= 6 else "serif"
            if len(song) <= 18 and song.strip() and song.isprintable():
                size = 143 if family == "brush" else 116
                banner = letters(song, family, size, -7 if family == "brush" else 11, 705, 774)
                if family == "brush":
                    banner = banner.rotate(4.25, resample=Image.Resampling.BICUBIC, expand=True)
                self.title = Ink(banner, (255, 245, 217), 0.87)
                if credit:
                    self.credit = Ink(letters(credit, "sans", 40, 7, 560, 650), (251, 243, 224))
        for j, (l, r, txt) in enumerate(caps):
            clauses = txt.splitlines()
            need(1 <= len(clauses) <= 2 and all(s.strip() for s in clauses), "请核准每句字幕")
            short = len(clauses) == 1 and len(txt) < 4
            weight = 700
            last = j == len(caps) - 1 and short and r > start + 0.66 * (end - start)
            inks = [
                Ink(
                    letters(
                        t,
                        "serif",
                        94 if last else 81 if short else 77,
                        14 if short else 8,
                        weight,
                        788,
                    ),
                    (255, 240, 211) if last else (255, 252, 244),
                    lyric=True,
                )
                for t in clauses
            ]
            self.lines.append((l, r, inks))

    @staticmethod
    def center_x(art, align, end_word):
        if align == "left" and not end_word:
            return 118 + (art.ink.shape[1] - 84) / 2
        return 502

    def apply(self, rgb, t, foreground=None):
        since = t - self.start
        if self.title is not None and since < self.duration:
            enter = ease(since / 0.39)
            opacity = ease((self.duration - since) / 0.48)
            self.title.show(rgb, 516, 200 + 8 * (1.0 - enter), opacity, foreground)
            if self.credit:
                self.credit.show(
                    rgb,
                    515,
                    365 + 8 * (1.0 - enter),
                    opacity * ease((since - 0.08) / 0.34),
                    foreground,
                )
        for l, r, parts in self.lines:
            if l <= t < r:
                age = t - l
                opacity = min(ease((age + 0.035) / 0.12), ease((r - t) / 0.128))
                for j, art in enumerate(parts):
                    art.show(
                        rgb,
                        self.center_x(
                            art,
                            self.align,
                            l > self.coda and len(parts) == 1 and art.ink.shape[1] - 84 < 236,
                        ),
                        self.y + 8 * (1 - ease(age / 0.21)) + (j - (len(parts) - 1) * 0.5) * 87,
                        opacity,
                    )
                break
        return rgb


def place(captions, take, times, rects, body, dims, fixed=None, align="auto"):
    """Choose one consistent baseline. Count likely hand/caption conflicts at observed times."""
    from audio_chain import scalar

    if fixed is not None:
        fixed = scalar(fixed, 0.22, 0.744)
    center = 0.710 if fixed is None else fixed
    need(align in ("auto", "left", "center"), "字幕对齐仅支持 auto、center 或 left")
    base = "center" if align == "auto" else align
    result = {
        "height": center,
        "align": base,
        "measured": 0,
        "manual": fixed is not None or align != "auto",
        "review_seconds": [],
    }
    if not captions or body is None or not len(body):
        return result
    # Use the actual glyph bounds. Do not move a line while the singer is moving.
    lines = Captions("", captions, *take, opening="none").lines
    frames = np.interp(body[:, 0], times, np.arange(len(times))).round().astype(int)
    pose = body[:, 1:].reshape(-1, 13, 3)[:, 5:9]
    windows = rects[frames]
    xy = (pose[:, :, :2] * np.asarray(dims) - windows[:, None, :2]) / windows[:, None, 2:]
    visible = np.isfinite(pose).all(2) & (pose[:, :, 2] > 0.55)
    rows = []
    for l, r, marks in lines:
        moment = (body[:, 0] >= l) & (body[:, 0] < r)
        for j, mark in enumerate(marks):
            offset = (j - (len(marks) - 1) * 0.5) * 87 / 1920
            w = (mark.ink.shape[1] - 84) / 2160 + 0.043
            h = (mark.ink.shape[0] - 84) / 3840 + 0.028
            coda = (
                l > take[0] + 0.70 * (take[1] - take[0])
                and len(marks) == 1
                and mark.ink.shape[1] - 84 < 236
            )
            rows.append((visible & moment[:, None], w, h, offset, mark, coda))

    def conflicts(height, side):
        overlap = np.zeros(len(body), bool)
        for ok, w, h, off, art, coda in rows:
            x = Captions.center_x(art, side, coda) / 1080.0
            overlap |= np.any(
                ok & (np.abs(xy[:, :, 0] - x) < w) & (np.abs(xy[:, :, 1] - height - off) < h),
                axis=1,
            )
        return overlap

    initial = conflicts(center, base)
    trial = [center]
    if fixed is None:
        trial.extend(
            [0.696, 0.719]
            if any(len(m) == 2 for _, _, m in lines)
            else [0.696, 0.723, 0.735, 0.738]
        )
    layouts = ["center", "left"] if align == "auto" else [align]

    def cost(item):
        h, side = item
        # Keep the whole passage aligned. A change of alignment must save several collisions.
        return (
            int(conflicts(h, side).sum())
            + 0.08 * abs(h - center) * len(body)
            + (3 if side != base else 0)
        )

    height, side = min(((h, side) for side in layouts for h in trial), key=cost)
    if np.count_nonzero(initial) - np.count_nonzero(conflicts(height, side)) >= 2:
        center = height
        base = side
    points = conflicts(center, base)
    result.update(
        height=center,
        align=base,
        measured=int(visible.any(axis=1).sum()),
        initial_hits=int(np.count_nonzero(initial)),
        selected_hits=int(points.sum()),
        review_seconds=body[points, 0].astype(float).round(3).tolist(),
    )
    return result
