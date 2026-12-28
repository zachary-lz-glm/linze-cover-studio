"""Conservative parallel restoration. No hard gate, cloned voice or reference input."""

import json
import os
import subprocess

import numpy as np
import runtime as rt
import soundfile as sf
from acoustics import smooth, volume
from audio_chain import amp, scalar
from scipy import ndimage, signal
from studio import RATE, dump, need


def band(x, lower, upper):
    return signal.sosfiltfilt(
        signal.butter(2, (lower, upper), fs=RATE, btype="bandpass", output="sos"), x, axis=0
    ).astype("float32")


def infer(work, roles, mode="restore"):
    env = os.environ.copy()
    env.update(
        OMP_NUM_THREADS="2",
        OPENBLAS_NUM_THREADS="1",
        NUMBA_NUM_THREADS="2",
        NUMBA_CACHE_DIR=str(rt.ROOT / "vocal-cache"),
        PYTHONNOUSERSITE="1",
    )
    child = subprocess.run(
        [
            str(rt.vpython("vocal")),
            "-E",
            "-s",
            "-B",
            str(rt.HERE / "vocal_worker.py"),
            str(work),
            mode,
            *roles,
        ],
        capture_output=True,
        check=False,
        text=True,
        env=env,
        timeout=2400,
    )
    if child.returncode:
        (work / ("inference-" + mode + ".log")).write_text(child.stderr[-3000:], encoding="utf-8")
        raise ValueError("本地人声模型未完整运行，查看工作目录内 inference 日志")
    return json.loads(child.stdout.strip().splitlines()[-1])


def praat(x, t):
    import parselmouth as pm

    y = signal.resample_poly(x.astype(float), 1, 3)
    p = pm.Sound(y, sampling_frequency=16000).to_pitch_ac(
        time_step=0.01, pitch_floor=65, pitch_ceiling=650
    )
    j = np.rint((t - p.xs()[0]) / 0.01).astype(int).clip(0, len(p.xs()) - 1)
    return p.selected_array["frequency"][j]


def cents(a, b):
    return np.abs(1200 * np.log2(np.maximum(a, 0.1) / np.maximum(b, 0.1)))


def ramp(x, lo, hi):
    u = np.clip((x - lo) / (hi - lo), 0, 1)
    return u * u * (3 - 2 * u)


def energy(x):
    return np.sqrt(np.mean(x.astype("float64") ** 2) + 1e-14)


def guard_grid(a, b, pa, pb):
    valid = (a > 65) & (pa > 65) & (a < 650)
    trusted = valid & (cents(a, pa) < 65)
    lost = (~valid) | (b < 65) | (pb < 65)
    moved = (cents(a, b) > 68) & (cents(pa, pb) > 60)
    # Two independent estimates can agree on a smaller inflection before a big leap.
    same_way = ((a - b) * (pa - pb) > 0) & (cents(a, b) > 30) & (cents(pa, pb) > 30)
    drift = ndimage.uniform_filter1d(same_way.astype(float), 3) > 0.65
    moved |= drift
    fast = cents(np.roll(a, 2), np.roll(a, -2)) > 95
    fast[:2] = fast[-2:] = True
    risk = ndimage.maximum_filter1d((moved | lost | ~trusted).astype(float), 7)
    transition = ndimage.maximum_filter1d(fast.astype(float), 5)
    weight = (1 - 0.96 * risk) * (1 - 0.74 * transition) * valid
    return np.clip(ndimage.gaussian_filter1d(weight, 2.8), 0, 1), trusted, risk


def restore(x, work, role, amount):
    """Only use the neural mid where it agrees with the recorded vowel. Sides are never generated."""
    mid = x.mean(1)
    with np.load(work / (role + "-pitch.npz")) as data:
        h = data["fcpe"]
        rh = data["restored_fcpe"]
    wet, sr = sf.read(work / (role + "-srs.wav"), dtype="float32")
    need(sr == RATE and wet.shape == mid.shape and np.isfinite(wet).all(), "修复轨时钟有误")
    t = np.arange(len(h)) / 100
    ix = np.minimum((t * RATE).round().astype(int), len(mid) - 1)
    pa = praat(mid, t)
    pb = praat(wet, t)
    w, trust, _risk = guard_grid(h, rh, pa, pb)
    lv = volume(x, 0.08)
    anchor = np.percentile(lv[::480], 82)
    active = ramp(lv[ix], anchor - 26, anchor - 11)
    voiced = trust & (active > 0.25)
    if voiced.sum() < 24:
        return x.copy(), {"mode": "bypass", "reason": "未找到稳定独唱信号"}
    vu = volume(wet[:, None], 0.08)
    gain = np.median(lv[ix[voiced]] - vu[ix[voiced]])
    if abs(gain) > 15:
        return x.copy(), {"mode": "bypass", "reason": "修复轨音量偏移过大"}
    wet = wet * amp(gain)
    vu = vu + gain
    # Restore syllable dynamics. Reject a wet-only syllable or an implausibly weak one.
    diff = lv[ix] - vu[ix]
    w *= active * (1 - ramp(abs(diff), 4, 10))
    fine = ndimage.gaussian_filter1d(np.clip(diff, -3, 3), 5.5)
    # Protect sibilants, aspirations and side-dominant crowd sounds.
    sibilant = volume(band(x, 4400, 11500), 0.032)[ix] - lv[ix]
    w *= 1 - 0.90 * ramp(sibilant, -16, -4)
    lateral = volume((x - mid[:, None]), 0.07)[ix] - lv[ix]
    w *= 1 - ramp(lateral, -9, -2)
    # Avoid combing during parallel blend. Lower the treatment if the two mids diverge in phase.
    power = smooth(mid**2, 0.055)[ix] * smooth(wet**2, 0.055)[ix]
    corr = np.clip(smooth(mid * wet, 0.055)[ix] / np.sqrt(np.maximum(power, 1e-15)), -1, 1)
    w *= ramp(corr, -0.38, 0.32)
    w = amount * ndimage.gaussian_filter1d(w, 1.5)
    g = np.interp(np.arange(len(x)), ix, w).astype("float32")
    wet *= amp(np.interp(np.arange(len(x)), ix, fine)).astype("float32")
    y = mid + g * (wet - mid)
    # Smooth level correction is strictly proportional to the intervention.
    loss = (volume(mid[:, None], 0.09) - volume(y[:, None], 0.09))[ix]
    correction = np.clip(ndimage.gaussian_filter1d(loss, 4), -1.6, 2.2) * ramp(w, 0, 0.28)
    y *= amp(np.interp(np.arange(len(x)), ix, correction)).astype("float32")
    out = x + (y - mid)[:, None]
    np.savez(work / (role + "-decision.npz"), time=t, weight=w, confidence=trust, fcpe=h, praat=pa)
    need(np.isfinite(out).all(), "修复结果非有限值")
    return out.astype("float32"), {
        "mode": "parallel",
        "strength": amount,
        "stable_seconds": round(voiced.sum() * 0.01, 2),
        "protected_seconds": round(float(np.sum(voiced & (w < 0.12))) / 100, 2),
        "weight_p10_p50_p90": np.round(np.percentile(w[voiced], [10, 50, 90]), 3).tolist(),
        "center_change_db": round(float(20 * np.log10(energy(y - mid) / energy(mid))), 2),
        "side_max_difference": float(np.max(abs((out[:, 0] - out[:, 1]) - (x[:, 0] - x[:, 1])))),
    }


def prepare(vocals, work, options):
    amount = scalar(options.get("restoration", 0.60), 0, 0.78)
    warnings = []
    if amount == 0:
        return vocals, {"mode": "off", "warnings": []}
    if not rt.vpython("vocal").is_file():
        return vocals, {"mode": "dsp", "warnings": ["未安装本地修复模型，仅走分轨动态精修"]}
    work.mkdir(mode=0o700)
    for key, x in vocals.items():
        sf.write(work / (key + ".wav"), x, RATE, subtype="FLOAT")
    try:
        receipt = infer(work, list(vocals))
        out = {}
        stats = {}
        for role, x in vocals.items():
            out[role], stats[role] = restore(x, work, role, amount)
            if stats[role]["mode"] == "bypass":
                warnings.append(stats[role]["reason"])
        record = {"mode": "studio", "input": receipt, "voices": stats, "warnings": warnings}
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        if options.get("require_models"):
            raise
        out = vocals
        record = {"mode": "dsp", "warnings": ["已回到未重建的本人声轨 " + str(e)]}
    (work / "restoration.json").write_text(dump(record), encoding="utf-8")
    return out, record
