"""Art direct 3:4 and 9:16 covers from one frame of the performance."""

from pathlib import Path

import numpy as np
import runtime as rt
from audio_chain import keys, scalar
from camera import apply_grade, palette
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from stage import Stage
from studio import need, seconds


def font(size, weight, serif=False):
    song = Path("/System/Library/Fonts/Supplemental/Songti.ttc")
    if serif and song.is_file():
        return ImageFont.truetype(str(song), size, index=0)
    f = ImageFont.truetype(str(rt.asset(rt.FONT)), size)
    f.set_variation_by_axes([weight])
    return f


def letter(picture, song, line, protect_contrast=False):
    _width, height = picture.size
    paper = (255, 248, 227, 255)
    words = Image.new("RGBA", picture.size)
    ink = ImageDraw.Draw(words)
    base = height // 2 + 240
    if len(song) <= 4 and all("\u3400" <= z <= "\u9fff" for z in song):
        size = min(236, int(550 / len(song)))
        face = font(size, 715, True)
        for j, character in enumerate(song):
            ink.text(
                (
                    86 + int(size * 0.21 * j),
                    base + (j + 1 - len(song)) * int(0.98 * size),
                ),
                character,
                font=face,
                fill=paper,
                anchor="ls",
            )
    else:
        for s in range(129, 37, -3):
            face = font(s, 680)
            if face.getlength(song) <= 856:
                break
        need(face.getlength(song) <= 856, "歌名请另排，不要挤在同一行")
        ink.text((78, base + 66), song, font=face, anchor="ls", fill=paper)
    if line:
        if len(song) > 4 or not all("\u3400" <= z <= "\u9fff" for z in song):
            base += 55
        label = "  ".join(line) if len(line) < 7 else line
        ink.text((98, base + 106), label, font=font(38, 555), anchor="ls", fill=paper)
    if protect_contrast:
        # Letter shadows, not a subject-shaped exposure mask. Keep type legible over a white sleeve.
        from performance_type import Ink

        matte = words.getchannel("A")
        bounds = matte.getbbox()
        need(bounds is not None, "无法绘制封面文字，请核实歌名")
        left, top, right, bottom = bounds
        result = np.array(picture)
        Ink(matte.crop((left, top, right, bottom)), paper[:3], lyric=True).show(
            result, (left + right) / 2, (top + bottom) / 2, 1.0
        )
        return Image.fromarray(result)
    shade = Image.new("RGBA", picture.size, (0, 0, 0, 0))
    shade.putalpha(
        words.getchannel("A").filter(ImageFilter.GaussianBlur(11)).point(lambda x: int(x * 0.50))
    )
    both = Image.alpha_composite(picture.convert("RGBA"), shade)
    return Image.alpha_composite(both, words).convert("RGB")


def capture_in_take(cfg, recipe, fps):
    """Reserve a single original frame when the manual pick shares the film's decoder."""
    if "at" not in cfg:
        return None
    keys(cfg, "at x y height label")
    if recipe["stage"]["look"] != "live" and recipe["visual"] != "performance":
        return None
    start, end = (round(t * fps) for t in recipe["take"])
    index = round(seconds(cfg["at"]) * fps)
    return {index - start: None} if start <= index < end else None


def covers(src, info, track, recipe, cfg, song, dest, stills=None):
    import cv2

    keys(cfg, "at x y height label")
    need(not song or (song.strip() and song.isprintable()), "请提供单行歌名")
    label = cfg.get("label", "翻唱")
    need(
        isinstance(label, str) and len(label) <= 12 and "\n" not in label,
        "封面附注过长",
    )
    fps = float(recipe["fps"])
    automatic = "at" not in cfg
    w, h = info["upright"]
    visible = track[np.isfinite(track[:, 3])]
    need(len(visible), "无有效人物候选")
    if automatic:
        # Ranking is for review. A single clear frame cannot establish a good expression.
        penalty = np.abs(visible[:, 4] - np.median(visible[:, 4])) + 0.035 * visible[:, 2]
        penalty += 0.65 * (visible[:, 8] > 1)
        penalty += 0.12 * (visible[:, 0] < recipe["take"][0] + 0.35)
        choice = visible[np.argmin(penalty)]
        t = float(choice[0])
        cx = float(choice[3])
        y = float(choice[4])
        extent = float(choice[7] - y)
        hh = max(0.48, min(1.0, extent * 1.03))
        left_space = min(cx, 1 - cx) > 0.15 and bool(song)
        x = cx - (0.119 if left_space else 0) * hh * h * 0.75 / w
        cy = y + hh * 0.27
    else:
        t = seconds(cfg["at"])
        need(recipe["song"][0] <= t < recipe["song"][1], "封面须在本曲原片内")
        x = scalar(cfg["x"], 0, 1)
        cy = scalar(cfg["y"], 0, 1)
        hh = scalar(cfg["height"], 0.24, 1)
    index = round(t * fps)
    need(
        recipe["song"][0] - 1e-6 <= index / fps < recipe["song"][1],
        "封面帧超出本首范围",
    )
    from studio import call, exe

    # Exact frame, normalized orientation, same original time base as the film.
    light = Stage(
        recipe["stage"], recipe["take"], performance=recipe.get("visual") == "performance"
    )
    if stills is not None:
        # Pick the original, before grading, face work or typography. No mask is needed.
        captured = stills.get(index - round(recipe["take"][0] * fps))
        need(captured is not None, "未捕获指定的手动封面原帧")
        frame = captured[0]
        need(frame.shape == (h, w, 3) and frame.dtype == np.uint8, "手动封面原帧尺寸或格式异常")
    else:
        # For another moment of the same song, match the full-frame colour matrix.
        convert = (
            "scale=in_color_matrix=bt709:out_range=full,"
            if light.full_frame and info["video"].get("color_space") == "bt709"
            else ""
        )
        binary = call(
            [
                exe("ffmpeg"),
                "-v",
                "error",
                "-nostdin",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                src,
                "-map",
                f"0:{info['video']['index']}",
                "-vf",
                f"select='eq(n,{index})',{convert}format=rgb24",
                "-frames:v",
                1,
                "-f",
                "rawvideo",
                "pipe:1",
            ]
        )
        need(len(binary) == h * w * 3, "无法读取本曲封面帧")
        frame = np.frombuffer(binary, np.uint8).reshape(h, w, 3)
    for name, height in (("xhs", 1440), ("douyin", 1920)):
        ch = min(h, h * hh * height / 1440, w * height / 1080)
        cw = ch * 1080 / height
        sx = np.clip(x * w - cw / 2, 0, w - cw)
        sy = np.clip(cy * h - ch / 2, 0, h - ch)
        m = np.float32([[cw / 1080, 0, sx], [0, ch / height, sy]])
        photo = cv2.warpAffine(
            frame,
            m,
            (1080, height),
            flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
            borderMode=cv2.BORDER_REPLICATE,
        )
        rgb = light.apply(apply_grade(photo, palette(recipe["grade"])), t, True)
        photo = Image.fromarray(rgb)
        photo.save(dest / (name + "-clean.jpg"), quality=96, subsampling=0)
        if song:
            photo = letter(photo, song, label, protect_contrast=light.full_frame)
        photo.save(dest / (name + ".jpg"), quality=96, subsampling=0)
        photo.resize((180, height // 6), Image.Resampling.LANCZOS).save(
            dest / (name + "-small.png")
        )
    return {
        "frame": index,
        "source_s": index / fps,
        "auto": automatic,
        "from_render": stills is not None,
        "lighting": {"look": light.look, "segmented": light.person is not None},
        "note": "需复核人物、表情、字与手机缩略图。未对素材做人像重建。",
    }


def nominate(src, info, song, take, track, dest):
    """Search pauses as well as the clip. Only a ranked suggestion, never identity proof."""
    from camera import shortlist
    from frame_scan import locate
    from studio import dump, extra

    valid = track[np.isfinite(track[:, 3])]
    middle = float(np.median(valid[:, 3]))
    w, h = info["upright"]
    extent = min(0.5, 0.43 * h / w)
    low = max(song[0], take[0] - 22.0)
    high = min(song[1], take[1] + 7.0)
    top = float(np.median(valid[:, 4]))
    roi = (
        max(0.0, middle - extent),
        max(0.0, top - 0.19),
        min(1.0, middle + extent),
        min(1.0, top + 0.35),
    )
    step = max(0.18, (high - low) / 340)
    observations = locate(src, info, low, high, step, roi)
    picks = shortlist(observations, low, high, step, 12, info["upright"])
    if not picks:
        return {}
    try:
        need(rt.verified(rt.FACE_TASK, rt.LANDMARKER), "复核模型不可用")
        details = extra(
            {
                "mode": "details",
                "model": str(rt.FACE_TASK),
                "source": str(src),
                "rows": picks,
            }
        )
        for candidate, detail in zip(picks, details, strict=True):
            candidate["detail"] = detail
    except (OSError, ValueError, ImportError) as exc:
        for candidate in picks:
            candidate["review"] = str(exc)[:140]

    # A peak detector often ranks bent-over high notes first. Compare head position
    # with this take's normal standing height. Do not assume any individual's proportions.
    centers = np.asarray([(p["rect"][1] + p["rect"][3]) * 0.5 for p in picks])
    upright = float(np.median(centers))

    def score(v):
        metrics = v.get("detail", {})
        x, top, r, bottom = v["rect"]
        lean = abs((top + bottom) * 0.5 - upright) / max(0.025, bottom - top)
        return (
            v["detection_confidence"]
            - 0.24 * metrics.get("blink_proxy", 0.55)
            - 0.2 * metrics.get("jaw_open_proxy", 0.35)
            - abs((x + r) / 2 - middle) * 0.2
            - 0.185 * min(1.0, max(0, lean - 0.13))
        )

    picks.sort(key=score, reverse=True)
    (dest / "cover-choices.json").write_text(dump(picks), encoding="utf-8")
    item = picks[0]
    l, top, r, bottom = item["rect"]
    cx, cy = (l + r) / 2, (top + bottom) / 2
    height = max(0.405, min(0.94, (bottom - top) * 8.48))
    return {
        "at": item["time"],
        "height": height,
        "x": max(0.0, cx - 0.13 * height * 0.75 * h / w),
        "y": max(0.05, min(0.96, cy + 0.12 * height)),
    }
