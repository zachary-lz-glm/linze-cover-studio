"""Camera-local face guides. A short-lived process returns geometry in memory, never identities."""

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import runtime as rt
from studio import local, need, probe

OUTLINE = [
    10,
    109,
    67,
    103,
    54,
    21,
    162,
    127,
    234,
    93,
    132,
    58,
    172,
    136,
    150,
    149,
    176,
    148,
    152,
    377,
    400,
    378,
    379,
    365,
    397,
    288,
    361,
    323,
    454,
    356,
    389,
    251,
    284,
    332,
    297,
    338,
]
BROW_L = [33, 160, 159, 158, 133, 153, 145, 144, 70, 63, 105, 66, 107]
BROW_R = [362, 385, 386, 387, 263, 373, 374, 380, 336, 296, 334, 293, 300]
LIPS = [61, 40, 37, 0, 267, 270, 291, 321, 314, 17, 84, 91]
FACETS = [OUTLINE, BROW_L, BROW_R, LIPS, [1, 6, 168, 152, 234, 454]]
IDS = [index for facet in FACETS for index in facet]
COLUMNS = 15 + 2 * len(IDS)


def detect(src, info, take, track, use_mesh=True):
    from contextlib import ExitStack

    import cv2
    from frame_scan import detector, sample

    # Never interpret an accompanying performer or a background face as the subject.
    data = track[np.isfinite(track[:, 3])]
    need(len(data) >= 2, "人物观测不足")
    width, height = info["upright"]
    mode = detector()
    mode.setInputSize((384, 384))
    mode.setScoreThreshold(0.50)
    hints = []
    for row in data:
        ht = max(32.0, (row[7] - row[4]) * height)
        hints.append(
            (
                row[3] * width,
                (row[4] * height + 0.11 * ht),
                min(width, height, max(96, 0.40 * ht)),
            )
        )
    hints = np.array(hints)
    x0, y0 = np.maximum(np.min(hints[:, :2] - hints[:, 2, None] * 0.65, axis=0), 0).astype(int)
    x1, y1 = np.minimum(
        np.max(hints[:, :2] + hints[:, 2, None] * 0.65, axis=0) + 1, [width, height]
    ).astype(int)
    # Expand outwards to even boundaries on subsampled input.
    rect = (
        int(x0) // 2 * 2 / width,
        int(y0) // 2 * 2 / height,
        min(width, (int(x1) + 1) // 2 * 2) / width,
        min(height, (int(y1) + 1) // 2 * 2) / height,
    )
    output = []
    with ExitStack() as resources:
        mesh = None
        if use_mesh:
            import mediapipe as mp
            from mediapipe.tasks.python import vision

            need(rt.verified(rt.FACE_TASK, rt.LANDMARKER), "面部轮廓模型不匹配")
            opt = vision.FaceLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_buffer=rt.FACE_TASK.read_bytes()),
                min_face_detection_confidence=0.36,
                min_face_presence_confidence=0.41,
                num_faces=1,
            )
            mesh = resources.enter_context(vision.FaceLandmarker.create_from_options(opt))
        for t, crop, geo in sample(src, info, *take, 0, rect, max(width, height)):
            pos = np.array([np.interp(t, data[:, 0], col) for col in hints.T])
            offset = np.array(geo[:2])
            side = min(*crop.shape[:2], max(48, round(pos[2])))
            x, y = np.rint(
                np.clip(pos[:2] - offset - side * 0.5, 0, np.array(crop.shape[1::-1]) - side)
            ).astype(int)
            tile = crop[y : y + side, x : x + side]
            chip = cv2.resize(tile, (384, 384), interpolation=cv2.INTER_CUBIC)
            _, faces = mode.detect(cv2.cvtColor(chip, cv2.COLOR_RGB2BGR))
            row = np.full(COLUMNS, np.nan, np.float32)
            output.append(row)
            if faces is None:
                continue
            candidates = []
            for face in faces:
                if not np.isfinite(face).all() or min(face[2:4]) < 28 or max(face[2:4]) > 292:
                    continue
                dist = np.linalg.norm(face[:2] + face[2:4] / 2 - 192) / 384
                if dist > 0.39:
                    continue
                candidates.append((float(face[14] - 0.78 * dist), face))
            candidates.sort(key=lambda c: -c[0])
            if not candidates or len(candidates) > 1 and candidates[0][0] - candidates[1][0] < 0.14:
                continue
            found = candidates[0][1].copy()
            found[:14] *= side / 384
            found[:2] += offset + [x, y]
            found[4:14] += np.tile(offset + [x, y], 5)
            row[:15] = found
            if mesh is None or min(found[2:4]) < 27 or found[14] < 0.56:
                continue
            # Keep a full head and part of the shoulders for the mesh, not only a skin crop.
            scale = np.clip(3.75 * found[3], side * 0.65, side)
            l, u = np.rint(
                np.clip(
                    found[:2] + found[2:4] / 2 - offset - scale * 0.5,
                    0,
                    np.array(crop.shape[1::-1]) - scale,
                )
            ).astype(int)
            win = cv2.resize(
                crop[u : u + round(scale), l : l + round(scale)],
                (288, 288),
                interpolation=cv2.INTER_CUBIC,
            )
            r = mesh.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=win))
            if not r.face_landmarks:
                continue
            pts = (
                np.array([[v.x, v.y] for v in r.face_landmarks[0]], np.float32) * round(scale)
                + offset
                + [l, u]
            )
            if np.linalg.norm(pts[1] - found[8:10]) > 0.28 * found[3]:
                continue
            row[15:] = pts[IDS].ravel()
    return np.array(output, dtype=np.float32)


def observe(src, info, take, track):
    from body_path import pose_path
    from studio import REVIEW

    geom = track[np.isfinite(track[:, 3])]
    need(len(geom) > 1 and np.isfinite(geom[:, :8]).all(), "人物运动数据不完整")
    use = REVIEW.is_file() and rt.verified(rt.FACE_TASK, rt.LANDMARKER)
    fallback = None
    pose_ready = pose_path().is_file()
    if use:
        request = {
            "source": str(src),
            "take": take,
            "track": geom[:, :8].tolist(),
            "pose": pose_ready,
        }
        env = dict(os.environ, PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
        env.setdefault("MPLCONFIGDIR", str(rt.ROOT / "review/cache/mpl"))
        child = subprocess.run(
            [str(REVIEW), "-E", "-s", "-B", str(Path(__file__).resolve())],
            input=json.dumps(request, allow_nan=False).encode(),
            env=env,
            capture_output=True,
            timeout=1200,
            check=False,
        )
        if child.returncode == 0:
            with np.load(io.BytesIO(child.stdout), allow_pickle=False) as output:
                arr, pose = output["faces"], output["body"]
            need(arr.ndim == 2 and arr.shape[1] == COLUMNS, "面部定位格式异常")
            need(pose.ndim == 2 and pose.shape[1] == 40, "肢体定位格式异常")
            return arr, pose, "YuNet + MediaPipe"
        fallback = "轮廓识别未就绪，改用保守五点保护"
    return detect(src, info, take, track, False), np.empty((0, 40)), fallback or "YuNet"


if __name__ == "__main__":
    q = json.load(sys.stdin)
    src = local(q["source"])
    info = probe(src)
    track = np.asarray(q["track"])
    xy = detect(src, info, q["take"], track, True)
    pose = np.empty((0, 40))
    if q["pose"]:
        from body_path import positions

        pose = positions(src, info, q["take"], track)
    buf = io.BytesIO()
    np.savez(buf, faces=xy, body=pose)
    sys.stdout.buffer.write(buf.getvalue())
