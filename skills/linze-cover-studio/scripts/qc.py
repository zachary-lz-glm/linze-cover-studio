"""Read-only, full decode and time checks. Never equate a pass with human approval."""

import re
import subprocess
from fractions import Fraction

import numpy as np
from scipy import signal

from listening import stats
from studio import RATE, exe, local, need, probe, read


def offsets(dst, reference, step, fs=RATE):
    # Use one channel rather than folding a phase-compromised original.
    n = min(len(dst), len(reference))
    hop = round(step * fs)
    need(n >= hop, "用于时间核对的区间太短")

    def pre(arr):
        filt = signal.butter(2, [130, 7400], btype="bandpass", fs=fs, output="sos")
        return signal.sosfilt(filt, arr[:n, 0])

    x, y = pre(dst), pre(reference)
    positions = list(range(0, n - hop + 1, hop))
    if n - positions[-1] - hop > fs * 0.02:
        positions.append(n - hop)
    gaps = []
    weak = []
    delays = []
    correlations = []
    for j in positions:
        u = x[j : j + hop]
        v = y[j : j + hop]
        power = np.linalg.norm(u) * np.linalg.norm(v)
        if power < 1e-8:
            weak.append(round(j / fs, 3))
            continue
        cc = signal.correlate(u, v, method="fft") / power
        idx = np.argmax(abs(cc))
        corr = float(cc[idx])
        lag = int(idx) - hop + 1
        if abs(corr) < 0.20:
            weak.append(round(j / fs, 3))
            continue
        delays.append(abs(lag))
        correlations.append(corr)
        if abs(lag) > fs * 0.005 or corr < 0:
            gaps.append(
                {
                    "time": round(j / fs, 3),
                    "lag_ms": round(lag * 1000 / fs, 3),
                    "correlation": round(corr, 3),
                }
            )
    return {
        "step": step,
        "windows": len(positions),
        "measured": len(delays),
        "weak_seconds": weak,
        "over_5ms_or_reversed": gaps,
        "max_abs_lag_samples": max(delays, default=None),
        "median_correlation": round(float(np.median(correlations)), 3) if correlations else None,
    }


def check(a):
    info = probe(a.film)
    need("video" in info and len(info["audio"]) == 1, "需要含单一成片声音轨的视频")
    v, au = info["video"], info["audio"][0]
    flags = []
    fatal = []
    need((a.source is None) == (a.start is None), "核对原声须同时指定 --source 和 --start")
    need(a.source is not None or a.stream is None, "--stream 指原片音轨，需要 --source")
    if (
        info["upright"] != [1080, 1920]
        or info["rotation"]
        or v.get("sample_aspect_ratio", "1:1") != "1:1"
    ):
        fatal.append("非标准竖屏 1080×1920 方形像素")
    if au.get("sample_rate") != "48000" or au.get("channels") != 2:
        flags.append("采样率或声道待核对")
    if (
        v.get("codec_name") != "h264"
        or au.get("codec_name") != "aac"
        or v.get("pix_fmt") != "yuv420p"
    ):
        flags.append("检查播放器兼容性")
    if v.get("color_space") != "bt709":
        flags.append("复核色彩标注")
    duration = float(v.get("duration", info["duration"]))
    tolerance = max(0.03, 1 / float(Fraction(v["avg_frame_rate"])))
    if abs(float(v.get("start_time", 0)) - float(au.get("start_time", 0))) > tolerance:
        fatal.append("音视频起点差超过一帧")
    if abs(float(au.get("duration", info["duration"])) - duration) > tolerance:
        fatal.append("音视频长度差超过一帧")
    test = subprocess.run(
        [
            exe("ffmpeg"),
            "-nostdin",
            "-hide_banner",
            "-nostats",
            "-xerror",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            str(local(a.film)),
            "-vf",
            "scale=270:480,blackdetect=d=0.1:pix_th=0.055,freezedetect=n=-54dB:d=0.35",
            "-af",
            "ebur128=peak=true:framelog=verbose",
            "-f",
            "null",
            "-",
        ],
        stderr=subprocess.PIPE,
        check=False,
    )
    log = test.stderr.decode(errors="replace")
    need(test.returncode == 0, "无法完整解码 " + log[-450:])
    anomalies = [line for line in log.splitlines() if "freeze_" in line or "black_start" in line]
    if anomalies:
        flags.append("复看黑场或定格，含有意停顿")
    peak = re.findall(r"Peak:\s+([.\d-]+) dBFS", log)
    tp = float(peak[-1]) if peak else None
    if tp is None or tp > -1:
        flags.append("真峰未取得或余量小于 1 dB")
    if tp is not None and tp >= 0:
        fatal.append("编码后峰值达到或超过 0 dBTP")
    y = read(a.film)
    level = stats(y)
    if level["LUFS"] is None:
        fatal.append("无可用声音")
    if any(s["lr"] is not None and s["lr"] < 0 for s in level["windows"]):
        flags.append("局部声道相消，请单声道试听")
    report = {
        "file": info["file"],
        "resolution": info["upright"],
        "duration": duration,
        "fps": v["avg_frame_rate"],
        "decoded": True,
        "events": anomalies,
        "lufs": level["LUFS"],
        "true_peak_dbtp": tp,
        "mono_change_db": level["fold_db"],
    }
    if a.master:
        wm = probe(a.master)
        if abs(wm["duration"] - duration) > tolerance:
            fatal.append("母带与成片时长不匹配")
        m = offsets(y, read(a.master), 0.25)
        report["master"] = m
        if m["over_5ms_or_reversed"] or (m["median_correlation"] or 0) < 0.92:
            fatal.append("母带与编码后音频不一致")
        if m["weak_seconds"]:
            flags.append("有母带窗口过弱或失配")
    else:
        flags.append("未提供母带，未验证编码后声音一致性")
    if a.source:
        raw = probe(a.source)
        end = min(raw["duration"], a.start + duration)
        if a.start + duration > raw["duration"] + tolerance:
            fatal.append("成片超出原片尾部")
        s = offsets(y, read(a.source, [a.start, end], a.stream), min(1.0, duration * 0.9))
        report["original"] = s
        if s["over_5ms_or_reversed"] or s["weak_seconds"]:
            flags.append("原声存在低相关、反相或偏移窗口。换伴奏时须结合人声和唇形复听")
    else:
        flags.append("未提供原片起点，未核对跳唱")
    report.update(
        status="fail" if fatal else ("review" if flags else "measured"),
        errors=fatal,
        review=flags,
        limitation="只能核对相对于所给音轨的时间连续性。嘴型、本人音色、审美和手机实播需分别核验。",
    )
    return report


def edit_sync(unpitched, tuned, windows):
    """Inspect energy envelopes around pitch edits, not the phase of a held vowel."""
    need(
        unpitched.ndim == tuned.ndim == 2
        and unpitched.shape[1] == tuned.shape[1] == 2
        and abs(len(unpitched) - len(tuned)) <= 1024,
        "包络比较需要同一时轴，最多允许一帧 AAC 尾差",
    )
    n = min(len(unpitched), len(tuned))
    results = []
    for when in windows:
        sec = float(when["time"])
        lo = round(max(sec - 0.65, 0) * RATE)
        hi = min(n, round((sec + 1.65) * RATE))
        step = RATE // 500
        count = (hi - lo) // step
        need(count > 140, "包络窗口不足")

        def envelope(x, lo=lo, count=count, step=step):
            power = np.mean(x[lo : lo + count * step].reshape(count, -1).astype(float) ** 2, axis=1)
            db = 10 * np.log10(signal.convolve(power, np.ones(12) / 12, mode="same").clip(1e-8))
            return db[6:-6]

        x, y = envelope(unpitched), envelope(tuned)
        if min(x.std(), y.std()) < 0.55:
            results.append({"time": sec, "status": "weak"})
            continue
        corr = np.array(
            [np.corrcoef(x[50:-50], y[50 + k : len(y) - 50 + k])[0, 1] for k in range(-50, 51)]
        )
        lag = int(np.argmax(corr)) - 50
        results.append(
            {
                "time": sec,
                "zero_lag_corr": round(float(corr[50]), 4),
                "peak_lag_ms": 2 * lag,
                "status": "consistent" if abs(lag) <= 4 and corr[50] > 0.95 else "review",
            }
        )
    return results
