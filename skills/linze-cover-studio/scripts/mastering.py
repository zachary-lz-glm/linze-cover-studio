"""Studio default: retain an untouched comparison, the natural path and a no-note-change control."""

import subprocess

import numpy as np
import opentune
import soundfile as sf
import voicekit
from acoustics import focus
from audio_chain import amp, correct, keys, level, process, scalar
from cutmix import stem_settings, timed_moves
from intonation_review import write_review
from phase import aligned
from pitch_choices import choose
from scipy import signal
from studio import RATE, dump, load, local, need, newdir, read
from studio_rack import rack
from studio_voice import cents, infer, prepare

BASIC = "voice bed room phase lufs fade_start fade_end edits"
OPTIONS = "quality restoration breath_db air ambience pitch_engine pick verify_host require_models"


def save(path, data):
    path.write_text(dump(data), encoding="utf-8")


def edges(n, cfg):
    length = n / RATE
    w = np.ones(n, dtype="float32")
    for name, value, bound, step in [
        ("fade_start", 0.025, min(0.3, length * 0.25), 1),
        ("fade_end", min(0.42, length * 0.15), min(3, length * 0.33), -1),
    ]:
        count = round(RATE * scalar(cfg.get(name, value), 0, bound))
        if count:
            w[::step][:count] = np.sin(np.linspace(0, np.pi / 2, count)) ** 2
    return w


def peak(x):
    top = 0.0
    for i in range(0, len(x), RATE * 10):
        a = max(0, i - 128)
        block = signal.resample_poly(x[a : i + RATE * 10 + 128], 4, 1, axis=0)
        top = max(top, float(np.max(abs(block[4 * (i - a) : 4 * (i - a + RATE * 10)]))))
    return top


def print_set(tracks, cfg, folder):
    target = scalar(cfg.get("lufs", -14.5), -26, -11)
    taper = edges(len(next(iter(tracks.values()))), cfg)[:, None]
    peaks = {}
    for name, x in tracks.items():
        need(np.isfinite(x).all(), "混音有无效数值")
        tracks[name] = level(x * taper, target)
        peaks[name] = peak(tracks[name])
    trim = min(1.0, amp(-1.95) / max(peaks.values()))
    for name, x in tracks.items():
        sf.write(folder / (name + ".wav"), x * trim, RATE, subtype="FLOAT")
    return round(float(target + 20 * np.log10(trim)), 3), {
        k: round(float(20 * np.log10(v * trim)), 3) for k, v in peaks.items()
    }


def independence(work, source, lead):
    # Independent of the mask: Tiny is not used to steer the wet signal.
    for key, x in [("base", source), ("check", lead)]:
        sf.write(work / (key + ".wav"), x, RATE, subtype="FLOAT")
    receipt = infer(work, ["base", "check"], "audit")
    with np.load(work / "base-pitch.npz") as a, np.load(work / "check-pitch.npz") as b:
        f, g = a["crepe"], b["crepe"]
        q, r = a["periodicity"], b["periodicity"]
        need(len(f) == len(g) == len(source[::480]), "独立复核时钟不一致")
        delta = cents(f, g)
        data = {}
        for threshold in (0.38, 0.55, 0.70):
            valid = (q >= threshold) & (r >= threshold) & np.isfinite(delta)
            diff = delta[valid]
            data[str(threshold)] = {
                "common": int(valid.sum()),
                "over_100": int((diff > 100).sum()),
                "median": round(float(np.median(diff)), 2) if len(diff) else None,
                "p95": round(float(np.percentile(diff, 95)), 2) if len(diff) else None,
            }
        flagged = np.flatnonzero((q >= 0.55) & (r >= 0.55) & (delta > 65))
        groups = [
            i for i in np.split(flagged, np.flatnonzero(np.diff(flagged) > 2) + 1) if len(i) >= 3
        ]
        data["review_sec"] = [
            [round(float(k[0] / 100), 2), round(float((k[-1] + 1) / 100), 2)] for k in groups
        ]
        data["note"] = "局部校音之后与最终人声比较。只提示处理偏移，不能作为唱功分数。"
        data["receipt"] = receipt
        save(work / "independent.json", data)
    return data


def studio_take(voice, bed, start, cfg, folder):
    duration = len(voice) / RATE
    align = cfg.get("phase", True)
    need(type(align) is bool, "phase 只接受布尔值")
    for key in ("require_models", "verify_host"):
        need(type(cfg.get(key, False)) is bool, key + " 只接受布尔值")
    raw, pos = aligned(voice, align)
    moves = timed_moves(cfg.get("edits", []), start, duration)
    method = cfg.get("pitch_engine", "auto")
    chosen, edits, options = choose(
        voice,
        pos,
        raw,
        moves,
        folder,
        method,
        align,
        cfg.get("verify_host", False),
        cfg.get("pick"),
    )
    refs = {"take": chosen}
    if edits:
        refs["untuned"] = raw
        changed = np.any(chosen != raw, axis=1)
        for record in edits:
            changed[round(record["start"] * RATE) : round(record["end"] * RATE)] = False
        need(not changed.any(), "非目标元音被校音路径改变")
        options["outside_edited_samples"] = int(changed.sum())
        sf.write(folder / "tuned.wav", chosen, RATE, subtype="FLOAT")
    worker = folder / "vocal"
    restored, report = prepare(refs, worker, cfg)
    need(
        not cfg.get("require_models")
        or report.get("mode") == "studio"
        and all(v["mode"] == "parallel" for v in report["voices"].values()),
        "要求的本地模型未产生可用结果",
    )
    host = folder / "opentune"
    if (
        not moves
        and voicekit.APP.is_file()
        and report.get("voices", {}).get("take", {}).get("stable_seconds", 0) >= 2.5
    ):
        try:
            opentune.run(raw, [], host, cfg.get("verify_host", False))
            options["notes"].append("已生成 OpenTune 原始音块工程。未经复听的元音不自动改音。")
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            options["notes"].append("原始音块分析未完成 " + str(error))
    if cfg.get("verify_host"):
        need((host / "opentune.json").is_file(), "指定了宿主复验但未取得重开记录")
    if (host / "note-spans.json").is_file():
        options["review_count"] = write_review(folder, raw, bed, start)
    a = stem_settings(cfg.get("voice", {}), start, duration)
    background = process(bed, stem_settings(cfg.get("bed", {}), start, duration))
    sets = {"untreated": voice + bed}
    # The previous, naturally polished path is independently printed, even if no notes changed.
    natural = raw
    if moves and (folder / "linked-voice.wav").exists():
        natural = sf.read(folder / "linked-voice.wav", dtype="float32")[0]
    nv, nb, _ = focus(process(natural, a), background, cfg.get("room", {}))
    sets["natural"] = nv + nb
    master = "polished" if edits else "mix"
    if edits:
        sets["mix"] = rack(process(restored["untuned"], a), background, cfg)[0]
    out, processing, stems, mask = rack(process(restored["take"], a), background, cfg)
    sets[master] = out
    need(np.max(abs(out - sum(stems))) < 2e-5, "分轨与混音未对齐")
    for name, data in zip(("lead", "band", "space"), stems):
        sf.write(folder / (name + ".wav"), data, RATE, subtype="FLOAT")
    np.save(folder / "breath-strength-10ms.npy", mask[::480])
    warnings = [*options["notes"], *report["warnings"]]
    proof = {}
    if report["mode"] == "studio":
        try:
            proof = independence(worker, chosen, stems[0])
            if proof["review_sec"]:
                warnings.append("复听独立检测出现音高差异的区间，见 vocal/independent.json")
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            if cfg.get("require_models"):
                raise
            warnings.append("独立复核未完成 " + str(e))
    lu, peaks = print_set(sets, cfg, folder)
    audit = {
        "quality": "studio",
        "samples": len(voice),
        "source_start": start,
        "master": master + ".wav",
        "LUFS_after_shared_trim": lu,
        "true_peaks_db": peaks,
        "voices": [{"role": "现场人声组", "moves": edits}],
        "phase": pos,
        "focus": processing,
        "restoration": report,
        "pitch": options,
        "independent": proof,
        "warnings": warnings,
        "control_files": [k + ".wav" for k in sets],
        "note": "所有声轨来自本次现场。natural 为原自然链路，mix 为录音棚混音未校音对照。lead / band / space 为统一渐变与母带增益之前的对齐分轨。",
    }
    save(folder / "audit.json", audit)
    return folder / audit["master"], audit


def process_take(voice, bed, start, cfg, folder):
    from cutmix import natural_take

    keys(cfg, BASIC + " " + OPTIONS)
    mode = cfg.get("quality", "studio")
    need(mode in ("live", "natural", "studio"), "只支持 live、natural、studio")
    need(
        voice.shape == bed.shape
        and voice.ndim == 2
        and voice.shape[1] == 2
        and len(voice) >= RATE
        and np.isfinite(voice).all()
        and np.isfinite(bed).all(),
        "需要同一时钟的双声道分轨",
    )
    if mode != "studio":
        need(not cfg.get("verify_host"), "OpenTune 复验需要 studio 档")
    if mode == "studio":
        return studio_take(voice, bed, start, cfg, folder)
    if mode == "natural":
        path, audit = natural_take(
            voice, bed, start, {k: v for k, v in cfg.items() if k in BASIC.split()}, folder
        )
    else:
        lu, peak_db = print_set({"untreated": voice + bed}, cfg, folder)
        path = folder / "untreated.wav"
        audit = {
            "samples": len(voice),
            "source_start": start,
            "master": path.name,
            "LUFS_after_shared_trim": lu,
            "true_peaks_db": peak_db,
            "voices": [{"role": "相机原声", "moves": []}],
            "control_files": [path.name],
            "note": "只做统一响度和首尾渐变",
        }
    audit["quality"] = mode
    save(folder / "audit.json", audit)
    return path, audit


def isolated_voice(f):
    # FFmpeg's mono -> stereo default would attenuate a mono vocal by 3.01 dB
    # and change the FCPE segmentation. Read native channels before duplication.
    channels = sf.info(f).channels
    need(channels in (1, 2), "只接受独立单声道或双声道人声")
    x = read(f, channels=channels)
    return np.repeat(x, 2, axis=1) if channels == 1 else x


def standalone(a):
    """Import a verified, isolated vocal, never automatically a full video mix."""
    f = local(a.source)
    need(
        f.suffix.lower() in (".wav", ".aiff", ".aif", ".flac"),
        "OpenTune 请提供已分离的独唱 WAV、AIFF 或 FLAC",
    )
    x = isolated_voice(f)
    moves = load(a.edits) if a.edits else []
    need(isinstance(moves, list), "控制点文件应为相对人声起点的数组")
    if moves:
        _, records = correct(x, moves, stereo=True, validate_only=True)
        need(len(records) == len(moves), "请去掉零力度控制点")
    clean, phase = aligned(x, True)
    out = newdir(a.out)
    report = opentune.run(clean, moves, out / "OpenTune", a.verify)
    if moves:
        y = opentune.insert(clean, moves, report, out / "OpenTune")
        sf.write(out / "局部修音.wav", y, RATE, subtype="FLOAT")
    report["phase"] = phase
    report["project_path"] = str(out / "OpenTune" / report["project"])
    return report
