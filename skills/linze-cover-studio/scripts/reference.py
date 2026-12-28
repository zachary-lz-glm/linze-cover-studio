"""Read-only, local repertoire lookup and private performance comparison."""

import csv
import re
import sqlite3
import unicodedata
from pathlib import Path

from bundled import activate
from studio import dump, extra, local, need, newdir, probe, window

FORMATS = {".wav", ".m4a", ".mp3", ".flac", ".opus", ".ogg", ".aac", ".aiff", ".mp4", ".mov"}


def norm(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def entries(root, index):
    if index:
        # Pinned upstream internal/web/local_music_index.go. Never contact its server.
        # An immutable SQLite snapshot avoids creating journals/WAL files beside the index.
        uri = local(index).as_uri() + "?mode=ro&immutable=1"
        try:
            db = sqlite3.connect(uri, uri=True)
        except sqlite3.Error as e:
            raise ValueError("曲库索引快照不可用") from e
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            need(
                db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_music_index'"
                ).fetchone(),
                "缺少本地曲库索引表",
            )
            for rel, name, artist in db.execute(
                "SELECT rel_path, name, artist FROM local_music_index"
            ):
                if isinstance(rel, str) and rel and not Path(rel).is_absolute():
                    yield root / rel, name or "", artist or ""
        except sqlite3.Error as e:
            raise ValueError("本地索引不可读，请用已关闭的数据库快照或只指定曲库目录") from e
        finally:
            db.close()
    else:
        for file in root.rglob("*"):
            yield file, "", ""


def lookup(library, song, artist="", version="", index=None):
    activate()
    from tinytag import TinyTag, TinyTagException

    root = Path(library).expanduser().resolve(strict=True)
    need(root.is_dir() and root != root.parent, "请指定授权曲库子目录")
    query = norm(song)
    need(query, "请给出准确歌名")
    matches, seen = [], set()
    for p, old_title, old_artist in entries(root, index):
        if p.suffix.lower() not in FORMATS or p.is_symlink():
            continue
        try:
            path = p.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if not path.is_relative_to(root) or not path.is_file() or path in seen:
            continue
        seen.add(path)
        try:
            t = TinyTag.get(path, duration=False, image=False)
            title, singer = t.title or old_title, t.artist or old_artist
        except (TinyTagException, OSError, ValueError):
            title, singer = old_title, old_artist
        stem = path.stem
        label = title or re.split(r"\s+[-–—]\s+", stem)[-1]
        simple = norm(re.sub(r"[（(\[【].*?[）)\]】]", "", label))
        if query not in (simple, norm(label)):
            continue
        if artist and norm(artist) != norm(singer or re.split(r"\s+[-–—]\s+", stem)[0]):
            continue
        if version and norm(version) not in norm(label + " " + stem):
            continue
        matches.append({"path": str(path), "title": label, "artist": singer})
    matches.sort(key=lambda m: m["path"])
    return {
        "source": "go-music-dl/local_music_index" if index else "TinyTag",
        "matches": matches,
        "status": "unique" if len(matches) == 1 else "review",
    }


def select(a):
    if a.reference:
        need(not (a.library or a.index), "直接提供参考文件时无需另指定曲库")
        return local(a.reference)
    need(a.library and a.song, "提供参考文件，或指定授权曲库和歌曲")
    found = lookup(a.library, a.song, a.artist, a.version, a.index)
    if found["status"] != "unique":
        raise ValueError(
            "参考文件不存在或有多个版本，请指定文件或版本 "
            + dump([Path(i["path"]).name for i in found["matches"][:10]])
        )
    return local(found["matches"][0]["path"])


def analyze(a):
    ref = select(a)
    source = local(a.source)
    need(not ref.samefile(source), "参考与现场是同一文件")
    src, target = probe(source), probe(ref)
    start, end = window(a.span, src["duration"])
    region = getattr(a, "ref_range", None)
    lo, hi = window(region, target["duration"])
    need(
        2 <= end - start <= 300 and 2 <= hi - lo <= 480,
        "按曲或段比较，现场 2–300 秒，参考 2–480 秒",
    )
    need(len(src["audio"]) == len(target["audio"]) == 1, "请先选定唯一音轨")
    context = getattr(a, "context", None)
    if context:
        x, y = window(context, src["duration"])
        need(x <= start and end <= y, "上下文需覆盖目标片段")
        # Include local musical history to distinguish a reprise. Ignore a context that
        # cannot possibly fit an explicitly narrowed reference excerpt.
        if hi - lo > 1.4 * (end - start) and hi - lo >= 0.8 * (y - x):
            x = start - min(int((start - x) * 100), 4200) / 100
            y = min(end + 10.0, y)
            if y - x <= 300:
                context = [x, y]
            else:
                context = None
        else:
            context = None
    result = extra(
        {
            "mode": "performance",
            "source": str(source),
            "reference": str(ref),
            "span": [start, end],
            "ref_range": [lo, hi],
            "context": context or [start, end],
        }
    )
    result["context"] = context or [start, end]
    rows = result.pop("frames")
    if a.out:
        d = newdir(a.out)
        columns = [
            "live_s",
            "reference_s_estimate",
            "live_dbfs",
            "reference_dbfs",
            "similarity",
            "review",
        ]
        if getattr(a, "isolate", False):
            # Narrow the second pass to the approximate occurrence located by the mix.
            from argparse import Namespace

            import listening

            start_ref = max(lo, rows[0][1] - 3.0)
            end_ref = min(hi, rows[-1][1] + 3.0)
            live_stem = getattr(a, "live_stem", None)
            skip = 0.0
            if live_stem is None:
                listening.analyze(
                    Namespace(
                        action="split",
                        source=source,
                        span=(start, end),
                        stream=None,
                        out=d / "live",
                    )
                )
                live_stem = d / "live/vocals.wav"
            else:
                skip = start - a.origin
            listening.analyze(
                Namespace(
                    action="split",
                    source=ref,
                    span=(start_ref, end_ref),
                    stream=None,
                    out=d / "original",
                )
            )
            pair = extra(
                {
                    "mode": "performance",
                    "source": str(live_stem),
                    "reference": str(d / "original/vocals.wav"),
                    "span": [skip, skip + end - start],
                    "ref_range": [0, end_ref - start_ref],
                }
            )
            columns.extend(["vocal_estimate_s", "disagreement_ms", "vocal_review"])
            diff = []
            for i, row in enumerate(rows):
                if i >= len(pair["frames"]):
                    row[5] = 1
                    row.extend(["", "", 1])
                    continue
                other = pair["frames"][i]
                value = round(other[1] + start_ref, 4)
                error = round(abs(value - row[1]) * 1000, 1)
                diff.append(error)
                row.extend([value, error, other[5]])
                row[5] = int(bool(row[5] or other[5] or error > 220))
            need(diff, "无可复核人声时标")
            result["median_disagreement_ms"] = sorted(diff)[len(diff) // 2]
            result["mix_review_fraction"] = result["review_fraction"]
            result["review_fraction"] = round(sum(r[5] for r in rows) / len(rows), 3)
            for j, w in enumerate(result["windows"]):
                subset = rows[j * 300 : (j + 1) * 300]
                w["review_fraction"] = round(sum(r[5] for r in subset) / len(subset), 3)
            result["note"] += (
                " 两种时标相差超过 220 ms 或任一路证据弱时标 1。长音仅比较同一元音内经复听的稳定段。"
            )
        with (d / "frames.csv").open("x", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(columns)
            writer.writerows(rows)
        (d / "summary.json").write_text(dump(result), encoding="utf-8")
        result["folder"] = str(d)
    return result
