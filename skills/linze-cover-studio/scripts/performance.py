"""Audio analysis worker. Return timing/energy evidence, never a pitch score or a guide track."""

import numpy as np
from scipy.ndimage import gaussian_filter1d, uniform_filter1d

from studio import need, read

SR = 16000
HOP = 800  # 50 ms for coarse matching, 10 ms for frame reports


def features(audio):
    import librosa

    y = audio.astype(np.float32)
    magnitude = np.abs(librosa.stft(y, n_fft=2048, hop_length=HOP, win_length=1600))
    mag = np.log1p(magnitude * 10)
    # Whiten the timbre of each recording separately before comparing pitch-class energy.
    mag = np.maximum(0, mag - 0.75 * uniform_filter1d(mag, 21, axis=0))
    bank = librosa.filters.chroma(sr=SR, n_fft=2048, tuning=0, n_chroma=12)
    chroma = bank @ mag**2
    chroma = gaussian_filter1d(chroma, 1.1, axis=1)
    chroma = np.maximum(chroma - np.mean(chroma, axis=1, keepdims=True) * 0.3, 0)
    chroma /= np.maximum(np.linalg.norm(chroma, axis=0, keepdims=True), 1e-6)
    # Context helps distinguish two occurrences of a refrain.
    pad = np.pad(chroma, ((0, 0), (8, 8)), mode="edge")
    stacked = np.vstack([pad[:, k : k + chroma.shape[1]] for k in (0, 4, 8, 12, 16)])
    return np.ascontiguousarray(stacked.T / np.sqrt(5), dtype=np.float32)


def envelope(x):
    m = np.pad(x, 320, mode="constant")
    sq = np.r_[0.0, np.cumsum(m.astype(float) ** 2)]
    return 10 * np.log10(np.maximum((sq[640::160] - sq[: len(sq) - 640 : 160]) / 640, 1e-10))


def match(x, y, start, lo, keep=None):
    from librosa.sequence import dtw

    live, ref = features(x), features(y)
    need(len(live) <= 1.9 * len(ref), "参考段太短，请缩短现场选区")
    sims = np.clip(live @ ref.T, 0, 1)
    need(float(np.std(sims)) > 0.025, "特征不足，无法判断匹配")
    # Limit path slope and discourage wandering in quiet/repeated passages.
    cost_grid, path = dtw(
        C=np.minimum(1.0 - sims, 0.4),
        subseq=True,
        step_sizes_sigma=np.array([[1, 1], [1, 2], [2, 1]]),
        weights_add=np.array([0.0, 0.25, 0.25]),
        weights_mul=np.array([1.0, 1.0, 2.0]),
    )
    del cost_grid
    i, j = path[::-1].T
    need(i[0] == 0 and i[-1] == len(live) - 1 and j.max() < len(ref), "对齐覆盖不足")
    frame = np.arange(len(live))
    index = np.interp(frame, i, j)
    local_sim = uniform_filter1d(sims[frame, index.round().astype(int)], 9, mode="nearest")
    # Local support includes the neighborhood and checks for plausible alternative repeats.
    around = uniform_filter1d(sims, 13, axis=0, mode="nearest")
    for t, k in enumerate(index.round().astype(int)):
        around[t, max(0, k - 60) : k + 61] = 0
    other = np.max(around, axis=1)
    slope = np.gradient(gaussian_filter1d(index, 5))
    danger = (local_sim < 0.54) | (slope < 0.76) | (slope > 1.31) | (other > local_sim + 0.03)
    a, b = envelope(x), envelope(y)
    q = np.arange(len(a)) / 5
    mapped = np.interp(q, frame, index) * 5
    times = start + q * 0.05
    target = lo + mapped * 0.01
    energy = np.interp(mapped, np.arange(len(b)), b)
    risk = danger[q.round().astype(int).clip(max=len(frame) - 1)] | (a < -53) | (energy < -53)
    confidence = np.interp(q, frame, local_sim)
    if keep:
        selected = (times >= keep[0] - 1e-7) & (times < keep[1] - 1e-7)
        times, target, a, energy, confidence, risk = [
            item[selected] for item in (times, target, a, energy, confidence, risk)
        ]
        need(len(times), "现场无可比范围")
    stretch = (target[-1] - target[0]) / (times[-1] - times[0])
    if not 0.77 < stretch < 1.3:
        risk[:] = True
    rows = [
        [round(t, 4), round(r, 4), round(u, 2), round(v, 2), round(c, 3), int(flag)]
        for t, r, u, v, c, flag in zip(times, target, a, energy, confidence, risk)
    ]
    spans = []
    for k in range(0, len(times), 300):
        h = min(len(times) - 1, k + 299)
        section = slice(k, h + 1)
        spans.append(
            {
                "live": [round(times[k], 3), round(times[h], 3)],
                "reference_estimate": [round(target[k], 3), round(target[h], 3)],
                "review_fraction": round(float(np.mean(risk[section])), 3),
            }
        )
    return {
        "status": "review",
        "relative_duration": round(float(stretch), 4),
        "frame_count": len(rows),
        "frame_hop_ms": 10,
        "window_ms": 40,
        "match_hop_ms": 50,
        "review_fraction": round(float(risk.mean()), 3),
        "windows": spans,
        "frames": rows,
        "note": "逐帧移动能量与分段匹配，时码从各自解码起点计。10 ms 是报告步长，非对齐精度。1 标记弱证据，0 仍需同字复听。不可据此变速、仿唱或混入参考。",
    }


def compare_performance(req):
    context = req.get("context", req["span"])
    live = read(req["source"], context, rate=SR, channels=1).reshape(-1)
    ref = read(req["reference"], req["ref_range"], rate=SR, channels=1).reshape(-1)
    need(min(len(live), len(ref)) >= SR, "缺少有效音频")
    return match(live, ref, context[0], req["ref_range"][0], req["span"])
