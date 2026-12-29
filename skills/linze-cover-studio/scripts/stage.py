"""Preserve live geometry. Separate lighting controls for performer and venue."""

import numpy as np
import runtime as rt
from audio_chain import keys, scalar
from bundled import activate
from scipy.interpolate import PchipInterpolator
from studio import need, seconds


def settings(cfg, take):
    keys(cfg, "strength cues look caption_y fade_out detail caption_style")
    scalar(cfg.get("detail", 0), 0, 1)
    need(cfg.get("caption_style", "concert") in ("concert", "classic"), "未知字幕样式")
    base = scalar(cfg.get("strength", 0.72), 0, 1)
    style = cfg.get("look", "theatre")
    need(style in ("theatre", "daylight", "amber", "concert", "live"), "未知灯光风格")
    y = scalar(cfg.get("caption_y", 0.721), 0.22, 0.744)
    fade = scalar(cfg.get("fade_out", 0), 0, min(1.5, (take[1] - take[0]) * 0.3))
    cues = cfg.get("cues", [])
    env = None
    need(
        style != "live" or not cues,
        "整幅现场调色不使用分区灯光节点，请移除 cues 或明确指定分区风格",
    )
    if cues:
        t = [seconds(r[0]) for r in cues]
        vals = [scalar(r[1], 0, 1) for r in cues]
        need(
            take[0] <= t[0] and t[-1] <= take[1] and len(t) >= 2 and min(np.diff(t)) >= 0.55,
            "灯光节点请在选段内按原片时间递增，变化至少留 0.55 秒",
        )
        need(np.max(abs(np.diff(vals)) / np.diff(t)) <= 0.55, "灯光变化太快")
        env = PchipInterpolator(t, vals, extrapolate=False)
    return base, style, y, fade, env


class Performer:
    def __init__(self):
        import cv2

        self.net = cv2.dnn.readNetFromONNX(np.frombuffer(activate().read_bytes(), np.uint8))

    def mask(self, rgb):
        import cv2

        # Keep aspect ratio, including on narrow portraits, instead of stretching the head.
        h, w = rgb.shape[:2]
        ratio = 192 / max(w, h)
        sw, sh = max(1, round(w * ratio)), max(1, round(h * ratio))
        x, y = (192 - sw) // 2, (192 - sh) // 2
        square = np.full((192, 192, 3), 127, np.uint8)
        square[y : y + sh, x : x + sw] = cv2.resize(rgb, (sw, sh), interpolation=cv2.INTER_AREA)
        self.net.setInput(cv2.dnn.blobFromImage(square, 1 / 127.5, (192, 192), (127.5,) * 3))
        return self.net.forward()[0, 1, y : y + sh, x : x + sw]


def roll(values, shadow, mid, upper, peak):
    return np.clip(
        np.rint(PchipInterpolator([0, 58, 146, 210, 255], [shadow, mid, upper, peak, 248])(values)),
        0,
        255,
    )


def pose_for_frame(body, t, rect, dims, output=(1080, 1920)):
    if body is None or not len(body):
        return None
    j = int(np.searchsorted(body[:, 0], t))
    i = max(0, j - 1)
    j = min(len(body) - 1, j)
    interval = body[j, 0] - body[i, 0]
    if min(abs(t - body[j, 0]), abs(t - body[i, 0])) > 0.14 or interval > 0.25:
        return None
    mix = np.clip((t - body[i, 0]) / interval, 0, 1) if interval > 0 else 0
    pts = ((1 - mix) * body[i, 1:] + mix * body[j, 1:]).reshape(13, 3)
    pts[:, :2] = (pts[:, :2] * dims - rect[:2]) * np.asarray(output) / rect[2:]
    return pts


def hand_weight(pose, r, g, b, w, h):
    """Feathered wrist-to-index region, confirmed by actual warm pixels. Never paint skin."""
    import cv2

    strength = np.zeros_like(g)
    for wrist, finger in ((5, 7), (6, 8)):
        a = pose[wrist]
        z = pose[finger]
        score = float(np.clip((min(a[2], z[2]) - 0.21) / 0.35, 0, 1))
        if score <= 0.01 or not np.isfinite([a, z]).all():
            continue
        xy = a[:2] * [270 / w, 480 / h]
        tip = z[:2] * [270 / w, 480 / h]
        span = np.linalg.norm(tip - xy)
        if span > 64:
            continue
        area = np.zeros_like(g)
        radius = round(np.clip(1.32 * span + 6, 16, 41))
        begin = xy - 0.37 * (tip - xy)
        end = tip + 0.50 * (tip - xy)
        cv2.line(
            area,
            tuple(np.rint(begin).astype(int)),
            tuple(np.rint(end).astype(int)),
            score,
            radius * 2,
        )
        area = cv2.GaussianBlur(area, (0, 0), max(2, radius * 0.24))
        strength = cv2.max(strength, area)
    warm = (
        np.clip((r - g - 8) / 17, 0, 1)
        * np.clip((r - b - 10) / 20, 0, 1)
        * np.clip((g - b + 14) / 16, 0, 1)
        * np.clip((g - 26) / 36, 0, 1)
    )
    return cv2.GaussianBlur(warm * strength, (0, 0), 0.72)


class Stage:
    def __init__(self, config, take, performance=False):
        self.base, self.look, self.caption_y, self.fade, self.env = settings(config, take)
        self.detail = scalar(config.get("detail", 0.56 if self.look == "concert" else 0), 0, 1)
        self.cinematic = (
            config.get(
                "caption_style", "concert" if self.look in ("concert", "live") else "classic"
            )
            == "concert"
        )
        self.end = take[-1]
        self.full_frame = self.look == "live" or (performance and self.look == "concert")
        self.person = Performer() if self.base and not self.full_frame else None
        self.previous = None
        self.fallback = 0
        self.n = 0
        if self.full_frame:
            from live_tone import LiveTone

            self.live = LiveTone() if self.base else None
            return
        z = np.arange(256)
        self.skin_lut = np.column_stack(
            [
                roll(z, 5, 54, 153, 216),
                roll(z, 6, 55, 152, 215),
                roll(z, 9, 58, 153, 215),
            ]
        ).astype("uint8")[None, :, :]
        self.bg_lut = np.column_stack(
            [
                roll(z, 4, 27, 91, 131),
                roll(z, 8, 35, 99, 143),
                roll(z, 16, 48, 116, 154),
            ]
        ).astype("uint8")[None, :, :]
        if self.look == "concert":
            # Preserve black clothing, neutralise warm shirt highlights and protect the stage whites.
            def curve(samples):
                return np.rint(PchipInterpolator([0, 25, 58, 128, 180, 219, 242, 255], samples)(z))

            self.skin_lut = np.column_stack(
                [
                    curve([4, 21, 52, 133, 185, 221, 239, 249]),
                    curve([5, 23, 55, 134, 186, 224, 243, 251]),
                    curve([8, 26, 59, 137, 190, 229, 245, 252]),
                ]
            ).astype("uint8")[None, :, :]
            self.bg_lut = np.column_stack(
                [
                    curve([3, 12, 25, 65, 97, 127, 148, 168]),
                    curve([6, 16, 33, 76, 109, 139, 167, 186]),
                    curve([13, 27, 51, 102, 135, 164, 188, 200]),
                ]
            ).astype("uint8")[None, :, :]
        if self.look == "daylight":
            self.bg_lut = ((self.bg_lut.astype(float) + 1.6 * z[None, :, None]) / 2.6).astype(
                "uint8"
            )
        if self.look == "amber":
            self.bg_lut = np.ascontiguousarray(self.bg_lut[:, :, ::-1])
        y, x = np.mgrid[0:1:480j, 0:1:270j].astype(np.float32)
        self.x, self.y = x, y
        self.soft = np.exp(-2 * ((x - 0.48) ** 2 + (y - 0.38) ** 2))
        self.bottom = np.clip((y - 0.63) / 0.37, 0, 1) ** 1.4
        self.ceiling = np.clip((0.35 - y) / 0.35, 0, 1) ** 1.4

    def light(self, t):
        if self.env is None:
            return 0.55
        return float(self.env(np.clip(t, *self.env.x[[0, -1]])))

    def apply(self, rgb, t, cut=False, pose=None):
        import cv2

        h, w = rgb.shape[:2]
        if not self.base:
            return rgb
        self.n += 1
        if self.full_frame:
            return self.live.draw(rgb, self.base, self.detail)
        light = self.light(t)
        mask = self.person.mask(rgb)
        count = np.mean(mask > 0.52)
        guide = cv2.resize(mask, (270, 480))
        # A wide feather and conservative perimeter avoid a rim around hair or the mic.
        guide = cv2.GaussianBlur(guide, (0, 0), 1.6)
        # Use a second, local skin-color check near the mask, especially for fingers.
        small = cv2.resize(rgb, (270, 480)).astype(np.float32)
        r, g, b = cv2.split(small)
        warm = (
            np.clip((r - g - 5) / 25, 0, 1)
            * np.clip((g - b + 6) / 16, 0, 1)
            * np.clip((g - 78) / 32, 0, 1)
        )
        near = cv2.dilate(guide, np.ones((35, 61), np.uint8))
        guide = cv2.max(guide, warm * near)

        # Local guided filter, with a second chroma projection at bright shirt edges.
        # Blur only control weights. Never blur, reshape or replace the source.
        def refine(channel, weight, size):
            def box(z):
                return cv2.boxFilter(z, -1, (size, size))

            m, w = box(channel), box(weight)
            slope = (box(channel * weight) - m * w) / (box(channel * channel) - m * m + 95.0)
            return box(slope) * channel + box(w - slope * m)

        guide = refine((r + 2 * g + b) * 0.25, guide, 19)
        guide = refine(g - b, guide, 9)
        guide = np.clip((guide - 0.14) / 0.70, 0, 1)
        guide = cv2.GaussianBlur(guide, (0, 0), 1.25)
        if count < 0.012 or count > 0.89:
            self.fallback += 1
            guide = self.soft * 0.82
        if pose is not None and self.look == "concert":
            guide = cv2.max(guide, 0.985 * hand_weight(pose, r, g, b, w, h))
        if not cut and self.previous is not None:
            diff = np.abs(guide - self.previous)
            guide += (self.previous - guide) * (0.34 * np.clip(1 - diff * 3, 0, 1))
        self.previous = guide
        skin = cv2.LUT(rgb, self.skin_lut)
        bg = cv2.LUT(rgb, self.bg_lut)
        # Gently pull saturation out of signs and architecture. Do not blur the venue.
        tint = np.array(
            [[0.798, 0.17, 0.032], [0.065, 0.907, 0.028], [0.06, 0.172, 0.768]],
            np.float32,
        )
        bg = cv2.transform(bg, tint)
        spread = 0.75 + 0.23 * self.soft + 0.078 * light - 0.14 * self.bottom - 0.27 * self.ceiling
        # Broad soft light follows a phrase, not every beat. It only affects existing pixels.
        focus = np.exp(-3.7 * ((self.x - 0.20 - 0.45 * light) ** 2 + (self.y - 0.18) ** 2))
        spread += 0.145 * focus * light
        # Restrict the pool of light to the original stage and roll off the borders.
        if self.look == "daylight":
            spread = 0.58 + 0.42 * spread
        if self.look == "concert":
            # A fixed falloff grounds the venue. A slow highlight follows the phrase,
            # confined to light already present behind the performer.
            side = (self.x - 0.48) * 2
            rim = np.exp(
                -(((self.x - 0.25 - 0.30 * light) / 0.38) ** 2) - ((self.y - 0.22) / 0.44) ** 2
            )
            spread = (
                0.87
                - 0.17 * side**2
                - 0.43 * self.ceiling
                - 0.21 * self.bottom
                + 0.11 * rim
                + 0.13 * light * rim
            )
            # Keep lettering out of the same luminance range as the vocalist.
            spread *= 1 - 0.11 * np.clip((g - 125) / 90, 0, 1) * (1 - guide)
            tint2 = np.float32([[0.865, 0.108, 0.027], [0.048, 0.92, 0.032], [0.036, 0.088, 0.876]])
            bg = cv2.transform(bg, tint2)
        if self.detail:
            # Very mild, bounded luminance contrast. Do not invent texture on an enlarged face.
            luma = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
            blur = cv2.GaussianBlur(luma, (0, 0), 1.85)
            high = cv2.subtract(luma, blur, dtype=cv2.CV_16S)
            high = np.clip(np.rint(high * (0.61 * self.detail)), -6, 6).astype(np.int16)
            skin = cv2.add(skin, cv2.merge([high] * 3), dtype=cv2.CV_8U)
        wa = cv2.resize(guide, (w, h))
        wb = cv2.resize((1 - guide) * spread, (w, h))
        shaded = cv2.add(
            cv2.multiply(skin, cv2.merge([wa] * 3), dtype=cv2.CV_8U),
            cv2.multiply(bg, cv2.merge([wb] * 3), dtype=cv2.CV_8U),
        )
        return cv2.addWeighted(rgb, 1 - self.base, shaded, self.base, 0)

    def finish(self, rgb, t):
        if self.fade and self.end - t < self.fade:
            import cv2

            f = np.clip((self.end - t) / self.fade, 0, 1)
            return cv2.convertScaleAbs(rgb, alpha=float(f * f * (3 - 2 * f)))
        return rgb


def words(text, concert=False, opener=""):
    """One stable, weighted caption. Soft local exposure ramp for white clothing."""
    from PIL import Image, ImageDraw, ImageFont

    lines = text.splitlines()
    need(1 <= len(lines) <= 2 and all(s.strip() for s in lines), "字幕需要一到两行")
    featured = bool(
        concert
        and opener
        and 2 <= len(opener) <= 5
        and len(lines) == 1
        and lines[0].endswith(opener)
        and 1 <= len(lines[0]) - len(opener) <= 6
        and all("\u3400" <= c <= "\u9fff" for c in lines[0])
    )
    if featured:
        lines = [lines[0][: -len(opener)], opener]
    short = concert and len(lines) == 1 and len(lines[0]) <= 3
    tracking = 10 if short else 4 if concert else 3
    for size in range(70 if short else 62 if concert else 54, 39, -1):
        font = ImageFont.truetype(str(rt.asset(rt.FONT)), size)
        font.set_variation_by_axes([675 if concert else 575])
        if max(font.getlength(s) + tracking * (len(s) - 1) for s in lines) <= 780:
            break
    else:
        raise ValueError("字幕太长，请按唱句拆行")
    bitmap = Image.new("L", (920, 260))
    pen = ImageDraw.Draw(bitmap)
    for i, line in enumerate(lines):
        y = 127 + (i - (len(lines) - 1) / 2) * (size + 17)
        if featured:
            size, tracking, weight, y = (45, 13, 535, 60) if i == 0 else (101, 7, 765, 153)
            font = ImageFont.truetype(str(rt.asset(rt.FONT)), size)
            font.set_variation_by_axes([weight])
        if all(ord(c) > 0x2E80 for c in line):
            step = size + tracking
            for j, c in enumerate(line):
                pen.text(
                    (460 + (j - (len(line) - 1) / 2) * step, y),
                    c,
                    fill=255,
                    font=font,
                    anchor="mm",
                )
        else:
            pen.text((460, y), line, fill=255, font=font, anchor="mm")
    import cv2

    letters = np.array(bitmap, dtype=np.float32) / 255
    y, x = np.mgrid[-130:130, -460:460].astype(np.float32)
    blur = cv2.GaussianBlur(cv2.dilate(letters, np.ones((5, 5), np.uint8)), (0, 0), 4)
    edge = cv2.GaussianBlur(cv2.dilate(letters, np.ones((3, 3), np.uint8)), (0, 0), 1.1)
    envelope = np.exp(-((y / (53 + 23 * (len(lines) - 1))) ** 2)) * np.maximum(
        1 - (x / 460) ** 8, 0
    )
    if concert:
        # Keep contrast local to each word, particularly over a white shirt.
        shade = cv2.GaussianBlur(cv2.dilate(letters, np.ones((13, 13), np.uint8)), (0, 0), 11)
        ink = (
            np.float32([255, 249, 231])
            if not featured
            else np.where(
                (y < -25)[:, :, None],
                np.float32([255, 248, 234]),
                np.float32([255, 229, 175]),
            )
        )
        return (
            letters[:, :, None],
            np.minimum(0.95, 0.47 * edge + 0.34 * blur + 0.36 * shade + 0.085 * envelope)[
                :, :, None
            ],
            ink,
        )
    return letters[:, :, None], np.minimum(0.94, 0.41 * blur + 0.48 * edge + 0.26 * envelope)[
        :, :, None
    ]


def write_line(rgb, glyph, y, alpha):
    ink, shade = glyph[:2]
    paper = glyph[2] if len(glyph) > 2 else np.float32([255, 250, 235])
    target = rgb[y - 130 : y + 130, 48:968]
    target[:] = target * (1 - alpha * shade) * (1 - alpha * ink) + alpha * ink * paper
