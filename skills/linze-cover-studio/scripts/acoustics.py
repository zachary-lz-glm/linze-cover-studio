"""Stereo-locked vowel edits and restrained room control for a foreground vocal stem."""

import numpy as np
from scipy import signal
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d, uniform_filter1d

from audio_chain import amp, keys, process, scalar
from bundled import activate
from studio import RATE, need


def linked(block, pitch_t, pitch, strength, a, b, curve, origin):
    """Resample both channels at identical phase instants. Never collapse the side signal."""
    valid = (pitch > 0) & (strength > 0.56)
    inside = (pitch_t > a) & (pitch_t < b)
    need(inside.any() and np.mean(valid[inside]) >= 0.76, "双声道校音缺少连续的单声线")
    good = pitch_t[valid & inside]
    need(np.diff(np.r_[a, good, b]).max() < 0.060, "稳定音中断，缩短校音区间")
    timeline = origin + np.arange(len(block)) / RATE
    hz = gaussian_filter1d(np.interp(timeline, pitch_t[valid], pitch[valid]), 0.006 * RATE)
    phase = np.cumsum(hz / RATE)
    cents = curve(timeline.clip(a, b))
    delta = np.cumsum(np.expm1(cents * np.log(2) / 1200) * hz / RATE)
    # Whole cycles at both boundaries avoid a hard switch or combing with the original.
    cycles = round(delta[-1])
    need(
        cycles and 0.62 < cycles / delta[-1] < 1.36, "区间过短或双向抵消，不能无缝交接，请重新圈定"
    )
    delta *= cycles / delta[-1]
    step = np.rint(delta)
    splice = np.flatnonzero(np.diff(step))
    spline = CubicSpline(phase, block, axis=0)
    output = spline((phase + delta - step).clip(phase[0], phase[-1]))
    prev = a
    for k in splice:
        lo, hi = np.searchsorted(phase, [phase[k] - 1.4, phase[k] + 1.4])
        need(
            lo < hi < len(phase) and timeline[lo] > prev and timeline[hi] < b,
            "校音接缝太靠近边缘或彼此重叠，保留原声",
        )
        prev = timeline[hi]
        weight = np.sin(np.linspace(0, np.pi / 2, hi - lo))[:, None] ** 2
        p = phase[lo:hi] + delta[lo:hi]
        output[lo:hi] = spline(p - step[k]) * (1 - weight) + spline(p - step[k + 1]) * weight
    output[(timeline <= a) | (timeline >= b)] = block[(timeline <= a) | (timeline >= b)]
    need(np.isfinite(output).all(), "校音在边界处不稳定")
    return output.astype("float32")


def reflected(x):
    """Short delay WPE, with context around each block; return wet audio, not the residual."""
    activate()
    from nara_wpe.wpe import wpe

    # An almost identical pair gives singular WPE normal equations.
    mono = np.std(x[:, 0] - x[:, 1]) < 0.015 * max(float(x.std()), 1e-7)
    y = x.mean(axis=1, keepdims=True) if mono else x
    amount = np.zeros_like(y)
    weights = np.zeros(len(y))
    for start in range(0, len(y), RATE * 8):
        a = max(0, start - RATE)
        b = min(start + 9 * RATE, len(y))
        s = y[a:b].T
        if len(s[0]) < RATE // 2 or s.std() < 1e-6:
            continue
        f, _, stft = signal.stft(s, RATE, nperseg=2048, noverlap=1536)
        mask = (f > 90) & (f < 8200)
        v = stft[:, mask].swapaxes(0, 1).astype(np.complex128)
        wet = wpe(v, taps=5, delay=3, iterations=2, psd_context=1)
        need(np.isfinite(wet).all(), "空间估计不稳定，先绕过去混响")
        # Smooth band edges, no hard noise gate, no extra invented room.
        band = np.clip(np.minimum((f[mask] - 90) / 130, (8200 - f[mask]) / 1700), 0, 1)
        stft[:, mask] += ((wet - v) * band[:, None, None]).swapaxes(0, 1)
        out = signal.istft(stft, RATE, nperseg=2048, noverlap=1536)[1].T[: b - a]
        w = np.ones(b - a)
        if a:
            w[:RATE] = np.linspace(0, 1, RATE)
        if b != len(y):
            w[-RATE:] = np.linspace(1, 0, RATE)
        weights[a:b] += w
        amount[a:b] += out * w[:, None]
    repaired = amount / np.maximum(weights[:, None], 1e-7)
    repaired[weights == 0] = y[weights == 0]
    return (x + repaired - y).astype("float32")


def smooth(x, sec):
    return uniform_filter1d(x, max(1, round(sec * RATE)), mode="nearest")


def volume(x, sec):
    return 10 * np.log10(smooth(np.mean(x.astype("float64") ** 2, axis=1), sec).clip(1e-10))


def focus(vocal, bed, settings):
    """Parallel late-reflection control, voice riding and speech-band masking relief."""
    keys(settings, "room side density presence space")
    room = scalar(settings.get("room", 0.30), 0, 0.80)
    side = scalar(settings.get("side", 0.68), 0.3, 1)
    density = scalar(settings.get("density", 0.52), 0, 1)
    presence = scalar(settings.get("presence", 0.65), 0, 1)
    space = scalar(settings.get("space", 1.6), 0, 4.5)
    lv = volume(vocal, 0.12)
    anchor = np.percentile(lv[::480], 82)
    need(anchor > -62, "缺乏足够的前景人声")
    active = smooth(np.clip((lv - anchor + 25) / 14, 0, 1), 0.085)
    voice = vocal.copy()
    if room:
        wet = reflected(voice)
        # A sustained vowel can look predictable. Cap attenuation and preserve decays.
        loss = lv - volume(wet, 0.12)
        mix = room * (0.4 + 0.6 * active) * smooth(np.clip((10 - loss) / 6, 0.18, 1), 0.08)
        voice += (wet - voice) * mix[:, None]
    mid = voice.mean(axis=1, keepdims=True)
    voice = mid + side * (voice - mid)
    # Relative thresholds keep the chain independent of the source recording gain.
    v = volume(voice, 0.12)
    basis = float(np.percentile(v[::480], 82))
    ride = np.clip((basis - v - 1) * density * 0.6, -3.8, 2.75) * active
    detail = np.clip((volume(voice, 0.025) - volume(voice, 0.35)) * 0.5, -2.1, 1.3)
    correction = smooth(ride, 0.070) + smooth(detail, 0.028) * density
    clarified = process(
        voice,
        {
            "highpass_hz": 65,
            "eq": [
                [174, 0.85, 1.25 * presence],
                [345, 1.1, -2.4 * presence],
                [880, 1.3, -0.7 * presence],
                [1570, 0.94, 1.65 * presence],
                [4170, 1.05, 1.55 * presence],
                [10000, 0.63, 3.45 * presence],
            ],
            "dynamic_bands": [
                [2180, 3700, np.clip(basis - 10, -76, -2), 2.65 * presence],
                [5550, 10200, np.clip(basis - 20, -76, -2), 4.1 * presence],
            ],
        },
    )
    clarified *= amp(correction)[:, None]
    # Preserve median phrase level. Redistribute the room without winning by loudness.
    trim = np.clip(anchor - np.percentile(volume(clarified, 0.12)[::480], 82), -3, 4)
    clarified *= amp(trim)
    mask = signal.butter(2, [1000, 4200], fs=RATE, btype="bandpass", output="sos")
    band = signal.sosfiltfilt(mask, bed, axis=0)
    collision = np.clip((volume(band, 0.1) - lv + 26) / 15, 0, 1) * active
    duck_db = smooth(collision, 0.15) * space
    back = bed + band * (amp(-duck_db) - 1)[:, None]
    return (
        clarified.astype("float32"),
        back.astype("float32"),
        {
            "mix": {
                "room": room,
                "side": side,
                "density": density,
                "presence": presence,
                "space": space,
            },
            "gain_p10_p90_db": np.round(np.percentile(correction, [10, 90]), 2).tolist(),
            "max_bed_duck_db": round(float(np.max(duck_db)), 2),
            "voice_trim_db": round(float(trim), 2),
        },
    )
