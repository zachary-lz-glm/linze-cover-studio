"""Stream selected RGB frames with their real timestamps, also on hosts without Apple Vision."""

import os
import queue
import re
import subprocess
from collections import deque
from threading import Thread

import numpy as np
import runtime as rt
from PIL import Image, ImageDraw, ImageFont
from studio import exe, local, need


def sample(src, info, lo, hi, step, rect, longest):
    """Keep only one scaled frame in memory. Pair showinfo PTS with passthrough frame order."""
    width, height = info["upright"]
    x, y, r, b = rect
    left, top = int(width * x), int(height * y)
    w, h = int(width * r) - left, int(height * b) - top
    need(min(w, h) >= 8, "取样区域太小")
    scale = min(1, longest / max(w, h))
    sw, sh = max(1, round(w * scale)), max(1, round(h * scale))
    # Exact odd-offset crop on subsampled 10-bit HEVC can misalign the U/V planes.
    # Convert before a non-even crop; preserve the caller's actual pixel rectangle.
    pre = "format=rgb24," if (left | top | w | h) & 1 else ""
    vf = (
        f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{step})',"
        f"{pre}crop={w}:{h}:{left}:{top}:exact=1,scale={sw}:{sh},format=rgb24,showinfo=checksum=0"
    )
    cmd = [
        exe("ffmpeg"),
        "-hide_banner",
        "-nostats",
        "-nostdin",
        "-loglevel",
        "info",
        "-protocol_whitelist",
        "file,pipe",
        "-ss",
        str(lo),
        "-t",
        str(hi - lo),
        "-i",
        str(local(src)),
        "-map",
        f"0:{info['video']['index']}",
        "-vf",
        vf,
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    times = queue.SimpleQueue()
    tail = deque(maxlen=4)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:

        def timestamps():
            try:
                for line in proc.stderr:
                    if b"showinfo" in line:
                        match = re.search(
                            rb"\bn:\s*(\d+)\s+pts:\s*[-\d]+\s+pts_time:([-+.e\d]+)", line
                        )
                        if match:
                            times.put((int(match[1]), lo + float(match[2])))
                    else:
                        tail.append(line.decode(errors="replace")[-160:].strip())
            finally:
                times.put(None)

        reader = Thread(target=timestamps, daemon=True)
        reader.start()
        try:
            size = sw * sh * 3
            index = 0
            while data := proc.stdout.read(size):
                need(len(data) == size, "选帧数据不完整")
                try:
                    stamp = times.get(timeout=3)
                except queue.Empty as e:
                    raise ValueError("无法读取真实帧时码，请核对 FFmpeg") from e
                need(stamp and stamp[0] == index, "画面与时码没有逐帧对应")
                index += 1
                if lo - 1e-5 <= stamp[1] < hi:
                    yield (
                        max(lo, stamp[1]),
                        np.frombuffer(data, "uint8").reshape(sh, sw, 3),
                        (left, top, w, h),
                    )
            need(proc.wait() == 0, "选帧失败 " + " ".join(tail))
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            reader.join(timeout=3)


def sheet_pages(src, info, start, stop, step, rect, folder):
    count = 0
    stamps = []
    font = ImageFont.load_default(size=18)
    for i, (t, rgb, _) in enumerate(sample(src, info, start, stop, step, rect, 300)):
        if i % 20 == 0:
            canvas = Image.new("RGB", (1312, 1313), "#141822")
            pen = ImageDraw.Draw(canvas)
        image = Image.fromarray(rgb)
        image.thumbnail((258, 290))
        x, y = (i % 5) * 263, (i % 20 // 5) * 329
        canvas.paste(image, (x + (260 - image.width) // 2, y + (290 - image.height) // 2))
        sec, ms = divmod(round(t * 1000), 1000)
        m, s = divmod(sec, 60)
        pen.text(
            (x + 8, y + 294),
            f"{m // 60:02d}:{m % 60:02d}:{s:02d}.{ms:03d}",
            fill="white",
            font=font,
        )
        stamps.append(round(t, 6))
        if i % 20 == 19:
            count += 1
            canvas.save(folder / f"review-{count:03d}.jpg", quality=94)
    if len(stamps) % 20:
        count += 1
        canvas.save(folder / f"review-{count:03d}.jpg", quality=94)
    need(count, "未取得画面，检查时段与可解码性")
    return {
        "folder": str(folder),
        "pages": count,
        "range": [start, stop],
        "timestamps_s": stamps,
        "note": "表情检查表按原片实取帧时码排列。放大检查眼神、肩线与麦克风，最终回原片核对相邻帧。",
    }


def detector():
    os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
    import cv2

    model = rt.asset(rt.DETECTOR)
    need(rt.verified(model, rt.DETECTOR), "缺少已校验的 YuNet 模型，请检查安装或用 sheets 复看")
    cv2.setNumThreads(2)
    return cv2.FaceDetectorYN.create("onnx", model.read_bytes(), b"", (320, 320), 0.62, 0.3, 1500)


def locate(src, info, lo, hi, step, rect):
    engine = detector()
    import cv2

    width, height = info["upright"]
    items = []
    for t, rgb, (x0, y0, w, h) in sample(src, info, lo, hi, step, rect, 1600):
        sh, sw = rgb.shape[:2]
        if min(sh, sw) < 32:
            continue
        engine.setInputSize((sw, sh))
        _, faces = engine.detect(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
        for row in [] if faces is None else faces:
            if not np.isfinite(row).all():
                continue
            x, y, fw, fh = map(float, row[:4])
            l = max(0, x)
            r = min(sw, x + fw)
            top = max(0, y)
            bottom = min(sh, y + fh)
            if r <= l or bottom <= top:
                continue
            items.append(
                {
                    "time": t,
                    "rect": [
                        (x0 + l * w / sw) / width,
                        (y0 + top * h / sh) / height,
                        (x0 + r * w / sw) / width,
                        (y0 + bottom * h / sh) / height,
                    ],
                    "detection_confidence": float(row[-1]),
                }
            )
    return items
