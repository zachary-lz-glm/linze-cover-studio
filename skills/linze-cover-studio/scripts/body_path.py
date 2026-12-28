"""Approximate hands, shoulders and feet for anticipatory cropping, not body reshaping."""

import numpy as np
import runtime as rt
from picture_setup import POSE_HASH, POSE_NAME, original
from studio import need


def pose_path():
    return original(POSE_NAME)


def positions(src, info, take, track):
    import cv2
    import mediapipe as mp
    from frame_scan import sample
    from mediapipe.tasks.python import vision

    width, height = info["upright"]
    known = track[np.isfinite(track[:, 3])]
    need(len(known) > 1, "缺少人体轨迹")
    p = pose_path()
    need(p.is_file() and rt.sha(p) == POSE_HASH, "全身定位模型校验失败")
    opts = vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_buffer=p.read_bytes()),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=1,
        min_pose_detection_confidence=0.41,
        min_pose_presence_confidence=0.41,
        min_tracking_confidence=0.55,
        output_segmentation_masks=False,
    )
    output = []
    cv2.setNumThreads(2)
    # Sampled at about 12 Hz. Do not carry the 3D landmarks, classifications or crops out of this worker.
    with vision.PoseLandmarker.create_from_options(opts) as task:
        for t, rgb, area in sample(src, info, *take, 0.075, (0, 0, 1, 1), 1100):
            sh, sw = rgb.shape[:2]
            cx, top, lt, rt0, bottom = [
                np.interp(t, known[:, 0], known[:, k]) for k in (3, 4, 5, 6, 7)
            ]
            height0 = bottom - top
            side = max(1.32 * height0 * sh, 1.8 * (rt0 - lt) * sw, 130)
            x = (0.54 * cx + 0.23 * (lt + rt0)) * sw
            y = (bottom + top) * sh * 0.5
            left, up = np.maximum([0, 0], [x - side * 0.5, y - side * 0.5]).astype(int)
            right, down = np.minimum([sw, sh], [x + side * 0.5, y + side * 0.5]).astype(int)
            patch = np.ascontiguousarray(rgb[up:down, left:right])
            result = task.detect_for_video(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=patch), round(t * 1000)
            )
            if not result.pose_landmarks:
                continue
            points = result.pose_landmarks[0]

            def xy(i, points=points, right=right, left=left, up=up, down=down, sw=sw, sh=sh):
                f = points[i]
                return [
                    (f.x * (right - left) + left) / sw,
                    (f.y * (down - up) + up) / sh,
                    min(float(f.visibility or 0), float(f.presence or 0)),
                ]

            nose = xy(0)
            if abs(nose[0] - cx) * width > max(50, 0.26 * height0 * height):
                continue
            if not top - 0.10 <= nose[1] <= top + 0.36 * height0 + 0.05:
                continue
            # 0 nose, 1..4 shoulders and elbows, 5..8 wrists and index fingers, 9..12 heels and toes.
            idx = [0, 11, 12, 13, 14, 15, 16, 19, 20, 29, 30, 31, 32]
            output.append([t, *(value for i in idx for value in xy(i))])
    return np.asarray(output, dtype=np.float32).reshape(-1, 40)
