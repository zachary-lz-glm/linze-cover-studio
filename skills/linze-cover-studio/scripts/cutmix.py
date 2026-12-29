"""A single source clock, matched listening controls, and explicit pitch choices."""

import numpy as np
import soundfile as sf
from acoustics import focus
from audio_chain import amp, correct, keys, level, process, scalar
from phase import aligned
from scipy import ndimage as ndi
from scipy import signal
from studio import RATE, dump, need, seconds


def entries(active, bridged, live):
    """Keep a short clear pickup together with the next line. Never end on that pickup."""
    changes = np.diff(np.r_[False, bridged, False].astype(int))
    rows = [(int(l), int(r)) for l, r in zip(*[np.flatnonzero(changes == i) for i in (1, -1)])]
    spans = []
    for i, (l, r) in enumerate(rows):
        pickup = (
            live
            and 15 <= r - l < 40
            and active[l:r].mean() > 0.58
            and i + 1 < len(rows)
            and rows[i + 1][0] - r <= 24
            and rows[i + 1][1] - rows[i + 1][0] >= 44
        )
        if pickup or r - l >= 40:
            spans.append((l, r, pickup))
    return spans


def live_arc(regions, j, k, previous, quiet, gap, release):
    """A rest, an exposed answer and enough room to lower the mic are useful review cues."""
    l, _, pickup = regions[j]
    last, r, _ = regions[k]
    answer = 0.0
    if gap is not None and k > j:
        earlier = regions[k - 1][1]
        wait = last - earlier
        if 16 <= wait <= 67 and 23 <= r - last <= 138 and r - l > 5 * wait:
            delta = np.median(gap[last:r]) - np.median(gap[max(l, last - 191) : earlier])
            answer = float(np.clip((delta - 1) / 10, 0, 1) * min(1.0, quiet / 32) * release)
    room = float(np.clip((quiet - 13) / 40, 0, 1) * release)
    longest = max((regions[x][0] - regions[x - 1][1] for x in range(j + 1, k + 1)), default=0)
    detached = j > 0 and regions[j - 1][2] and l - regions[j - 1][1] <= 24
    entry = 0.20 * pickup + 0.24 * min(previous / 20, 1.0) - 0.54 * detached
    bonus = 0.74 * answer + 0.36 * room + entry - 0.90 * np.clip((longest - 62) / 42, 0, 1)
    return float(bonus), {
        "short_pickup": bool(pickup),
        "response": round(answer, 3),
        "rest_after": round(0.05 * quiet, 3),
        "longest_pause": round(0.05 * longest, 3),
    }


def distinct(options):
    """Reserve the next preview for a real change in entry or ending."""
    choices = []
    others = []
    for opt in options:
        a, b = opt["take"]
        redundant = any(
            (min(b, d) - max(a, c)) / (max(b, d) - min(a, c)) > 0.83
            for c, d in [selected["take"] for selected in choices]
        )
        (others if redundant else choices).append(opt)
        if len(choices) == 5:
            break
    return (choices + others)[:5]


def phrases(voice, bed=None, *, live=True):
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
    regions = entries(active, bridged, live)
    loud = np.percentile(db, 80)
    length = len(voice) / RATE
    options = []
    for j, (l, _, _) in enumerate(regions):
        previous = l - (int(np.flatnonzero(active[:l])[-1]) + 1 if np.any(active[:l]) else 0)
        for k in range(j, len(regions)):
            _, r, unfinished = regions[k]
            if unfinished:
                continue
            duration = (r - l) * 0.05
            if duration > 60:
                break
            if duration < 13 and length > 18:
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
            opening = np.clip((np.median(db[l : l + 17]) - loud + 20) / 16, 0, 1)
            tail = np.percentile(db[r : r + 22], 85) if len(db[r:]) else loud
            release = np.clip((loud - tail - 10) / 20, 0, 1)
            score += 0.24 * opening + 0.6 * release - 1.25 * (1 - bridged[l:r].mean())
            if gap is not None:
                score += 0.32 * np.clip((np.percentile(gap[l : l + 30], 35) + 13) / 16, 0, 1)
            notes = {}
            if live:
                rest = int(np.argmax(active[r:])) if np.any(active[r:]) else len(db) - r
                bonus, hints = live_arc(regions, j, k, previous, rest, gap, release)
                score += bonus
                notes["arc"] = hints
                # An isolated pickup needs space for the consonant. Leave room for the final gesture.
                start = max(0, l * 0.05 - min(0.48, previous * 0.028))
                if hints["response"] > 0.40 and rest >= 54:
                    stop = min(length, r * 0.05 + min(2.25, rest * 0.035))
            options.append(
                {
                    **notes,
                    "take": [round(start, 4), round(stop, 4)],
                    "score": round(float(score), 3),
                    "release_dbfs": round(float(tail), 2),
                }
            )
    if not options:
        need(length <= 90, "未找到可靠的完整气口，请用 --range 给出一段连续演唱")
        return [{"take": [0, length], "reason": "没有清晰间隙，保留全段并复核头尾"}]
    ordered = sorted(options, key=lambda o: o["score"], reverse=True)
    return distinct(ordered) if live else ordered[:5]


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
