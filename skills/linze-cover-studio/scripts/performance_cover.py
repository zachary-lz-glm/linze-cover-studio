"""Two real moments from the selected take, with separate phone-size compositions."""

import cv2
import numpy as np
from audio_chain import keys
from beauty import Portrait, portrait_settings
from camera import apply_grade, palette
from performance_type import Ink, cjk, letters
from PIL import Image
from scipy.ndimage import gaussian_filter1d
from session_light import Session, project, smooth
from stage import Stage
from studio import dump, need, seconds

PLATFORMS = (("xhs", 1440), ("douyin", 1920))


def rank(faces, fps):
    """Shortlist expressions, not identities. Prefer clear eye lines at two different angles."""
    valid = np.isfinite(faces[:, :15]).all(1) & (faces[:, 14] > 0.66) & (faces[:, 2] > 12)
    need(valid.sum() >= 2, "没有可靠的封面帧，请人工指定")
    idx = np.arange(len(valid))

    def series(i):
        return np.interp(idx, idx[valid], faces[valid, i])

    width = series(2)
    eye = (series(5) + series(7)) * 0.5
    center = series(0) + width * 0.5
    ratio = np.clip(np.abs((series(8) - (series(4) + series(6)) * 0.5) / width), 0, 1)
    tilt = np.abs(series(7) - series(5)) / width
    delta = max(1, fps * 0.047)
    speed = (
        np.hypot(
            np.gradient(gaussian_filter1d(center, delta)),
            np.gradient(gaussian_filter1d(eye, delta)),
        )
        * fps
        / width
    )
    confidence = np.clip((series(14) - 0.68) / 0.27, 0.0, 1.0)
    gaze = np.full(len(valid), 0.36)
    if faces.shape[1] >= 175:
        mesh = faces[:, 15:175].reshape(-1, 80, 2)

        def distance(a, b):
            return np.linalg.norm(mesh[:, a] - mesh[:, b], axis=1)

        eyes = np.mean(
            [distance(k + 2, k + 6) / np.maximum(0.001, distance(k, k + 4)) for k in (36, 49)],
            axis=0,
        )
        found = np.isfinite(eyes)
        gaze[found] = np.clip((eyes[found] - 0.1) / 0.18, 0, 1)
    safe = gaussian_filter1d(valid.astype(float), max(1, fps * 0.13))
    energy = (
        0.58 * confidence
        + 0.40 * gaze
        + 0.38 * safe
        - 0.38 * np.clip(speed / 2, 0, 1)
        - 0.17 * np.clip(tilt / 0.17, 0, 1)
    )
    # A sharp frame at the bottom of a bow is often an unhelpful portrait.
    # Judge this against the same singer's usual eye line, never a fixed screen height.
    drop = (eye - np.median(eye[valid])) / np.median(width[valid])
    energy -= 0.63 * np.clip((drop - 0.45) / 0.95, 0.0, 1.0)
    energy -= np.where((idx <= 0.42 * fps) | (idx >= len(idx) - 0.72 * fps), 0.41, 0.0)
    picks = []
    for number, angle in enumerate((0.0, 0.117)):
        score = energy - (0.39 if not number else 0.52) * np.clip(abs(ratio - angle) / 0.135, 0, 1)
        if picks:
            # Do not pick two adjacent frames unless the take offers no other reliable choice.
            score -= np.where(abs(idx - picks[0][0]) < min(2.5 * fps, len(idx) * 0.26), 2.0, 0.0)
        score[~valid] = -np.inf
        chosen = []
        for i in np.argsort(-score):
            if not valid[i]:
                break
            if not any(abs(i - z) < 0.76 * fps for z in chosen):
                chosen.append(int(i))
            if len(chosen) == 5:
                break
        picks.append(chosen)
    return picks


def moments(cfg, faces, take, fps):
    keys(cfg, "moments label")
    label = cfg.get("label", "现场翻唱")
    need(
        isinstance(label, str)
        and len(label) <= 12
        and (not label or label.strip() and label.isprintable()),
        "请核实封面附注",
    )
    start = round(take[0] * fps)
    choices = rank(faces, fps)
    auto = "moments" not in cfg
    if auto:
        sel = [c[0] for c in choices]
    else:
        stamps = cfg["moments"]
        need(
            isinstance(stamps, list) and len(stamps) == 2,
            "请按小红书、抖音顺序各填一个本段原片时码",
        )
        sel = []
        for point in stamps:
            t = seconds(point)
            i = round(t * fps) - start
            need(take[0] - 1e-6 <= t < take[1] and 0 <= i < len(faces), "封面超出选段")
            need(
                np.isfinite(faces[i, :15]).all() and faces[i, 14] > 0.55,
                "封面帧主体定位不清，请另选或用单帧手动构图",
            )
            sel.append(i)
    return label, auto, sel, choices


def view(face, name, dims, split):
    w, h = dims
    height = dict(PLATFORMS)[name]
    cx = face[0] + face[2] * 0.5
    eyes = (face[5] + face[7]) * 0.5
    split = name == "douyin" and split
    size = min(w, h * 1080 / height, max(1080 / 4.65, face[2] * (5.45 if split else 5.06)))
    high = size * height / 1080
    x = np.clip(cx - size * (0.697 if split else 0.51), 0, w - size)
    y = np.clip(eyes - high * (0.391 if split else 0.466), 0, h - high)
    return np.array([x, y, size, high], float)


def room_for_block(foreground):
    """The bottom line and credit must not disappear into a shoulder."""
    if foreground is None:
        return True
    h, w = foreground.shape
    area = foreground[round(0.225 * h) : round(0.502 * h), round(0.04 * w) : round(0.485 * w)]
    return bool(area.size and np.mean(area > 70) < 0.018)


def compose(rgb, foreground, name, song, label, split, live=False):
    """Protect the face and the grip. Keep both layouts inside a central 3:4 crop."""
    h, w = rgb.shape[:2]
    yy = np.linspace(0, 1, h, dtype="float32")[:, None]
    xx = np.linspace(0, 1, w, dtype="float32")[None, :]
    slope = (
        0.92
        - 0.1 * (xx - 0.45) ** 2
        - 0.37 * (1 - np.clip(yy / 0.41, 0, 1)) ** 2
        - 0.24 * smooth(yy, 0.6, 0.99)
    )
    base = rgb.copy()
    if not song:
        return base
    if live:
        # A fixed gradient under the type. It never follows a shoulder or a face.
        block = name == "douyin" and split
        wash = (
            (1.0 - smooth(xx, 0.19, 0.63)) * (1.0 - smooth(yy, 0.41, 0.655))
            if block
            else 1.0 - smooth(yy, 0.164, 0.488)
        )
        base = np.uint8(np.clip(rgb * (1.0 - wash[..., None] * 0.305) + 0.5, 0, 255))
    elif foreground is not None:
        # A soft page margin, independent of the foreground geometry.
        base[:] = np.uint8(rgb * (0.8 + 0.2 * slope[:, :, None]))
    paper = (255, 247, 226)
    if name == "douyin" and split:
        for phrase, x, dy, size, gap, angle in (
            (song[:2], 259, 0, 203, -20, 8),
            (song[2:], 282, 181, 215, -24, 5),
        ):
            mark = letters(phrase, "brush", size, gap, 680, 475).rotate(
                angle, Image.Resampling.BICUBIC, expand=True
            )
            Ink(mark, paper, 0.94 if live else 0.69).show(base, x, h * 0.30 + dy, 1.0)
        if label:
            Ink(
                letters(label, "sans", 44, 5, 672, 458), paper if live else (248, 198, 141), 1.0
            ).show(base, 261, h * 0.30 + 362, 1.0)
    else:
        banner = letters(
            song, "serif" if name == "xhs" else "brush", 201, 11 if name == "xhs" else 0, 720, 882
        )
        y = h * ((0.222 if live else 0.247) if name == "xhs" else 0.284)
        if foreground is not None:
            # Protect a complete title. Move it up instead of erasing strokes.
            patch = foreground[
                max(0, round(y - banner.height / 2)) : round(y + banner.height / 2), 85:980
            ]
            if patch.size and np.mean(patch > 70) > 0.012:
                y -= min(0.033 * h, 54)
        Ink(banner, paper, 0.84 if live else 0.60).show(base, 531, y, 1.0)
        if label:
            credit_y = max(0.148 * h if name == "douyin" else 0.085 * h, y - 194)
            Ink(letters(label, "sans", 43, 6, 525, 690), paper, 0.79).show(base, 524, credit_y, 1.0)
    return base


def covers(info, recipe, planned, song, dest, observations, stills):
    faces, body, _ = observations
    fps = float(recipe["fps"])
    take = recipe["take"]
    label, auto, sel, choices = planned
    start = round(take[0] * fps)
    indices = [start + i for i in sel]
    dims = info["upright"]
    stage = Stage(recipe["stage"], take, performance=True)
    portraits = recipe.get("portrait", {})
    grade = palette(recipe["grade"]) if recipe.get("grade") else None
    split = len(song) == 4 and cjk(song)
    proof = {}
    for (name, height), i, index, picks in zip(PLATFORMS, sel, indices, choices, strict=True):
        pos = view(faces[i], name, dims, split)
        need(i in stills and stills[i] is not None, "未捕获指定封面原帧")
        frame, mask, window = stills[i]
        if name == "douyin" and split:
            preview = project(mask, window, pos, (270, 480)) if mask is not None else None
            eye_line = np.nanmedian((faces[:, 5] + faces[:, 7]) * 0.5)
            low_pose = (faces[i, 5] + faces[i, 7]) * 0.5 - eye_line > faces[i, 2] * 0.88
            if (faces[i, 0] - pos[0]) / pos[2] < 0.456 or low_pose or not room_for_block(preview):
                split = False
                pos = view(faces[i], name, dims, False)
        x, y, w, h = pos
        timestamp = index / fps
        grid = np.float32([[w / 1080, 0, x], [0, h / height, y]])
        rgb = cv2.warpAffine(
            frame,
            grid,
            (1080, height),
            flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
            borderMode=cv2.BORDER_REPLICATE,
        )
        if grade is not None:
            rgb = apply_grade(rgb, grade)
        fg = None
        if mask is not None and stage.base:
            fg = project(mask, window, pos, (1080, height))
            temporal = Session(window, None, faces, body, dims, None)
            rgb = temporal.shade(rgb, fg, 0.81, stage.base, stage.detail)
        if fg is None:
            rgb = stage.apply(rgb, timestamp, True)
        if portrait_settings(portraits)[0]:
            touch = Portrait(faces, fps, portraits)
            try:
                rgb = touch.apply(rgb, i, pos, True)
            finally:
                touch.close()
        Image.fromarray(rgb).save(dest / (name + "-clean.jpg"), quality=96, subsampling=0)
        art = Image.fromarray(
            compose(rgb, fg, name, song, label, split, live=stage.look in ("live", "concert"))
        )
        art.save(dest / (name + ".jpg"), quality=96, subsampling=0)
        art.resize((180, height // 6), Image.Resampling.LANCZOS).save(dest / (name + "-small.png"))
        proof[name] = {
            "frame": index,
            "source_s": timestamp,
            "candidates": [(start + k) / fps for k in picks],
            "foreground": fg is not None,
            "layout": "split" if name == "douyin" and split else "top",
        }
    (dest / "cover-choices.json").write_text(dump(proof) + "\n", encoding="utf-8")
    return {
        "frame": indices[0],
        "source_s": indices[0] / fps,
        "auto": auto,
        "platforms": proof,
        "note": "从本段提取。请复核神情、话筒、标题遮挡及两种手机小图。",
    }
