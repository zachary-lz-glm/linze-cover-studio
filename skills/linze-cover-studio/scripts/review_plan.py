"""Read only a mix audit. All interval arithmetic uses half-open 48 kHz sample ranges."""

import math
from pathlib import Path

from studio import RATE, load, need, seconds


def frames(value):
    return round(seconds(value) * RATE)


def span(a, b):
    return [a / RATE, b / RATE]


def coverage(intervals):
    total = 0
    end = 0
    for a, b in sorted(intervals):
        total += max(0, b - max(a, end))
        end = max(end, b)
    return total


def plan(audit, take=None, windows=None):
    need(isinstance(audit, dict), "需要 mix 的校音记录")
    duration = audit["samples"]
    need(
        type(duration) is int and duration > 0 and audit.get("rate", RATE) == RATE,
        "需要正整数采样数和 48 kHz 时间轴",
    )
    lo, hi = map(frames, take) if take else (0, duration)
    need(0 <= lo < hi <= duration, "选区越界，按 audit 所用分轨的时间填写")
    length = hi - lo
    rows = []
    outside = 0
    need(isinstance(audit["voices"], list) and audit["voices"], "缺少声部记录")
    for voice in audit["voices"]:
        need(isinstance(voice, dict) and isinstance(voice["moves"], list), "声部记录格式有误")
        role = voice["role"]
        need(isinstance(role, str) and role.strip(), "缺声部名")
        for edit in voice["moves"]:
            need(isinstance(edit, dict), "校音记录格式有误")
            a, b = frames(edit["start"]), frames(edit["end"])
            need(0 <= a < b <= duration, "修音记录越界，检查原点")
            cents = edit.get("measured_median_change_cents")
            need(
                cents is None or (type(cents) in (int, float) and math.isfinite(cents)),
                "音分必须为有效实测数值",
            )
            l, r = max(lo, a) - lo, min(hi, b) - lo
            if l >= r:
                outside += 1
                continue
            rows.append((l, r, role, cents, l + lo != a or r + lo != b))
    rows.sort(key=lambda row: row[:2])
    selections = []
    for start, stop in windows or ():
        a, b = frames(start), frames(stop)
        need(0 <= a < b <= length, "听审窗口相对选段开头，不能用相机绝对秒")
        selections.append((a, b))

    def summarize(a, b):
        parts = [(max(a, l), min(b, r)) for l, r, *_ in rows if l < b and r > a]
        size = coverage(parts)
        return {
            "range_s": span(a, b),
            "mapped_edit_s": size / RATE,
            "fraction": round(size / (b - a), 5),
            "intersecting_moves": len(parts),
            "cuts_through_move": any(l < a < r or l < b < r for l, r, *_ in rows),
        }

    flags = []
    checks = [summarize(a, b) for a, b in selections]
    if not rows:
        flags.append("本段没有校音记录，别把两份混音当作修音前后。")
    if any(not w["intersecting_moves"] for w in checks):
        flags.append("有试听段完全没有命中校音。")
    if any(w["cuts_through_move"] for w in checks):
        flags.append("有窗口切入了处理区间，回看字头和回落。")
    priorities = {}
    for key, sign in [("raise", 1), ("lower", -1)]:
        ids = [
            i
            for i, (_, _, _, c, cut) in enumerate(rows)
            if c is not None and c * sign > 0 and not cut
        ]
        if ids:
            priorities[key] = max(ids, key=lambda i: abs(rows[i][3]))
    complete = [i for i, row in enumerate(rows) if not row[4]]
    if complete:
        priorities["longest"] = max(complete, key=lambda i: rows[i][1] - rows[i][0])
    candidates = []
    for i, (l, r, role, cents, cut) in enumerate(rows):
        reasons = [k for k, v in priorities.items() if i == v]
        hit = any(a <= l and r <= b for a, b in selections) if selections else None
        # Leave lead-in and release. These are seeds only, not inferred lyric boundaries.
        size = min(length, max(round(2.2 * RATE), r - l + round(1.2 * RATE)))
        left = max(0, min(length - size, (l + r - size) // 2))
        candidates.append(
            {
                "role": role,
                "range_s": span(l, r),
                "audit_range_s": span(l + lo, r + lo),
                "cut_by_take": cut,
                "median_change_cents": None if cut else cents,
                "check": reasons,
                "covered_in_one_window": hit,
                "suggested_range_s": span(left, left + size) if RATE <= size <= 30 * RATE else None,
            }
        )
    missed = [
        row["range_s"]
        for row in candidates
        if row["covered_in_one_window"] is False and row["check"]
    ]
    if missed:
        flags.append("现有窗口未完整覆盖部分代表性改动。核对是否与用户关心的字有关。")
    if any(row[4] for row in rows):
        flags.append("选段截断了校音，不能沿用整处的音分统计。")
    return {
        "status": "review" if flags else "measured",
        "take_in_audit_s": span(lo, hi),
        "clip": summarize(0, length),
        "excluded_moves": outside,
        "windows": checks,
        "missed_priority_s": missed,
        "candidates": candidates,
        "notes": flags,
        "limit": "仅统计记录区间的并集。时间相对本选段，音分为原记录实测值。未读取声音，不能据此判断波形差异、跑调时长、听感或质量。",
    }


def review_plan(args):
    path = Path(args.audit).expanduser().resolve(strict=True)
    need(path.suffix.lower() == ".json", "只读取校音审计 JSON")
    return plan(load(path), args.take, args.window)
