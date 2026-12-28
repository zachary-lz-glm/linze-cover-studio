"""Select a renderer per reviewed vowel. Keep camera time, stereo and non-target samples."""

import itertools
import subprocess

import numpy as np
import opentune
import soundfile as sf
from audio_chain import correct
from listening import pitched
from phase import aligned
from scipy import signal
from scipy.interpolate import PchipInterpolator
from studio import RATE, dump, need
from voicekit import APP, STRETCH, inventory


def target(m, sec):
    pairs = np.array([[m["start"], 0], *m["curve"], [m["end"], 0]])
    t = np.clip(sec, m["start"], m["end"])
    if m.get("shape") == "pchip":
        return PchipInterpolator(*pairs.T)(t)
    return np.interp(t, *pairs.T)


def stretch(x, moves):
    inventory(groups={"stretch", "signalsmith-linear"})
    y = x.copy()
    for m in moves:
        start, end = m["start"], m["end"]
        i, j = round(start * RATE), round(end * RATE)
        a = max(0, i - round(0.48 * RATE))
        z = min(len(x), j + round(0.48 * RATE))
        need(z - a <= RATE * 24, "Signalsmith 一次只接收局部元音")
        t = np.arange(a, z) / RATE
        inp = np.vstack([x[a:z].T, target(m, t)]).astype("<f4")
        call = subprocess.run(
            [str(STRETCH), "preserve"],
            input=(z - a).to_bytes(4, "little") + inp.tobytes(),
            capture_output=True,
            check=False,
            timeout=30,
        )
        need(call.returncode == 0 and len(call.stdout) == 8 * (z - a), "Signalsmith 未完整输出")
        wet = np.frombuffer(call.stdout, dtype="<f4").reshape(2, -1).T
        need(np.isfinite(wet).all(), "无效处理结果")
        g = np.sin(np.clip(np.minimum(t - start, end - t) / 0.040, 0, 1) * np.pi / 2) ** 2
        y[i:j] += g[i - a : j - a, None] * (wet[i - a : j - a] - x[i:j])
    return y


def inspect(x, y, m):
    """Report distances to the *requested edit*, not to any artist or equal-tempered grid."""
    i, j = [round(m[k] * RATE) for k in ("start", "end")]
    left = max(0, i - int(0.11 * RATE))
    right = min(len(x), j + int(0.11 * RATE))
    f0, f1 = m.get("floor", 75), m.get("ceiling", 750)
    t, a, va = pitched(x[left:right].mean(1), f0, f1)
    _, b, vb = pitched(y[left:right].mean(1), f0, f1)
    t = t + left / RATE
    active = (t > m["start"] + 0.025) & (t < m["end"] - 0.025)
    voiced = (a > 0) & (b > 0) & (va > 0.44) & (vb > 0.44) & active
    if voiced.sum() < max(6, active.sum() * 0.66):
        return {"ok": False, "why": "共同稳定基频不足"}
    delta = 1200 * np.log2(b[voiced] / a[voiced])
    wanted = target(m, t[voiced])
    median = float(np.median(delta))
    error = abs(delta - wanted)

    def spread(z):
        return float(1200 * np.log2(np.percentile(z, 90) / np.percentile(z, 10)))

    old, new = spread(a[voiced]), spread(b[voiced])

    def color(z):
        f, p = signal.welch(z[i:j].mean(1), RATE, nperseg=min(j - i, 2048))
        bands = [100, 350, 700, 1200, 1900, 2700, 3700, 5200, 7500, 11500]
        energy = np.array([p[(f >= lo) & (f < hi)].sum() for lo, hi in itertools.pairwise(bands)])
        return 10 * np.log10(energy.clip(1e-13))

    d = color(y) - color(x)
    tint = float(np.median(abs(d - np.median(d))))
    err = float(np.median(error))
    p90 = float(np.percentile(error, 90))
    issues = []
    if (
        np.sign(median) != np.sign(np.median(wanted))
        or err > max(10, np.median(abs(wanted)) * 0.42)
        or p90 > 43
    ):
        issues.append("音心或边界偏离请求")
    if old >= 20 and new < 0.56 * old or new > max(old * 1.6, old + 35):
        issues.append("自然起伏改变较大")
    if tint > 3.5:
        issues.append("频带比例变化较大")
    return {
        "ok": not issues,
        "issues": issues,
        "median_cents": round(median, 1),
        "median_error": round(err, 2),
        "p90_error": round(p90, 2),
        "spectral_shape_db": round(tint, 2),
        "span": [round(old, 1), round(new, 1)],
        "rank": round(err + 0.13 * p90 + 1.8 * tint, 2),
    }


def choose(
    raw,
    reference,
    aligned_raw,
    moves,
    folder,
    engine="auto",
    phase=True,
    verify=False,
    decisions=None,
):
    """An explicit user's backend is never silently replaced. Auto falls back per vowel."""
    need(engine in ("auto", "linked", "opentune", "signalsmith"), "未知校音方式")
    if not moves:
        return (
            aligned_raw,
            [],
            {"mode": engine, "attempted": 0, "notes": ["未提供听审元音，不自动吸附"]},
        )
    # Validate intervals, bounds and singing evidence before launching a host.
    _, records = correct(raw, moves, stereo=True, validate_only=True)
    active = [m for m in moves if any(pt[1] for pt in m["curve"])]
    if not records:
        return aligned_raw, [], {"mode": engine, "attempted": 0, "notes": ["零力度原样保留"]}
    need(len(records) == len(active), "校音控制点不完整")
    warnings = []
    rejected = {}
    linked_ids = set(range(len(active)))
    if decisions is not None:
        need(
            isinstance(decisions, list)
            and len(decisions) == len(active)
            and all(
                key in ("auto", "keep", "linked", "opentune", "signalsmith") for key in decisions
            ),
            "逐句判断需按每一个有效校音点填写",
        )
    try:
        linked, _ = correct(raw, active, stereo=True)
    except ValueError:
        # A failed splice must not suppress neighboring reviewed edits.
        linked = raw.copy()
        for index, move in enumerate(active):
            try:
                candidate, _ = correct(raw, [move], stereo=True)
                i, j = [round(move[k] * RATE) for k in ("start", "end")]
                linked[i:j] = candidate[i:j]
            except ValueError as e:
                linked_ids.discard(index)
                rejected[index] = str(e)
    realigned, sync = aligned(linked, phase)
    need(sync["applied_samples"] == reference["applied_samples"], "修音后声道时差估计不一致")
    versions = {"linked": realigned}
    match_ids = set()
    if engine == "signalsmith" or (engine == "auto" and STRETCH.is_file()):
        try:
            versions["signalsmith"] = stretch(aligned_raw, active)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            if engine != "auto":
                raise
            warnings.append(str(e))
    if engine == "opentune" or (engine == "auto" and APP.exists()):
        try:
            r = opentune.run(aligned_raw, active, folder / "opentune", verify)
            match_ids = {m["move"] for m in r["matches"]}
            versions["opentune"] = opentune.insert(aligned_raw, active, r, folder / "opentune")
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            if engine != "auto":
                raise
            warnings.append("OpenTune 未采纳 " + str(e))
    adopted = []
    checks = []
    out = aligned_raw.copy()
    for k, (m, base) in enumerate(zip(active, records)):
        i, j = [round(m[n] * RATE) for n in ("start", "end")]
        stats = {
            n: inspect(aligned_raw, x, m)
            for n, x in versions.items()
            if (n != "opentune" or k in match_ids) and (n != "linked" or k in linked_ids)
        }
        if k in rejected:
            stats["linked"] = {"ok": False, "why": rejected[k]}
        allowed = [n for n, z in stats.items() if z["ok"]]
        want = engine if decisions is None else decisions[k]
        if want == "auto":
            method = min(allowed, key=lambda n: stats[n]["rank"]) if allowed else "keep"
        else:
            need(want in stats or want == "keep", "指定元音没有可用的 " + str(want) + " 输出")
            method = want
        checks.append({"start": m["start"], "end": m["end"], "candidates": stats, "choice": method})
        if method == "keep":
            warnings.append(f"{m['start']:.3f} 秒保留原唱法")
            continue
        picked = stats[method]
        need("median_cents" in picked, picked.get("why", "处理后没有足够的稳定元音"))
        out[i:j] = versions[method][i:j]
        adopted.append(
            dict(
                base,
                renderer=method,
                measured_median_change_cents=picked["median_cents"],
                span_before_after_cents=picked["span"],
                listen_again=picked["issues"],
            )
        )
    for name, data in versions.items():
        sf.write(folder / (name + "-voice.wav"), data, RATE, subtype="FLOAT")
    report = {"mode": engine, "attempted": len(records), "checks": checks, "notes": warnings}
    (folder / "pitch-choices.json").write_text(dump(report), encoding="utf-8")
    return out, adopted, report
