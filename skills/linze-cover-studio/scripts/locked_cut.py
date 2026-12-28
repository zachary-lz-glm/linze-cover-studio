"""Keep a signed-off local performance in sync through picture-only revisions."""

from fractions import Fraction

from studio import RATE, call, exe, local, need, probe, read


def fingerprint(path):
    return (
        call(
            [
                exe("ffmpeg"),
                "-nostdin",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                str(local(path)),
                "-map",
                "0:a:0",
                "-c",
                "copy",
                "-hash",
                "sha256",
                "-f",
                "hash",
                "-",
            ]
        )
        .decode()
        .strip()
    )


def verify(path, src, plan):
    from qc import offsets

    ref = local(path)
    info = probe(ref)
    need("video" in info and len(info["audio"]) == 1, "锁音需同段、单音轨的本地成片")
    v, a = info["video"], info["audio"][0]
    fps = Fraction(plan["fps"])
    need(
        v["codec_name"] == "h264"
        and Fraction(v["avg_frame_rate"]) == fps == Fraction(v["r_frame_rate"]),
        "锁音成片须为相同帧率的恒定帧率 H.264",
    )
    need(
        a.get("codec_name") == "aac"
        and a.get("sample_rate") == str(RATE)
        and a.get("channels") == 2,
        "锁音须为双声道 48 kHz AAC",
    )
    total = int(
        call(
            [
                exe("ffprobe"),
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-select_streams",
                "v:0",
                "-count_packets",
                "-show_entries",
                "stream=nb_read_packets",
                "-of",
                "csv=p=0",
                str(ref),
            ]
        )
    )
    need(
        total == plan["frames"]
        and abs(float(v["duration"]) - plan["seconds"]) < 0.5 / float(fps)
        and abs(float(a["duration"]) - plan["seconds"]) < 0.023
        and abs(a["relative_start_s"]) < 0.001
        and abs(float(a.get("start_time", 0))) < 0.001,
        "锁音的首帧、帧数或时长不同",
    )
    proof = offsets(read(ref), read(src, plan["source_seconds"]), min(1.0, plan["seconds"] * 0.5))
    usable = proof["measured"] - len(proof["over_5ms_or_reversed"])
    need(
        (proof["median_correlation"] or 0) > 0.33 and usable >= 0.78 * proof["windows"],
        "锁音不匹配当前原片区间，请核实起止点与版本",
    )
    return {
        "aac": fingerprint(ref),
        "timing": proof,
        "frames": total,
        "note": "复用已审成片的 AAC 包，抽窗校验原片同步，修音差异和弱相关处仍需复听。",
    }
