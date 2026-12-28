"""Verify localized changes to prior PCM masters and optional locked video packets."""

import hashlib
import subprocess

import numpy as np
import soundfile as sf
from studio import RATE, exe, local, need, seconds


def packet_signature(path):
    # Hash the encoded elementary stream; separately check per-packet presentation times.
    process = subprocess.Popen(
        [
            exe("ffmpeg"),
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            str(local(path)),
            "-map",
            "0:V:0",
            "-an",
            "-c:v",
            "copy",
            "-f",
            "framehash",
            "-hash",
            "sha256",
            "pipe:1",
        ],
        stdout=subprocess.PIPE,
    )
    payload = hashlib.sha256()
    timeline = hashlib.sha256()
    count = 0
    with process:
        for line in process.stdout:
            if line.startswith(b"#tb "):
                timeline.update(line)
            if line.startswith(b"#") or not line.strip():
                continue
            row = line.split(b",")
            need(len(row) >= 6, "未识别的视频包记录")
            payload.update(row[5].strip())
            timeline.update(b",".join(row[:4]))
            count += 1
    need(count and process.returncode == 0, "无法完整核对视频流")
    return {"packets": count, "payload": payload.hexdigest(), "time": timeline.hexdigest()}


def changes(previous, current, allowed, margin=0.0, epsilon=1e-6):
    """Times refer to the exported clip. Report target changes and all spill separately."""
    need(0 <= margin <= 0.5 and 0 <= epsilon <= 0.001, "请核对时间余量和采样阈值")
    with sf.SoundFile(local(previous)) as a, sf.SoundFile(local(current)) as b:
        for t in [a, b]:
            need(
                t.format in ("WAV", "WAVEX", "AIFF", "FLAC")
                and t.subtype.startswith(("PCM_", "FLOAT", "DOUBLE")),
                "先用无损母带比较，AAC 的邻帧差异不能用于此检查",
            )
        need(
            (a.samplerate, a.channels, len(a)) == (b.samplerate, b.channels, len(b)),
            "两版时钟、声道或采样数不一致，先核对文件",
        )
        rate = a.samplerate
        need(rate == RATE and a.channels in (1, 2) and len(a) > 0, "需要 48 kHz 单声道或双声道母带")
        windows = []
        for u, v in sorted((seconds(i), seconds(j)) for i, j in allowed):
            x, y = round(u * rate), round(v * rate)
            need(
                0 <= x < y <= len(a) and (not windows or x >= windows[-1][1]),
                "改动区间重叠、重复或超出成片",
            )
            windows.append((x, y))
        pad = round(margin * rate)
        # Where margins overlap, split them at the midpoint so no sample is counted twice.
        extents = []
        for k, (start, end) in enumerate(windows):
            lo = max(0, start - pad)
            hi = min(len(a), end + pad)
            if k:
                lo = max(lo, (windows[k - 1][1] + start) // 2)
            if k + 1 < len(windows):
                hi = min(hi, (end + windows[k + 1][0]) // 2)
            extents.append((lo, hi))
        per = [
            {
                "allowed_s": [x / rate, y / rate],
                "first_s": None,
                "end_exclusive_s": None,
                "exact_samples": 0,
                "above_threshold_samples": 0,
            }
            for x, y in windows
        ]
        exact = 0
        nchanged = 0
        spill = 0
        first = None
        extreme = 0.0
        hits = [0] * len(windows)
        for offset in range(0, len(a), rate * 10):
            x = a.read(rate * 10, always_2d=True)
            y = b.read(rate * 10, always_2d=True)
            diff = np.abs(y - x).max(axis=1)
            need(np.all(np.isfinite(diff)), "母带包含无效采样")
            indices = np.flatnonzero(diff > 0) + offset
            exact += len(indices)
            for k, (left, right) in enumerate(extents):
                l, r = indices.searchsorted([left, right])
                if r > l:
                    part = per[k]
                    if part["first_s"] is None:
                        part["first_s"] = round(float(indices[l]) / rate, 8)
                    part["end_exclusive_s"] = round((float(indices[r - 1]) + 1) / rate, 8)
                    part["exact_samples"] += int(r - l)
                    part["above_threshold_samples"] += int(
                        np.count_nonzero(diff[indices[l:r] - offset] > epsilon)
                    )
            ids = np.flatnonzero(diff > epsilon) + offset
            nchanged += len(ids)
            inside = np.zeros(len(ids), dtype=bool)
            for k, (start, end) in enumerate(windows):
                hits[k] += int(np.sum((ids >= start) & (ids < end)))
                inside |= (ids >= start - pad) & (ids < end + pad)
            if not inside.all():
                out = ids[~inside]
                if first is None:
                    first = float(out[0]) / rate
                spill += len(out)
                extreme = max(extreme, float(diff[out - offset].max()))
    for part in per:
        part["exact_changed_s"] = round(part["exact_samples"] / rate, 6)
        part["above_threshold_s"] = round(part["above_threshold_samples"] / rate, 6)
    exact_spill = exact - sum(part["exact_samples"] for part in per)
    return {
        "exact_changed_s": round(exact / rate, 6),
        "exact_changed_samples": exact,
        "exact_outside_samples": exact_spill,
        "regions": per,
        "changed_s": round(nchanged / rate, 6),
        "changed_samples": nchanged,
        "outside_samples": spill,
        "first_outside_s": first,
        "peak_outside_delta": extreme,
        "window_hits": hits,
        "margin_s": margin,
        "epsilon": epsilon,
        "status": "fail" if spill else ("review" if 0 in hits or exact_spill else "measured"),
    }


def revision(a):
    result = changes(a.previous, a.current, a.allow, a.margin, a.epsilon)
    if a.video:
        old, new = map(packet_signature, a.video)
        result["locked_video"] = {
            "same_packets": old["payload"] == new["payload"] and old["packets"] == new["packets"],
            "same_timing": old["time"] == new["time"],
            "count": new["packets"],
        }
        if old != new:
            result["status"] = "fail"
    result["note"] = (
        "exact 含微小接缝差，changed_s 按 epsilon 统计，均为选段秒，区间右端不含。未传 --video 时未核对画面。还须复听接缝、音色和气息。"
    )
    return result
