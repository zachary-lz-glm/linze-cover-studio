"""Single-clock shot planner. All times use the source clock, not caption time."""

import math
import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np
import runtime as rt
import soundfile as sf
from audio_chain import keys, scalar
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.interpolate import PchipInterpolator
from studio import (
    RATE,
    call,
    dump,
    exe,
    load,
    local,
    need,
    newdir,
    probe,
    seconds,
    window,
)

W, H = 1080, 1920


def box(vals):
    x, y, u, v = map(float, vals)
    need(
        0 <= x < u <= 1 and 0 <= y < v <= 1,
        "矩形按已转正画面的左、上、右、下填写 0 至 1",
    )
    return x, y, u, v


def sheets(a):
    info = probe(a.source)
    need("video" in info, "没有真实画面")
    from frame_scan import sheet_pages

    start, stop = window(a.span, info["duration"])
    rect = box(a.box or [0, 0, 1, 1])
    step = scalar(a.step, 0.04, 3600)
    need((stop - start) / step <= 1500, "请按歌曲或动作区间分批取样")
    return sheet_pages(a.source, info, start, stop, step, rect, newdir(a.out))


def geometry(c, info):
    need("video" in info, "输入必须包含画面")
    video = info["video"]
    w, h = info["upright"]
    fps = Fraction(video["avg_frame_rate"])
    need(1 <= fps <= 240, "帧率异常")
    lo, hi = window(c["song"], info["duration"])
    start, end = window(c["take"], info["duration"])
    need(lo <= start < end <= hi, "选段越过指定歌曲边界")
    first = math.ceil(start * fps - 1e-6)
    stop = math.floor(end * fps + 1e-6)
    need(stop > first, "选段不足一帧")
    pts = np.arange(first, stop) / float(fps)
    xy = np.zeros((len(pts), 3))
    need(c["shots"], "需要给出取景控制点")
    last = start
    warnings = []
    cuts = []
    for shot in c["shots"]:
        need(len(shot) >= 2, "每个镜头至少有起点和终点")
        t = np.array([seconds(p[0]) for p in shot])
        v = np.array([p[1:] for p in shot], float)
        need(
            v.shape == (len(t), 3)
            and np.isfinite(v).all()
            and np.all((0 <= v) & (v <= 1))
            and np.all(v[:, 2] > 0),
            "中心和高度采用转正后归一化坐标",
        )
        need(
            abs(t[0] - last) < 1e-6 and np.all(np.diff(t) > 0) and t[-1] <= end + 1e-6,
            "镜头需首尾相接、严格递增，不能跳段或重复",
        )
        hit = (pts >= t[0] - 1e-7) & (pts < t[-1] - 1e-7)
        need(hit.any(), "存在无画面的镜头")
        xy[hit] = PchipInterpolator(t, v)(pts[hit].clip(t[0], t[-1]))
        last = t[-1]
        cuts.append(float(last))
    need(abs(last - end) < 1e-6, "镜头必须覆盖选段末尾")
    hh = xy[:, 2] * h
    ww = hh * 9 / 16
    need(min(hh) >= 12 and max(ww) <= w + 1e-4, "裁框超出素材，换构图，禁止拉伸")
    xx = xy[:, 0] * w - ww / 2
    yy = xy[:, 1] * h - hh / 2
    x = xx.clip(0, np.maximum(w - ww, 0))
    y = yy.clip(0, np.maximum(h - hh, 0))
    edge = (abs(x - xx) > 1) | (abs(y - yy) > 1)
    if edge.any():
        warnings.append("取景中心遇原片边缘，检查平移停顿和手脚是否被卡掉")
    if min(ww) < W / 2.5:
        warnings.append("部分画面放大超过 2.5 倍，回看眼睛、发丝和麦克风网格")
    cuts_idx = [int(np.searchsorted(pts, t - 1e-7)) for t in cuts[:-1]]
    speed = np.hypot(np.diff(x + ww / 2), np.diff(y + hh / 2)) / ww[1:] * float(fps)
    for i in cuts_idx:
        if 0 < i < len(pts):
            speed[i - 1] = 0
    if len(speed) and speed.max() > 0.75:
        warnings.append("有较快平移，回看是否追着摆头晃")
    for entry in c.get("protect", []):
        t, role, rect = entry
        t = seconds(t)
        need(start <= t < end, "保护框不在选段内")
        j = int(np.clip(round(t * float(fps)) - first, 0, len(pts) - 1))
        l, u, r, b = box(rect)
        fx = (l * w - x[j]) / ww[j]
        fy = (u * h - y[j]) / hh[j]
        tx = (r * w - x[j]) / ww[j]
        ty = (b * h - y[j]) / hh[j]
        need(min(fx, fy) >= -0.001 and max(tx, ty) <= 1.001, f"{t:.3f} 秒 {role} 被裁切")
        if min(fx, fy, 1 - tx, 1 - ty) < 0.04:
            warnings.append(f"{t:.3f} 秒 {role} 距画边不足 4%，连查手势前后帧")
        if tx > 0.86 or ty > 0.79 or fy < 0.09:
            warnings.append(f"{t:.3f} 秒 {role} 可能与平台控件相碰，复看")
    if not c.get("protect"):
        warnings.append("没有标注脸、手或麦克风保护点，未检查遮挡")
    caps = []
    prev = start
    for t1, t2, line in c.get("captions", []):
        l, r = seconds(t1), seconds(t2)
        need(
            prev <= l < r <= end
            and isinstance(line, str)
            and line.strip()
            and len(line.splitlines()) <= 2,
            "字幕越界、重叠、空白或超过两行。叠唱用同一条双行",
        )
        prev = r
        caps.append((l, r, line))
        if r - l < 0.32:
            warnings.append(f"{l:g} 秒字幕可能过短")
    if not caps:
        warnings.append("当前没有字幕")
    report = {
        "source_seconds": [first / float(fps), stop / float(fps)],
        "frame_range": [first, stop],
        "frames": len(pts),
        "fps": str(fps),
        "seconds": len(pts) / float(fps),
        "samples": round(len(pts) * RATE / fps),
        "cuts": cuts[:-1],
        "max_zoom": round(float(W / min(ww)), 2),
        "edge_frames": int(edge.sum()),
        "alerts": info.get("flags", []) + warnings,
        "note": "帧范围左闭右开。用 samples 准备同区间音轨。保护区只验证所标时刻。",
    }
    return report, pts, np.column_stack((x, y, ww, hh)), caps


def typeface(font, size):
    if not font and not rt.OWNER and rt.asset(rt.FONT).is_file():
        face = ImageFont.truetype(str(rt.asset(rt.FONT)), size)
        face.set_variation_by_axes([520])
        return face
    path = font or next(
        (
            str(p)
            for p in sorted(
                Path("/System/Library/AssetsV2").glob(
                    "com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc"
                )
            )
        ),
        None,
    )
    if not path and rt.asset(rt.FONT).is_file():
        return ImageFont.truetype(str(rt.asset(rt.FONT)), size)
    need(path, "请给出有中文字形的 font 路径")
    return ImageFont.truetype(str(local(path)), size, index=7 if not font else 0)


def title(text, font, headline=False):
    fs = 76 if headline else 56
    lines = text.splitlines()
    need(len(lines) <= 2 and all(s.strip() for s in lines), "标题或字幕行无效")
    while fs >= 40:
        f = typeface(font, fs)
        if max(f.getlength(s) for s in lines) < 800:
            break
        fs -= 2
    need(fs >= 40, "文字太长，按唱句拆分后再导出")
    im = Image.new("L", (896, 240))
    d = ImageDraw.Draw(im)
    for i, s in enumerate(lines):
        d.text(
            (448, 120 + (i - (len(lines) - 1) / 2) * (fs + 14)),
            s,
            fill=255,
            font=f,
            anchor="mm",
        )
    z = np.asarray(im).astype("float32") / 255.0
    shadow = (
        np.asarray(im.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(5))).astype(
            "float32"
        )
        / 255.0
    )
    return z[:, :, None], shadow[:, :, None]


def draw(rgb, mark, y, a):
    glyph, shade = mark
    crop = rgb[y - 120 : y + 120, 62:958]
    crop[:] = crop * (1 - 0.85 * a * shade) * (1 - a * glyph) + a * glyph * np.float32(
        [252, 249, 240]
    )


def reframe(src, rect):
    import cv2

    x, y, w, h = rect
    m = np.float32([[w / W, 0, x], [0, h / H, y]])
    return cv2.warpAffine(
        src,
        m,
        (W, H),
        flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_REPLICATE,
    )


def palette(cfg):
    keys(cfg, "exposure_ev contrast saturation highlight_rolloff")
    ev = scalar(cfg.get("exposure_ev", 0), -1, 1)
    contrast = scalar(cfg.get("contrast", 1), 0.7, 1.3)
    sat = scalar(cfg.get("saturation", 1), 0.5, 1.25)
    roll = scalar(cfg.get("highlight_rolloff", 0), 0, 1)
    lum = np.float32([0.2126, 0.7152, 0.0722])
    matrix = np.eye(3, dtype=np.float32) * sat + (1 - sat) * lum[None, :]
    values = (np.arange(256, dtype=float) / 255 * 2 ** (ev / 2.2) - 0.46) * contrast + 0.46
    values -= roll * (np.maximum(values - 0.67, 0.0) ** 2) * 0.86
    lut = np.clip(np.rint(values * 255), 0, 255).astype("uint8")
    return matrix, lut


def apply_grade(rgb, grade):
    import cv2

    matrix, lut = grade
    return cv2.LUT(cv2.transform(rgb, matrix), lut)


def complexion_track(cfg, ts):
    """Require an explicitly reviewed face trajectory. Never link different people."""
    from scipy.ndimage import gaussian_filter1d

    keys(cfg, "subject strength observations bypass")
    need(isinstance(cfg["subject"], str) and cfg["subject"].strip(), "先核对处理对象")
    strength = scalar(cfg["strength"], 0, 1)
    rows = cfg["observations"]
    need(len(rows) >= 2, "需提供连续的脸部观测，不能用少量封面候选做追踪")
    observed = []
    for time, rect, confidence in rows:
        l, u, r, b = box(rect)
        observed.append(
            [
                seconds(time),
                (l + r) / 2,
                (u + b) / 2,
                r - l,
                b - u,
                scalar(confidence, 0, 1),
            ]
        )
    data = np.array(observed)
    times = data[:, 0]
    need(np.all(np.diff(times) > 0), "脸部观测时间应严格递增")
    output = np.zeros((len(ts), 5))
    # Break, don't interpolate, across loss of tracking, occlusion or a centroid jump.
    # Measure motion in units of the actual face box on each axis, not the canvas width.
    extent = np.minimum(data[1:, 3:5], data[:-1, 3:5])
    delta = np.linalg.norm(np.diff(data[:, 1:3], axis=0) / extent, axis=1)
    zoom = np.maximum(data[1:, 3:5], data[:-1, 3:5]) / extent
    lost = (
        (np.diff(times) > 0.16)
        | (delta > 0.95)
        | (zoom.max(axis=1) > 1.5)
        | (np.minimum(data[:-1, 5], data[1:, 5]) < 0.5)
    )
    for run in np.split(data, np.flatnonzero(lost) + 1):
        if len(run) < 2:
            continue
        t = run[:, 0]
        hit = (ts >= t[0]) & (ts <= t[-1])
        if not hit.any():
            continue
        x = ts[hit]
        v = np.stack([np.interp(x, t, col) for col in run[:, 1:].T], axis=1)
        if len(v) > 2:
            v = gaussian_filter1d(v, 0.65, axis=0)
        proximity = np.clip(np.minimum(x - t[0], t[-1] - x) / 0.14, 0, 1)
        v[:, -1] *= strength * proximity**2 * (3 - 2 * proximity)
        output[hit] = v
    # A known bad moment wins over confidence. Retain the original local pixels there.
    for entry in cfg.get("bypass", []):
        need(
            isinstance(entry, list) and len(entry) == 2,
            "bypass 每行给出不修肤色的原片起止秒",
        )
        lo, hi = map(seconds, entry)
        need(
            lo < hi and lo <= ts[-1] and hi >= ts[0],
            "局部保护区间未覆盖此选段，检查是否误用了成片时码",
        )
        distance = np.maximum(np.maximum(lo - ts, ts - hi), 0)
        fade = np.clip(distance / 0.14, 0, 1)
        output[:, 4] *= fade * fade * (3 - 2 * fade)
    return output


def complexion(rgb, row):
    """Subtle bounded adjustment on midtone skin only. Never change geometry or blur RGB."""
    h, w = rgb.shape[:2]
    x, y, fw, fh, strength = row
    if fw * w < 24 or fh * h < 24 or strength <= 0:
        return rgb
    x *= w
    y *= h
    fw *= w
    fh *= h
    x0 = max(0, math.floor(x - fw * 0.55))
    x1 = min(w, math.ceil(x + fw * 0.55))
    y0 = max(0, math.floor(y - fh * 0.56))
    y1 = min(h, math.ceil(y + fh * 0.56))
    tile = rgb[y0:y1, x0:x1].astype("float32")
    r, g, b = np.moveaxis(tile, -1, 0)
    lum = 0.24 * r + 0.67 * g + 0.09 * b

    def smooth(z, lo, hi):
        t = np.clip((z - lo) / (hi - lo), 0, 1)
        return t * t * (3 - 2 * t)

    mask = smooth(lum, 35.0, 104.0) * (1 - smooth(lum, 184.0, 228.0))
    mask *= (
        smooth(r - b, 12.0, 48.0)
        * smooth(r - g, 3.0, 19.0)
        * (1 - smooth(r - g, 65.0, 104.0))
        * smooth(g - b, -16.0, 2.0)
    )
    yy, xx = np.ogrid[y0:y1, x0:x1]
    radius = ((xx - x) / (0.54 * fw)) ** 2 + ((yy - y) / (0.55 * fh)) ** 2
    mask *= 1 - smooth(radius, 0.17, 1.0)
    # Avoid changing local contrast at eyes/lip contours; only a conservative proxy,
    # not a substitute for rejecting profile views or occlusions.
    px = (xx - x) / fw
    py = (yy - y) / fh
    eyes = ((np.abs(px) - 0.185) / 0.21) ** 2 + ((py + 0.166) / 0.122) ** 2
    mouth = (px / 0.34) ** 2 + ((py - 0.231) / 0.154) ** 2
    mask *= smooth(eyes, 0.36, 1.3) * smooth(mouth, 0.38, 1.24)
    offset = np.float32([1.5, 2.5, 2.8]) + (lum[:, :, None] - tile) * np.float32(
        [0.022, 0.018, 0.025]
    )
    delta = np.clip(offset * mask[:, :, None] * strength, -3, 3)
    result = rgb.copy()
    result[y0:y1, x0:x1] = np.clip(np.rint(tile + delta), 0, 255).astype("uint8")
    return result


def render(
    c, root, info, src, plan, times, positions, caps, dest, skin, observations=None, stills=None
):
    import cv2

    cv2.setNumThreads(3)
    video = info["video"]
    need(
        video.get("color_transfer") not in ("smpte2084", "arib-std-b67")
        and video.get("color_space") not in ("bt2020nc", "bt2020c"),
        "该输入需先完成色彩转换",
    )
    need(
        video.get("sample_aspect_ratio", "1:1") in ("1:1", "N/A") and info["rotation"] % 90 == 0,
        "先校正非方形像素和旋转",
    )
    need(
        Fraction(video["avg_frame_rate"]) == Fraction(video["r_frame_rate"]),
        "先按实际时间戳规范可变帧率并核对音画",
    )
    need(c.get("master"), "渲染需要同段 48k WAV，plan 不需要")
    master = local(root / c["master"])
    locked = c.get("lock_audio", False)
    need(isinstance(locked, bool), "lock_audio 需为布尔值")
    if locked:
        import locked_cut

        plan["locked"] = locked_cut.verify(master, src, plan)
    else:
        m = sf.info(master)
        need(
            m.samplerate == RATE
            and m.channels == 2
            and m.format in ("WAV", "WAVEX")
            and abs(m.frames - plan["samples"]) <= 1,
            "母带必须是同一选段的 48 kHz 双声道 WAV，采样数请看 plan",
        )
    font = str(root / c["font"]) if c.get("font") else None
    stage = None
    edge_review = None
    modern = c.get("visual") == "performance"
    if "stage" in c:
        from live_tone import EdgeReview
        from stage import Stage, pose_for_frame, words, write_line

        stage = Stage(c["stage"], list(map(seconds, c["take"])), performance=modern)
        if stage.base:
            edge_review = EdgeReview(times[0])
        marks = (
            []
            if modern and stage.cinematic
            else [
                (
                    l,
                    r,
                    words(
                        txt,
                        stage.cinematic,
                        c.get("song_title", "")
                        if i == 0 and l - times[0] < 0.6 and r - l >= 1.65
                        else "",
                    ),
                )
                for i, (l, r, txt) in enumerate(caps)
            ]
        )
    else:
        marks = [(l, r, title(txt, font)) for l, r, txt in caps]
    text_track = None
    if modern and stage and stage.cinematic:
        from performance_type import Captions

        text_track = Captions(
            c.get("song_title", ""),
            caps,
            times[0],
            plan["source_seconds"][1],
            stage.caption_y,
            c.get("opening", "brush"),
            c.get("credit", ""),
            c.get("caption_align", "center"),
        )
        marks = []
    opening = title(c["headline"], font, True) if c.get("headline") else None
    grade = palette(c.get("grade", {})) if c.get("grade") else None
    portrait = None
    if "portrait" in c:
        from beauty import Portrait, portrait_settings

        if portrait_settings(c["portrait"])[0] or "portrait_box" in c:
            if observations is None:
                import director
                from portrait_scan import observe

                area = c.get("portrait_box") or director.framing_area(
                    src, info, plan["source_seconds"]
                )
                track, scan = director.scan(src, info, plan["source_seconds"], area)
                need(
                    not scan["cuts"]
                    and scan["multiple"] <= 0.23 * scan["observations"]
                    and scan["coverage"] > 0.4,
                    "分镜或多人画面，请先单独选择主体和片段",
                )
                observations = observe(src, info, plan["source_seconds"], track)
            faces, body, detector = observations
            need(len(faces) == len(times), "人像定位与原片帧数不同，停止套用")
            plan["guide"] = {"detector": detector, "body_samples": len(body)}
    session = None
    save = newdir(dest)
    w, h = info["upright"]
    # Trim by frame number. A decimal seek can silently select the following frame.
    start, stop = plan["frame_range"]
    convert = (
        "scale=in_color_matrix=bt709:out_range=full," if video.get("color_space") == "bt709" else ""
    )
    decode = [
        exe("ffmpeg"),
        "-v",
        "error",
        "-nostdin",
        "-xerror",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(src),
        "-map",
        f"0:{video['index']}",
        "-vf",
        f"trim=start_frame={start}:end_frame={stop},{convert}format=rgb24",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    encode = [
        exe("ffmpeg"),
        "-v",
        "error",
        "-nostdin",
        "-n",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "1080x1920",
        "-framerate",
        plan["fps"],
        "-i",
        "pipe:0",
        "-i",
        str(master),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-map_metadata",
        "-1",
        "-vf",
        "scale=out_color_matrix=bt709:in_range=full:out_range=tv,format=yuv420p,setsar=1",
        "-colorspace",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_range",
        "tv",
        "-c:v",
        "libx264",
        "-threads",
        "5",
        "-preset",
        "fast",
        "-crf",
        "16",
        "-g",
        str(round(float(Fraction(plan["fps"])) * 2)),
        *(["-c:a", "copy"] if locked else ["-c:a", "aac", "-b:a", "320k", "-ar", "48000"]),
        "-movflags",
        "+faststart",
        str(save / "review.mp4"),
    ]
    with (
        subprocess.Popen(decode, stdout=subprocess.PIPE) as rd,
        subprocess.Popen(encode, stdin=subprocess.PIPE) as wr,
    ):
        try:
            if "guide" in plan:
                if modern and stage and stage.base and stage.look == "concert":
                    from matte_runtime import status as temporal_status
                    from session_light import Session

                    if all(temporal_status().values()):
                        session = Session.create(src, info, plan["source_seconds"], observations)
                    else:
                        plan["alerts"].append("此环境未配齐连续分区模型，保留整幅现场调色")
                if portrait_settings(c["portrait"])[0]:
                    portrait = Portrait(faces, float(Fraction(plan["fps"])), c["portrait"])
            for index, (t, pos) in enumerate(zip(times, positions, strict=True)):
                buf = rd.stdout.read(w * h * 3)
                need(len(buf) == w * h * 3, "原片解码长度与计划不符")
                frame = np.frombuffer(buf, "uint8").reshape(h, w, 3)
                if skin is not None:
                    frame = complexion(frame, skin[index])
                rgb = reframe(frame, pos)
                if grade is not None:
                    rgb = apply_grade(rgb, grade)
                cut = index == 0 or any(times[index - 1] < u <= t for u in plan["cuts"])
                if stage:
                    pre_light = rgb
                    pose = (
                        pose_for_frame(observations[1], t, pos, [w, h])
                        if observations is not None
                        else None
                    )
                    fg = session.get(frame, index, t, pos, (W, H)) if session else None
                    if fg is not None:
                        rgb = session.shade(rgb, fg, stage.light(t), stage.base, stage.detail)
                        stage.n += 1
                    else:
                        rgb = stage.apply(rgb, t, cut, pose)
                    if edge_review is not None:
                        edge_review.observe(pre_light, rgb, index, t)
                if stills is not None and index in stills:
                    # Save only chosen frames, in memory, with the same temporal evidence as the film.
                    if session is not None and session.alpha is not None:
                        stills[index] = (frame, session.last, session.rect)
                    else:
                        stills[index] = (frame, None, None)
                if portrait is not None:
                    rgb = portrait.apply(rgb, index, pos, cut)
                if opening is not None and t - times[0] < 2.8:
                    draw(rgb, opening, 275, min(1.0, (2.8 - t + times[0]) / 0.48))
                if text_track is not None:
                    text_track.apply(rgb, t)
                for l, r, mark in marks:
                    if l <= t < r:
                        opacity = min(1.0, (t - l + 0.024) / 0.08, (r - t) / 0.09)
                        if stage:
                            drop = (
                                round(11 * (1 - min(1, (t - l) / 0.22)) ** 3)
                                if stage.cinematic
                                else 0
                            )
                            write_line(rgb, mark, round(stage.caption_y * H) + drop, opacity)
                        else:
                            draw(rgb, mark, 1350, opacity)
                if stage:
                    rgb = stage.finish(rgb, t)
                wr.stdin.write(memoryview(rgb))
        finally:
            if session is not None:
                session.close()
            if portrait is not None:
                portrait.close()
            rd.stdout.close()
            wr.stdin.close()
        need(rd.wait() == 0 and wr.wait() == 0, "渲染未完成，不可交付")
    if stage:
        plan["light"] = {
            "look": stage.look,
            "segmented": bool(session is not None or (not stage.full_frame and stage.base)),
            "mask_fallback": stage.fallback,
            "frames": stage.n,
        }
    if edge_review is not None:
        checks = plan["edge_review"] = edge_review.report()
        if checks["moments"]:
            marks = "、".join(f"{m['film_s']:.2f}" for m in checks["moments"])
            plan["alerts"].append(f"调光后浅色边缘明显变暗，复看成片第 {marks} 秒的衣缘和舞台字")
            try:
                checks["sheet"] = edge_review.sheet(save, checks["moments"])
            except (OSError, ValueError) as error:
                plan["alerts"].append(f"未能生成亮边对照图，请按时码复看成片。{error}")
        elif not checks["measured_frames"]:
            plan["alerts"].append("浅色边缘样本不足，请对照原片检查人物与背景交界")
    if session is not None:
        plan["session_light"] = session.report()
    if portrait is not None:
        plan["portrait"] = portrait.report()
        plan["alerts"].extend(plan["portrait"]["reasons"])
        if not portrait.applied:
            plan["alerts"].append("人像可信度或可用尺寸不足，未进行面部修饰")
    if locked:
        need(
            locked_cut.fingerprint(save / "review.mp4") == plan["locked"]["aac"],
            "锁音失败，AAC 数据已变化",
        )
    plan["review"] = str(save / "review.mp4")
    (save / "plan.json").write_text(dump(plan))
    return plan


def moments(segments, start, end):
    intervals = []
    for label, a, b in segments or [("选区", start, end)]:
        lo, hi = seconds(a), seconds(b)
        need(label.strip() and start <= lo < hi <= end, "候选时段须在目标歌曲范围内")
        intervals.append((label, lo, hi))
    return intervals


def shortlist(items, lo, hi, step, limit, size):
    # Limit bursts from the same motion and sample several parts of the requested event.
    # Capture quality cannot tell whether a performance expression is flattering.
    width, height = size
    count = min(4, limit)
    bins = [[] for _ in range(count)]
    for item in items:
        t = item["time"]
        if lo <= t < hi:
            bins[int((t - lo) * count / (hi - lo))].append(item)

    def quality(item):
        return item.get("quality", item.get("detection_confidence", 0.0))

    for group in bins:
        group.sort(key=quality, reverse=True)
    first = [g[0] for g in bins if g]
    rest = [v for g in bins for v in g[1:]]
    picks = []
    for item in sorted(first, key=quality, reverse=True) + sorted(rest, key=quality, reverse=True):
        t = item["time"]
        if any(abs(t - j["time"]) < max(step * 1.15, 0.16) for j in picks):
            continue
        left, _top, right, _bottom = item["rect"]
        shoulder = item.get("shoulders")
        slope = None
        if shoulder:
            l, r = sorted(shoulder)
            slope = round(
                math.degrees(math.atan2((r[1] - l[1]) * height, (r[0] - l[0]) * width)),
                1,
            )
        picks.append(
            {
                "time": round(t, 4),
                "rect": [round(x, 4) for x in item["rect"]],
                "native_face_px": round((right - left) * width, 1),
                "shoulders_visible": bool(shoulder),
                "shoulder_slope_deg": slope,
                "quality": round(item["quality"], 3) if "quality" in item else None,
                "detection_confidence": round(item["detection_confidence"], 3)
                if "detection_confidence" in item
                else None,
                "head_roll_deg": round(item["tilt"], 1) if "tilt" in item else None,
                "inspect_s": [
                    round(max(lo, t - 0.20), 4),
                    round(t, 4),
                    round(min(max(t, hi - 0.04), t + 0.20), 4),
                ],
            }
        )
        if len(picks) >= limit:
            break
    return picks


def portraits(a):
    import json

    info = probe(a.source)
    need("video" in info and info["rotation"] % 90 == 0, "请先转正视频")
    t0, t1 = window(a.span, info["duration"])
    step = scalar(a.step, 0.04, 600)
    spans = moments(a.moment, t0, t1)
    need(
        sum(math.ceil((hi - lo) / step) for label, lo, hi in spans) <= 1500 and 1 <= a.limit <= 120,
        "按曲目分段取样，缩小搜索范围",
    )
    rect = box(a.box or [0.0, 0.0, 1.0, 1.0])
    loc = Path(__file__).with_name("portraits.swift")
    rows = []
    count = 0
    missing = []
    requested = getattr(a, "engine", "auto")
    using = (
        "vision" if requested == "vision" or (requested == "auto" and rt.has_vision()) else "yunet"
    )
    engine_log = []
    multiple = []
    for name, lo, hi in spans:
        reason = None
        items = []
        engine = using
        if engine == "vision":
            try:
                need(rt.has_vision(), "没有 Swift 和 Apple Vision，改用 --engine yunet")
                items = json.loads(call(["swift", loc, local(a.source), lo, hi, step, *rect]))
                if not items and requested == "auto" and rt.asset(rt.DETECTOR).is_file():
                    reason = "Vision 未检出，改查 YuNet"
                    engine = "yunet"
            except (OSError, ValueError) as e:
                if requested != "auto":
                    raise
                reason = str(e)[:150]
                engine = "yunet"
        if engine == "yunet":
            from frame_scan import locate

            items = locate(a.source, info, lo, hi, step, rect)
        engine_log.append({"moment": name, "engine": engine, "fallback": reason})
        frames = [round(it["time"], 5) for it in items]
        if len(frames) > len(set(frames)):
            multiple.append(name)
        count += len(items)
        picks = shortlist(items, lo, hi, step, a.limit, info["upright"])
        if not picks:
            missing.append(name)
        rows.extend({"moment": name, "engine": engine, **entry} for entry in picks)
    return {
        "engines": engine_log,
        "multiple_faces": multiple,
        "subject_review": "有人物同框。先看全景，给主角单独限定 --box 后重查，再核对同帧搭档。不可把检出最清楚的人当成主角。"
        if multiple
        else "按原片核实人物，检测器不能确认身份。",
        "detections": count,
        "candidates": rows,
        "check_manually": missing,
        "note": "Vision 按拍摄质量、YuNet 按检出置信度分时段提名，后者无肩线数据，无审美结论。脸宽为源像素，肩线斜率受姿势和透视影响，不用它矫形。不认人，漏检段回看原片。inspect_s 供前后帧复看。",
    }


def camera(a, observations=None):
    if a.action == "portraits":
        return portraits(a)
    if a.action == "sheets":
        return sheets(a)
    path = local(a.recipe)
    c = load(path)
    keys(
        c,
        "source song take shots protect captions master headline font grade complexion stage portrait portrait_box lock_audio song_title visual opening credit caption_align",
    )
    need(isinstance(c.get("song_title", ""), str), "歌名须是文字")
    need(c.get("visual", "classic") in ("classic", "performance"), "运镜模式无效")
    if "portrait" in c:
        from beauty import portrait_settings

        need("complexion" not in c, "请只选一种人像处理，避免重复磨皮")
        portrait_settings(c["portrait"])
    if "stage" in c:
        from stage import settings

        settings(c["stage"], list(map(seconds, c["take"])))
    if "grade" in c:
        palette(c["grade"])
    src = local(path.parent / c["source"])
    info = probe(src)
    plan, times, positions, caps = geometry(c, info)
    skin = None
    if "complexion" in c:
        skin = complexion_track(c["complexion"], times)
        w, h = info["upright"]
        active = (skin[:, 4] > 0) & (skin[:, 2] * w >= 24) & (skin[:, 3] * h >= 24)
        plan["skin_eligible_frames"] = int(active.sum())
        if not active.any():
            plan["alerts"].append("未见连续且可靠的脸部观测，将保持原图")
    if a.action == "plan":
        return plan
    return render(
        c,
        path.parent,
        info,
        src,
        plan,
        times,
        positions,
        caps,
        a.out,
        skin,
        observations,
        getattr(a, "stills", None),
    )
