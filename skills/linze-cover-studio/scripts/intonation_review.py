"""Find stable vowel centers for a second listen. Never use equal temperament as a pitch target."""

import numpy as np
from studio import RATE, dump, need


def shortlist(vocal, bed, decisions, spans, start):
    """Reject weak, mixed, sliding, short and octave-conflicted centers before ranking reviews."""
    n = len(vocal)
    size = RATE // 100
    count = n // size

    def db(x):
        rows = x[: count * size].reshape(count, size, 2)
        return 10 * np.log10(np.mean(rows.astype(float) ** 2, axis=(1, 2)) + 1e-12)

    level = db(vocal)
    snr = level - db(bed)
    high = max(np.percentile(level, 80), np.percentile(level, 96) - 11)
    a, b = decisions["fcpe"][:count], decisions["praat"][:count]
    agree = decisions["confidence"][:count].astype(bool)
    need(len(agree) == len(level) == len(a) == len(b), "候选时钟不一致")
    reliable = agree & (level > high - 15) & (snr > -1.5)
    centers = []
    for index, lo, hi in spans:
        if hi - lo < 0.24:
            continue
        i = max(0, int(np.ceil((lo + 0.050) * 100)))
        j = min(count, int(np.floor((hi - 0.05) * 100)))
        if j - i < 14 or np.mean(reliable[i:j]) < 0.84:
            continue
        mask = reliable[i:j]
        if np.diff(np.r_[-1, np.flatnonzero(mask), j - i]).max() > 4:
            continue
        fc, pm = a[i:j][mask], b[i:j][mask]
        err = 1200 * np.log2(fc / pm)
        if np.median(abs(err)) > 18 or np.percentile(abs(err), 90) > 38:
            continue
        semis = 69 + 12 * np.log2(np.sqrt(fc * pm) / 440)
        center = float(np.median(semis))
        drift = (np.percentile(semis, 90) - np.percentile(semis, 10)) * 100
        if drift > 68:
            continue
        offset = (center - round(center)) * 100
        if abs(offset) < 17:
            continue
        centers.append(
            {
                "index": index,
                "take_sec": [round(i / 100, 3), round(j / 100, 3)],
                "source_sec": [round(start + i / 100, 4), round(start + j / 100, 4)],
                "nearest_grid_offset": round(offset, 1),
                "p10_p90_span": round(float(drift), 1),
                "median_tracker_disagreement": round(float(np.median(abs(err))), 1),
                "confidence_fraction": round(float(np.mean(mask)), 3),
            }
        )
    return sorted(centers, key=lambda item: -abs(item["nearest_grid_offset"]))[:12]


def write_review(work, raw, bed, start):
    from studio import load

    spans = load(work / "opentune/note-spans.json")
    survey = work / "vocal/untuned-decision.npz"
    if not survey.exists():
        survey = work / "vocal/take-decision.npz"
    if not survey.exists():
        return None
    with np.load(survey) as decisions:
        controls = shortlist(raw, bed, decisions, spans, start)
    record = {
        "note": "待听窗口。音分只相对最近的十二平均律刻度。调性、乐器和演唱意图未经确认，禁止据此自动改音。",
        "items": controls,
    }
    (work / "intonation-review.json").write_text(dump(record), encoding="utf-8")
    return len(controls)
