"""A single source clock, matched listening controls, and explicit pitch choices."""

import numpy as np
import soundfile as sf
from acoustics import focus
from audio_chain import amp, correct, keys, level, process, scalar
from phase import aligned
from scipy import ndimage as ndi
from scipy import signal
from studio import RATE, dump, need, seconds


def phrases(voice, bed=None):
    """Find continuous takes bounded by rests. The performer and words are verified by ear."""
    hop = RATE // 20
    x = voice[: len(voice) // hop * hop].reshape(-1, hop, 2)
    db = 10 * np.log10(np.mean(x**2, axis=(1, 2)) + 1e-10)
    need(len(db) >= 40 and max(db) > -65, "片段过短或人声不可测")
    gap = None
    if bed is not None:
        z = bed[: len(x) * hop].reshape(-1, hop, 2)
        gap = db - 10 * np.log10(np.mean(z**2, axis=(1, 2)) + 1e-10)
    active = db > max(float(np.percentile(db, 80)) - 16, -65)
    bridged = ndi.binary_closing(np.pad(active, 20, mode="edge"), structure=np.ones(14))[20:-20]
    edge = np.diff(np.r_[False, bridged, False].astype(int))
    regions = [
        (int(l), int(r))
        for l, r in zip(*[np.flatnonzero(edge == i) for i in (1, -1)])
        if r - l >= 40
    ]
    length = len(voice) / RATE
    options = []
    for j, (l, _) in enumerate(regions):
        for _, r in regions[j:]:
            duration = (r - l) * 0.05
            if duration > 60 or (duration < 13 and length > 18):
                continue
            power = db[l:r]
            start = max(0, l * 0.05 - 0.23)
            stop = min(length, r * 0.05 + 1.18)
            if len(active[r:]) and active[r:].any():
                quiet = np.argmax(active[r:]) * 0.05
                stop = min(stop, r * 0.05 + max(0.08, quiet * 0.65))
            # Prefer a clear entrance, both dynamics and body, and a real release.
            contrast = float(np.diff(np.percentile(power, [25, 90]))[0])
            score = (
                2 * active[l:r].mean()
                + min(contrast / 15, 1)
                + 0.42 * min(duration / 25, 1)
                + 0.35 * float(l > 0)
                + 0.3 * float(r < len(active))
                + 0.4 * float(active[l : l + 28].mean())
                + 0.22 * float(active[r - 24 : r].mean())
            )
            # Penalize a weak pickup and another foreground voice over the release.
            opening = np.clip((np.median(db[l : l + 17]) - np.percentile(db, 80) + 20) / 16, 0, 1)
            tail = np.percentile(db[r : r + 22], 85) if len(db[r:]) else np.percentile(db, 80)
            release = np.clip((np.percentile(db, 80) - tail - 10) / 20, 0, 1)
            score += 0.24 * opening + 0.6 * release - 1.25 * (1 - bridged[l:r].mean())
            if gap is not None:
                score += 0.32 * np.clip((np.percentile(gap[l : l + 30], 35) + 13) / 16, 0, 1)
            options.append(
                {
                    "take": [round(start, 4), round(stop, 4)],
                    "score": round(float(score), 3),
                    "release_dbfs": round(float(tail), 2),
                }
            )
    if not options:
        need(length <= 90, "未找到可靠的完整气口，请用 --range 给出一段连续演唱")
        return [{"take": [0, length], "reason": "没有清晰间隙，保留全段并复核头尾"}]
    return sorted(options, key=lambda o: o["score"], reverse=True)[:5]


def timed_moves(edits, start, duration):
    result = []
    for e in edits:
        a, b = seconds(e["start"]), seconds(e["end"])
        need(start <= a < b <= start + duration, "无需跨越剪点校音，检查原片时码")
        result.append(
            {
                **e,
                "start": a - start,
                "end": b - start,
                "curve": [[seconds(t) - start, v] for t, v in e["curve"]],
            }
        )
    return result


def stem_settings(cfg, start, duration):
    keys(cfg, "gain_db eq dynamic_bands ride highpass_hz")
    if "ride" not in cfg:
        return cfg
    times = [seconds(i[0]) for i in cfg["ride"]]
    gains = [scalar(i[1], -36, 24) for i in cfg["ride"]]
    need(len(times) and np.all(np.diff(times) > 0), "推子时间需递增")
    nodes = [0.0] + [t - start for t in times if 0 < t - start < duration] + [duration]
    return {**cfg, "ride": [[t, float(np.interp(t + start, times, gains))] for t in nodes]}


def process_take(voice, bed, start, config, folder):
    from mastering import process_take as finish

    return finish(voice, bed, start, config, folder)


def natural_take(voice, bed, start, config, folder):
    keys(config, "voice bed room phase lufs fade_start fade_end edits")
    duration = len(voice) / RATE
    need(len(voice) == len(bed) and duration >= 1, "需同一选段的连续分轨")
    moves = timed_moves(config.get("edits", []), start, duration)
    tuned, edits = correct(voice, moves, stereo=True)
    align = config.get("phase", True)
    need(isinstance(align, bool), "phase 只能为 true 或 false")
    # Decide interchannel timing once on the original. Use it for both listening controls.
    vocal, phase = aligned(voice, align)
    background = process(bed, stem_settings(config.get("bed", {}), start, duration))
    voice_cfg = stem_settings(config.get("voice", {}), start, duration)
    room = config.get("room", {})

    def render(instrument):
        lead = process(instrument, voice_cfg)
        v, b, r = focus(lead, background, room)
        return v + b, r

    mixture, controls = render(vocal)
    masters = {"untreated": voice + bed, "mix": mixture}
    if moves:
        shifted, verify = aligned(tuned, align)
        need(
            verify["applied_samples"] == phase["applied_samples"],
            "校音后声道估计不一致，请关闭自动相位并单独复核",
        )
        masters["polished"], controls = render(shifted)
        sf.write(folder / "tuned.wav", tuned, RATE, subtype="FLOAT")
    target = scalar(config.get("lufs", -14.5), -26, -11)
    head = round(RATE * scalar(config.get("fade_start", 0.025), 0, min(0.3, duration * 0.25)))
    tail = round(
        RATE
        * scalar(config.get("fade_end", min(0.42, duration * 0.15)), 0, min(3, duration * 0.33))
    )
    peaks = {}
    for name, x in masters.items():
        if head:
            x[:head] *= np.sin(np.linspace(0, np.pi / 2, head))[:, None] ** 2
        if tail:
            x[-tail:] *= np.sin(np.linspace(np.pi / 2, 0, tail))[:, None] ** 2
        x = masters[name] = level(x, target)
        peaks[name] = float(np.max(abs(signal.resample_poly(x, 4, 1, axis=0))))
    trim = min(1.0, amp(-1.8) / max(peaks.values()))
    for name, x in masters.items():
        sf.write(folder / (name + ".wav"), x * trim, RATE, subtype="FLOAT")
    master = "polished.wav" if moves else "mix.wav"
    report = {
        "samples": len(voice),
        "source_start": start,
        "master": master,
        "LUFS_after_shared_trim": round(float(target + 20 * np.log10(trim)), 2),
        "voices": [{"role": "现场人声组", "moves": edits}],
        "phase": phase,
        "focus": controls,
        "control_files": [name + ".wav" for name in masters],
        "note": "只使用现场分轨。试听时间从成片起算。无校音点时仅混音，不生成重复的精修版。",
    }
    (folder / "audit.json").write_text(dump(report), encoding="utf-8")
    return folder / master, report
