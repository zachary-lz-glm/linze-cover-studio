"""Local run-to-run agreement. No network, media copies, paths, lyrics or recorded identities."""

import hashlib
import json
from pathlib import Path

import numpy as np
import runtime as rt
import soundfile as sf
from studio import call, exe, load, need


def digest(data):
    return hashlib.sha256(
        json.dumps(
            data,
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def samples(path):
    """Skip WAV container metadata. Float samples normalized to little-endian for comparison."""
    h = hashlib.sha256()
    with sf.SoundFile(path) as f:
        h.update(f"{f.samplerate}/{f.channels}/{len(f)}".encode())
        for block in f.blocks(blocksize=65536, dtype="float32", always_2d=True):
            h.update(np.ascontiguousarray(block, dtype="<f4"))
    return h.hexdigest()


def streams(movie):
    lines = (
        call(
            [
                exe("ffmpeg"),
                "-nostdin",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                movie,
                "-map",
                "0:v:0",
                "-map",
                "0:a:0",
                "-c",
                "copy",
                "-hash",
                "sha256",
                "-f",
                "streamhash",
                "-",
            ]
        )
        .decode()
        .splitlines()
    )
    need(
        len(lines) == 2
        and lines[0].startswith("0,v,SHA256=")
        and lines[1].startswith("1,a,SHA256="),
        "音画摘要缺失",
    )
    return [s.split("=")[-1] for s in lines]


def record(src, brief, work, result):
    preview = work.parent / "preview"
    master = Path(result["master"])
    is_audio = "lossless" in result
    entry = preview / ("无损母带.wav" if is_audio else "竖屏试片.mp4")
    data = {
        "schema": 1,
        "release": rt.RELEASE,
        "input": rt.sha(src),
        "take": result["take"],
        "audio_only": is_audio,
        "settings": digest(brief),
        "sound": digest(load(work / "sound-settings.json")),
        "quality": result["quality"],
        "pitch_edits": result["pitch_edits"],
        "file": rt.sha(entry),
        "encoder": call([exe("ffmpeg"), "-version"]).decode().splitlines()[0],
    }
    if master.suffix.lower() == ".wav":
        data["master_pcm"] = samples(master)
    if is_audio:
        data["delivery_pcm"] = samples(entry)
    else:
        cfg = load(work / "camera.json")
        data.update(
            camera=digest({k: v for k, v in cfg.items() if k not in ("source", "master")}),
            frames=result["frames"],
            portrait=result.get("portrait"),
            light=load(work / "film/plan.json").get("light"),
        )
        data["video"], data["aac"] = streams(entry)
    return data


def verified_run(root):
    root = Path(root).resolve(strict=True)
    record = load(root / "work/reproduction.json")
    need(
        record.get("schema") == 1
        and {
            "file",
            "take",
            "input",
            "settings",
            "quality",
            "sound",
            "audio_only",
            "release",
        }
        <= record.keys(),
        "本地复测记录不完整",
    )
    movie = root / "preview" / ("无损母带.wav" if record["audio_only"] else "竖屏试片.mp4")
    need(rt.sha(movie) == record["file"], "预览文件与记录不符，请核对版本。")
    if record["audio_only"]:
        need(samples(movie) == record["delivery_pcm"], "无损音频校验失败")
    else:
        need(streams(movie) == [record["video"], record["aac"]], "音画校验失败")
    return record


def compare(left, right):
    need(Path(left).resolve() != Path(right).resolve(), "请提供两次独立导出的目录")
    a, b = verified_run(left), verified_run(right)
    fields = sorted(set(a) | set(b))
    same = [k for k in fields if k in a and k in b and a[k] == b[k]]
    different = [k for k in fields if k not in same]
    return {
        "same_input_and_take": all(k in same for k in ["input", "take"]),
        "identical_file": "file" in same,
        "matching": same,
        "different": different,
        "note": "已重读两份本地预览。码流摘要比较编码结果，配置和母带摘要来自导出记录。音画感受还需同帧看、同响度听。",
    }
