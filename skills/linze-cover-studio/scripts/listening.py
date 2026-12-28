"""Diagnostics work on supplied recordings. No chord lookup or assumed song key."""

import numpy as np
import pyloudnorm as pyln
import runtime as rt
import soundfile as sf
from scipy import ndimage, signal
from scipy import stats as st
from studio import BASE, MODEL, RATE, call, need, newdir, probe, read


def stats(x):
    def db(ratio):
        return round(float(10 * np.log10(max(1e-14, ratio))), 2)

    def level(block):
        power = np.mean(np.square(block, dtype=np.float64))
        if power < 1e-13:
            return {"rms_dbfs": None, "lr": None, "fold_db": None}
        mid = np.mean(block, axis=1)
        corr = np.corrcoef(block.T)[0, 1] if min(block.std(axis=0)) > 1e-7 else None
        return {
            "rms_dbfs": db(power),
            "lr": None if corr is None else round(float(corr), 3),
            "fold_db": db(np.mean(mid.astype("float64") ** 2) / power),
        }

    lu = pyln.Meter(RATE).integrated_loudness(x) if len(x) >= RATE * 0.4 else None
    groups = [
        dict(start=round(k / RATE, 3), **level(x[k : k + 5 * RATE]))
        for k in range(0, len(x), 5 * RATE)
    ]
    return dict(
        duration=round(len(x) / RATE, 5),
        sample_peak_dbfs=db(np.max(abs(x)) ** 2),
        LUFS=round(float(lu), 2) if lu is not None and np.isfinite(lu) else None,
        **level(x),
        windows=groups,
        note="时间相对选区。折叠为左右均值，静音记空值。负相关或局部能量变化大时，分频、分段复听后再调。",
    )


def pitched(x, floor, ceiling):
    import parselmouth as pm

    need(35 <= floor < ceiling < 2500, "请指定可信的单人声频率范围")
    p = pm.Sound(x.astype("float64"), sampling_frequency=RATE).to_pitch_ac(
        time_step=0.005, pitch_floor=floor, pitch_ceiling=ceiling
    )
    return p.xs(), p.selected_array["frequency"], p.selected_array["strength"]


def pitch_conflicts(t, hz, independent_t, estimate):
    """Only flag inconsistent estimates. No target score and no pitch assignment."""
    idx = independent_t.searchsorted(t)
    left = (idx - 1).clip(0, len(independent_t) - 1)
    right = idx.clip(0, len(independent_t) - 1)
    near = np.where(abs(independent_t[left] - t) <= abs(independent_t[right] - t), left, right)
    alt = estimate[near]
    valid = (abs(t - independent_t[near]) < 0.004) & (hz > 0) & (alt > 0)
    distance = np.zeros_like(t, dtype=float)
    distance[valid] = abs(1200 * np.log2(hz[valid] / alt[valid]))
    conflict = (distance > 65) & valid
    areas = []
    edges = np.diff(np.r_[False, conflict, False].astype(int))
    for start, end in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        if end - start < 3:
            continue
        delta = distance[start:end]
        areas.append(
            {
                "from": round(float(t[start]), 4),
                "to": round(float(t[end - 1]), 4),
                "possible_octave": bool(np.any(np.abs(delta - 1200) < 80)),
                "median_disagreement_cents": round(float(np.median(delta)), 1),
            }
        )
    return areas


def octave_edges(ts, hz):
    # Two estimators can lock on to the same subharmonic. Check temporal jumps as well.
    ok = (hz[1:] > 0) & (hz[:-1] > 0)
    diff = np.abs(np.diff(1200 * np.log2(hz.clip(min=1))))
    return [round(float(ts[k + 1]), 4) for k in np.flatnonzero(ok & (abs(diff - 1200) < 95))]


def harmonics_at(x, t):
    center = round(t * RATE)
    frame = x[max(0, center - 1800) : center + 1800]
    if len(frame) < 1024:
        return []
    mag = np.abs(np.fft.rfft(frame * np.hanning(len(frame)), n=RATE))
    peaks = signal.find_peaks(mag[70:2700], distance=38)[0] + 70
    if not len(peaks):
        return []
    strongest = peaks[np.argsort(mag[peaks])[-8:]]
    return sorted(int(p) for p in strongest if mag[p] >= mag[strongest[-1]] * 0.10)


def observe(x, lo, hi):
    t, hz, conf = pitched(x, lo, hi)
    import parselmouth as pm

    cc = pm.Sound(x.astype("float64"), sampling_frequency=RATE).to_pitch_cc(
        time_step=0.005, pitch_floor=lo, pitch_ceiling=hi
    )
    alerts = pitch_conflicts(t, hz, cc.xs(), cc.selected_array["frequency"])
    leaps = octave_edges(t, hz)
    evidence = [
        {
            "t": j,
            "peaks_hz_before": harmonics_at(x, j - 0.055),
            "peaks_hz_after": harmonics_at(x, j + 0.055),
        }
        for j in leaps[:20]
    ]
    good = (hz > 0) & (conf > 0.50)
    changes = np.r_[True, np.abs(np.diff(1200 * np.log2(hz.clip(min=1)))) > 85] | (~good)
    # These are review windows only. Natural scoops or vibrato may cross a semitone.
    rows = []
    for run in np.split(np.arange(len(t)), np.flatnonzero(changes)[1:]):
        run = run[good[run]]
        if len(run) < 23:
            continue
        mid = float(np.median(hz[run]))
        c = 1200 * np.log2(hz[run] / mid)
        rows.append(
            {
                "start": round(t[run[0]], 3),
                "end": round(t[run[-1]], 3),
                "median_hz": round(mid, 2),
                "span_cents": round(float(np.percentile(c, 90) - np.percentile(c, 10)), 1),
                "strength": round(float(np.median(conf[run])), 2),
            }
        )
    return {
        "relative_to_range": True,
        "ac_cc_conflicts": alerts,
        "octave_edges_s": leaps,
        "spectral_checks_first_20": evidence,
        "check": "两种 Praat 估计只用于标出分歧。即使没有分歧，也要查谐波间距与实听，尤其防止两者一起误判八度。",
        "voiced_fraction": round(float(good.mean()), 3),
        "windows": rows,
        "note": "未判定目标音或走调。强度只代表周期性，混响、和声和重叠词需人工听审。",
    }


def features(x):
    # Short-time changes are more robust to a venue's EQ than raw waveforms.
    _f, _, z = signal.stft(x, fs=8000, nperseg=960, noverlap=880, nfft=1024)
    edges = np.unique(np.rint(np.geomspace(8, 455, 83)).astype(int))
    a = np.log(1e-5 + np.add.reduceat(abs(z), edges, axis=0)[:-1])
    a = signal.lfilter([1.0, -1], [1, -0.88], a, axis=1)
    a[:, :14] = 0.0
    a -= a.mean(axis=1, keepdims=True)
    a /= a.std(axis=1, keepdims=True) + 0.1
    return a.astype("float32")


def alignment(x, y, origin=0.0):
    need(len(x) >= 8 * 8000 and len(y) >= 8 * 8000, "对齐需要至少 8 秒可比乐段")
    a, b = features(x), features(y)
    size = min(570, min(a.shape[1], b.shape[1]) // 4)
    energies = np.r_[0, np.cumsum(np.sum(b * b, axis=0, dtype="float64"))]
    norm = np.sqrt((energies[size:] - energies[:-size]).clip(min=1e-10))
    points = []
    count = min(19, max(5, a.shape[1] // size))
    for i in np.linspace(20, a.shape[1] - size - 20, count).astype(int):
        block = a[:, i : i + size]
        if np.std(block) < 0.08:
            continue
        scores = signal.fftconvolve(b, block[:, ::-1], mode="valid", axes=1).sum(0) / (
            norm * np.linalg.norm(block)
        )
        j = int(np.argmax(scores))
        peak = float(scores[j])
        scores[max(0, j - 100) : j + 101] = -np.inf
        second = max(0.0, float(scores.max()))
        points.append([(i + size / 2) / 100 + origin, (j + size / 2) / 100, peak, peak - second])
    pts = np.array(points)
    report = {
        "status": "review",
        "note": "粗定位，未判定人声残留或调性，不能直接叠放。低支持度时核对版本、前奏或重复副歌。",
        "tested": len(pts),
    }
    if len(pts) < 3:
        return report
    t, u, p, m = pts.T
    strong = (p >= 0.075) & (m >= 0.016)
    report["anchors"] = [[round(float(x), 4) for x in r] for r in pts]
    report["columns"] = ["现场原片秒", "伴奏文件秒", "特征相似度", "领先次佳差值"]
    if strong.sum() < 3:
        return report
    # Reject apparently good matches on a repeated chorus by voting across time.
    indices = np.flatnonzero(strong)
    candidates = []
    for i in indices:
        for j in indices[indices > i]:
            slope = (u[j] - u[i]) / (t[j] - t[i])
            if not 0.98 < slope < 1.02:
                continue
            mask = (np.abs(u - (u[i] + slope * (t - t[i]))) <= 0.065) & strong
            candidates.append((int(mask.sum()), float(m[mask].sum()), mask))
    if not candidates:
        return report
    mask = max(candidates, key=lambda r: r[:2])[-1]
    if mask.sum() < 3:
        return report
    slope, offset, *_ = st.theilslopes(u[mask], t[mask])
    residual = abs(u - (slope * t + offset))
    support = float(np.ptp(t[mask]) / (len(x) / 8000))
    report.update(
        scale=round(float(slope), 7),
        offset=round(float(offset), 4),
        inliers=int(mask.sum()),
        span_fraction=round(support, 3),
        p90_error_ms=round(float(1000 * np.percentile(residual[mask], 90)), 1),
        unreliable_times_s=t[~mask].round(4).tolist(),
        formula="伴奏秒 = scale × 原片秒 + offset",
    )
    if mask.sum() >= max(4, 0.50 * len(pts)) and support > 0.52 and report["p90_error_ms"] < 40:
        report["status"] = "coarse_match"
    return report


def refine_times(x, y, origin, points):
    # Whiten only for delay estimation. Do not apply the filter to render audio.
    def white(segment):
        sp = np.fft.rfft(segment * signal.windows.tukey(len(segment), alpha=0.15))
        freq = np.fft.rfftfreq(len(segment), 1 / RATE)
        envelope = ndimage.uniform_filter1d(np.abs(sp), size=97)
        return (sp / (envelope + 0.001 * envelope.max() + 1e-12)) * ((freq > 220) & (freq < 9500))

    rows = []
    radius = int(RATE * 1.25)
    lag = int(RATE * 0.065)
    for t, u, _, _ in points:
        center = round((t - origin) * RATE)
        ref = round(u * RATE)
        if min(center, ref) < radius or center + radius > len(x) or ref + radius > len(y):
            continue
        a = white(x[center - radius : center + radius])
        b = white(y[ref - radius : ref + radius])
        cc = np.fft.irfft(a * b.conj())
        cross = np.concatenate((cc[-lag:], cc[: lag + 1]))
        k = int(np.argmax(np.abs(cross)))
        strength = float(abs(cross[k]) / (cross.std() + 1e-10))
        rows.append(
            {
                "source_s": t,
                "backing_s": round(u - (k - lag) / RATE, 6),
                "delta_ms": round(1000 * (lag - k) / RATE, 2),
                "score": round(strength, 1),
                "polarity": int(np.sign(cross[k])),
            }
        )
    return rows


def analyze(a):
    start = a.span[0] if a.span else 0
    if a.action == "align":
        # Avoid folding a phase-compromised stereo field before matching.
        def one(z):
            return z[:, int(np.argmax(np.mean(z * z, axis=0)))]

        x = one(read(a.source, a.span, a.stream, 8000))
        y = one(read(a.backing, rate=8000))
        result = alignment(x, y, start)
        result.update(
            clock="相对于两文件解码内容的起点，非容器 PTS。原片秒未扣掉选区起点",
            decoded_backing_s=round(len(y) / 8000, 6),
            decoded_selection_s=round(len(x) / 8000, 6),
            backing_audio_pts_s=probe(a.backing)["audio"][0].get("start_time"),
        )
        if a.fine and result["status"] == "coarse_match":
            accepted = [r for r in result["anchors"] if r[0] not in result["unreliable_times_s"]]
            result["transients"] = refine_times(
                one(read(a.source, a.span, a.stream)), one(read(a.backing)), start, accepted
            )
            result["fine_note"] = (
                "逐窗相对白化峰分数，越强越突出。低分、突跳、正负翻转或频段不一致时不作为控制点，需实听。"
            )
        return result
    x = read(a.source, a.span, a.stream)
    if a.action == "pitch":
        return observe(x.mean(axis=1), a.floor, a.ceiling)
    dep = rt.vpython("separation")
    need(
        dep.is_file() and rt.verified(MODEL / rt.VOICE, rt.VOICE),
        "分离环境或权重缺失或校验失败。请重跑安装入口，期间可用独立轨或原混",
    )
    d = newdir(a.out)
    sf.write(d / "source.wav", x, RATE, subtype="FLOAT")
    raw = call([dep, "-B", BASE / "separate.py", d, MODEL])
    return {
        "folder": str(d),
        "origin_seconds": start,
        "frames": len(x),
        "model": raw.decode().strip(),
        "note": "vocals 包括可能的和声、其他人和漏音。bed 为相减残差。两者等增益相加应还原原片选区。",
    }
