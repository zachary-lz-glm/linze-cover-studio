"""Studio-grade signal path, using just the two time-locked camera stems."""

import numpy as np
from acoustics import reflected, smooth, volume
from audio_chain import amp, keys, process, scalar
from scipy import ndimage as ndi
from scipy import signal
from studio import RATE, need
from studio_voice import band, energy, ramp


def gain(x, db):
    return x * np.asarray(amp(np.asarray(db, dtype=np.float32)), dtype=np.float32).reshape(-1, 1)


def follow(raw, attack, release):
    # Interpolate a stereo-linked 2 ms control rate, not the audio signal.
    stride = 96
    z = raw[::stride].astype(float)
    a = np.exp(-stride / (RATE * attack))
    b = np.exp(-stride / (RATE * release))
    state = z[0]
    for i, value in enumerate(z):
        w = a if value < state else b
        state = w * state + (1 - w) * value
        z[i] = state
    return np.interp(np.arange(len(raw)), np.arange(len(z)) * stride, z).astype("float32")


def compress(x, threshold, slope, rms, attack, release, limit):
    d = volume(x, rms) - threshold
    above = np.where(d > 2.5, d, np.maximum(d + 2.5, 0) ** 2 / 10)
    rg = follow(-np.clip(above * slope, 0, limit), attack, release)
    return gain(x, rg), rg


def dyn(x, lo, hi, threshold, amt, attack=0.01, release=0.078, rms=0.022):
    v = band(x, lo, hi)
    out, _red = compress(v, threshold, 0.61, rms, attack, release, amt)
    return x + (out - v)


def anchor(x):
    q = volume(x, 0.105)[::480]
    return float(max(np.percentile(q, 82), np.percentile(q, 97) - 10))


def saturation(x, drive=1.16, mix=0.20):
    # Parallel, oversampled harmonics from the recorded vocal, no inserted tone.
    up = signal.resample_poly(x, 2, 1, axis=0)
    sat = (np.tanh(up * drive + 0.065) - np.tanh(0.065)) / drive
    dec = signal.resample_poly(sat, 1, 2, axis=0)[: len(x)]
    return (1 - mix) * x + mix * band(dec, 72, 17400)


def breathing(x):
    # The same inhalation can still have the previous note's F0 in a reverberant room.
    # Require diffuse upper mids, low periodicity and persistence; leave short consonants.
    import parselmouth as pm

    mid = x.mean(1)
    v = signal.resample_poly(mid, 1, 3)
    pitch = pm.Sound(v.astype("float64"), sampling_frequency=16000).to_pitch_ac(
        time_step=0.01, pitch_floor=65, pitch_ceiling=650
    )
    f, t, spec = signal.stft(v, 16000, nperseg=640, noverlap=480)
    strength = np.interp(t, pitch.xs(), pitch.selected_array["strength"])
    s = abs(spec)
    reg = s[(f >= 800) & (f <= 6000)]
    flat = np.exp(np.mean(np.log(np.maximum(reg, 1e-9)), axis=0)) / np.mean(reg, axis=0).clip(1e-9)
    lo = np.sum(s[(f >= 130) & (f <= 960)] ** 2, axis=0)
    upper = np.sum(s[(f >= 1600) & (f <= 5500)] ** 2, axis=0)
    ratio = 10 * np.log10((upper + 1e-12) / (lo + 1e-12))
    raw = (1 - ramp(strength, 0.45, 0.85)) * ramp(flat, 0.36, 0.56) * ramp(ratio, -9, 1)

    # Do not mistake detached, brief high-frequency syllable attacks for inhalations.
    def db(lo, hi):
        return 10 * np.log10(np.sum(s[(f >= lo) & (f <= hi)] ** 2, axis=0) + 1e-12)

    # Protect cymbals and the bright consonant onset, reject low-level separator residue.
    strong = ramp(db(120, 7800), -38, -30)
    fricative = ramp(db(4800, 7900) - db(1500, 4200), -8, 1)
    persistent = ramp(ndi.uniform_filter1d(raw * strong, 18), 0.34, 0.71)
    # A ringing PA can hold F0 through a loud intake. Only count a sustained noisy
    # band between vowels, well above the low-level tail.
    sustained = (
        ramp(flat, 0.48, 0.62) * ramp(ratio, -10, -0.5) * (1 - ramp(strength, 0.61, 0.88)) * strong
    )
    broad = 0.76 * ramp(ndi.uniform_filter1d(sustained, 20), 0.32, 0.53) * sustained
    trace = ndi.gaussian_filter1d(
        ndi.maximum_filter1d(
            np.maximum(persistent * raw * strong, broad) * (1 - 0.69 * fricative), 6
        ),
        2.7,
    )
    return np.interp(np.arange(len(x)) / RATE, t, trace).astype("float32")


def foreground(x, room, air, breath_db):
    basis = anchor(x)
    need(basis > -63, "未检测到可用人声，请先核对分轨")
    # Normalization is reversed at the output. Keep per-phrase levels and the user's rides.
    v = gain(x, -16.5 - basis)
    energy_db = volume(v, 0.090)
    active = ramp(energy_db, -42, -24)
    noise = breathing(v)
    mix = scalar(room.get("room", 0.29), 0, 0.80)
    if mix:
        wet = reflected(v)
        loss = energy_db - volume(wet, 0.115)
        reduction = mix * (0.38 + 0.62 * active) * smooth(np.clip((9 - loss) / 6, 0.13, 1), 0.075)
        v = v + (wet - v) * reduction[:, None].astype(np.float32)
    stereo = scalar(room.get("side", 0.76), 0.3, 1)
    mid = v.mean(1, keepdims=True)
    side = stereo * (0.78 + 0.22 * ramp(-energy_db, 18, 34))
    v = mid + (v - mid) * side[:, None]
    tone = scalar(room.get("presence", 0.74), 0, 1)
    v = process(
        v,
        {
            "highpass_hz": 73,
            "eq": [
                [182, 0.8, 0.86 * tone],
                [329, 1.15, -2.42 * tone],
                [710, 1.84, -1.35 * tone],
                [1160, 0.88, 1.8 * tone],
                [2090, 1.4, -0.84 * tone],
                [2600, 1.7, -0.72 * tone],
                [3660, 0.89, 1.56 * tone],
                [5200, 0.95, 1.72 * tone],
                [11000, 0.57, 4.75 * tone * air],
            ],
        },
    )
    v = dyn(v, 284, 464, -20.2, 1.55, 0.023, 0.108, 0.048)
    v = dyn(v, 635, 882, -24.1, 1.9)
    v = dyn(v, 1720, 2720, -24.8, 2.45, 0.007, 0.068, 0.028)
    v = dyn(v, 4800, 10400, -34, 4.15, 0.002, 0.049, 0.009)
    density = scalar(room.get("density", 0.68), 0, 1)
    syllables = volume(v, 0.076)
    nominal = anchor(v)
    ride = np.clip((nominal - 1.75 - syllables) * 0.44, -2.9, 2.55) * active
    v = gain(v, density * smooth(ride, 0.066) * (1 - noise))
    # Preserve the singer's breath intake with an adjustable dip instead of muting it.
    v = gain(v, -breath_db * noise)
    v, g = compress(v, -19.8, 0.40, 0.056, 0.021, 0.133, 3.35 * density)
    parallel, _ = compress(v, -24.2, 0.69, 0.032, 0.006, 0.125, 6.0)
    v = v + (0.36 * density) * (gain(parallel, 3.9) - v)
    v = saturation(v, mix=0.26 * density)
    v = gain(v, basis - anchor(v) + 0.26)
    return (
        v,
        {
            "breath_dip_db": round(float(np.max(noise) * breath_db), 2),
            "breath_seconds_over_1db": round(
                float(np.mean(noise * breath_db > 1) * len(x) / RATE), 3
            ),
            "comp_loudest_db": round(float(np.min(g)), 2),
            "side_p10_p90": np.round(np.percentile(side, [10, 90]), 2).tolist(),
            "input_anchor": round(basis, 2),
        },
        noise,
    )


def backing(x, lead, room):
    # Low center is stable. Let stereo harmonics breathe outside the vocal and between words.
    if energy(x) < 2e-7:
        return x.copy(), 0.0
    narrow = signal.sosfiltfilt(signal.butter(2, 149, fs=RATE, output="sos"), x, axis=0).astype(
        "float32"
    )
    body = x - narrow
    bass = narrow.mean(1, keepdims=True) + 0.24 * (narrow - narrow.mean(1, keepdims=True))
    bass, _ = compress(bass, anchor(narrow) - 3, 0.34, 0.078, 0.031, 0.176, 2.1)
    body = process(
        body,
        {
            "eq": [
                [229, 1.35, -0.98],
                [815, 1, 0.77],
                [1380, 0.89, 0.82],
                [2430, 1.12, -0.69],
                [3860, 0.83, 1.37],
                [7650, 0.61, 2.40],
            ]
        },
    )
    body = dyn(body, 180, 320, anchor(x) - 6, 1.5, 0.025, 0.138, 0.043)
    body = body + 0.155 * (body - body.mean(1, keepdims=True))
    v = volume(lead, 0.084)
    occupied = ramp(v, anchor(lead) - 24, anchor(lead) - 9)
    clash = band(body.mean(1, keepdims=True), 955, 3900)
    db = scalar(room.get("space", 1.75), 0, 4.5)
    duck = follow(-db * occupied * ramp(volume(clash, 0.085) - v, -30, -9), 0.022, 0.145)
    out = body + gain(clash, duck) - clash + bass
    out = gain(out, np.clip(anchor(x) - anchor(out), -1.45, 1.8))
    return out, round(float(-duck.min()), 2)


def ambience(lead, depth):
    """Diffuse the existing vocal into a short dark return. Duck the return under direct vowels."""
    if not depth:
        return np.zeros_like(lead)
    src = band(lead.mean(1, keepdims=True), 290, 7800)[:, 0]
    t = np.arange(round(RATE * 1.4)) / RATE
    channels = []
    rng = np.random.default_rng(529)
    for side in (0, 1):
        elapsed = np.maximum(0, t - 0.037 - 0.004 * side)
        ir = signal.sosfilt(
            signal.butter(2, [370, 4250], fs=RATE, btype="bandpass", output="sos"),
            rng.normal(size=len(t)),
        )
        ir *= ramp(elapsed, 0.0, 0.02) * np.exp(-6.91 * elapsed / 0.90)
        ir /= max(np.linalg.norm(ir), 1e-9)
        channels.append(signal.oaconvolve(src, ir.astype("float32"))[: len(src)])
    stereo = np.column_stack(channels)
    duck = follow(
        -ramp(volume(lead, 0.079), anchor(lead) - 16, anchor(lead) - 2) * 4.6, 0.022, 0.168
    )
    wet = gain(stereo, duck)
    if energy(wet) < 1e-7:
        return np.zeros_like(lead)
    return wet * (min(5, energy(lead) / energy(wet)) * amp(-22.8) * depth)


def rack(x, bed, settings):
    room = settings.get("room", {})
    keys(room, "room side density presence space")
    amount = scalar(settings.get("breath_db", 4.6), 0, 7)
    air = scalar(settings.get("air", 1.0), 0, 1.5)
    depth = scalar(settings.get("ambience", 0.82), 0, 1.8)
    v, detail, mask = foreground(x, room, air, amount)
    b, duck = backing(bed, v, room)
    r = ambience(v, depth)
    mix = v + r + b
    flat, glue = compress(mix, anchor(mix) - 0.55, 0.21, 0.052, 0.032, 0.143, 1.18)
    stats = {
        "lead": detail,
        "bed_duck_max_db": duck,
        "ambience": depth,
        "bus_max_db": round(float(glue.min()), 2),
    }
    return flat, stats, (gain(v, glue), gain(b, glue), gain(r, glue)), mask
