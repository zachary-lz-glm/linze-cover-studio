"""Package a private, network-free A/B page for two versions of the same edit."""

import json
import shutil
from fractions import Fraction

import runtime as rt
from listening import stats
from qc import offsets
from studio import BASE, dump, local, need, newdir, probe, read, seconds


def paired_preview(dest, videos):
    """Combine equal-clock video streams by frame index and keep one untouched AAC track."""
    from locked_cut import fingerprint
    from studio import call, exe

    def count(p):
        return int(
            call(
                [
                    exe("ffprobe"),
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "file,pipe",
                    "-count_packets",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=nb_read_packets",
                    "-of",
                    "csv=p=0",
                    p,
                ]
            )
        )

    left, right = dest / "a.mp4", dest / "b.mp4"
    fps = Fraction(videos[0]["video"]["avg_frame_rate"])
    need(
        all(
            Fraction(v["video"]["r_frame_rate"]) == fps
            and abs(v["audio"][0]["relative_start_s"]) < 0.001
            for v in videos
        ),
        "同声画面对照需要恒定帧率且音画同起点",
    )
    frames = count(left)
    need(frames == count(right), "两版帧数不同，请核对选段")
    clock = f"settb=expr={fps.denominator}/{fps.numerator},setpts=N,setsar=1"
    pair = dest / "pair.mp4"
    call(
        [
            exe("ffmpeg"),
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-n",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            left,
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            right,
            "-filter_complex",
            f"[0:v:0]{clock}[a];[1:v:0]{clock}[b];[a][b]hstack=inputs=2:shortest=1,format=yuv420p[out]",
            "-map",
            "[out]",
            "-map",
            "1:a:0",
            "-map_metadata",
            "-1",
            "-c:v",
            "libx264",
            "-threads",
            "5",
            "-r",
            str(fps),
            "-g",
            str(round(float(fps))),
            "-preset",
            "veryfast",
            "-crf",
            "15",
            "-colorspace",
            "bt709",
            "-color_trc",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_range",
            "tv",
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            pair,
        ]
    )
    need(
        count(pair) == frames and fingerprint(pair) == fingerprint(right),
        "对照预览帧数或声音发生变化",
    )
    return frames


def screening(a):
    left, right = local(a.previous), local(a.current)
    need(left != right and rt.sha(left) != rt.sha(right), "两份文件完全相同，无需做对照")
    videos = [probe(left), probe(right)]
    need(
        all(
            v.get("upright") == [1080, 1920]
            and len(v["audio"]) == 1
            and v["video"]["codec_name"] == "h264"
            and v["audio"][0]["codec_name"] == "aac"
            for v in videos
        ),
        "对照使用 1080×1920 单音轨 H.264/AAC 文件",
    )
    need(left.suffix.lower() == right.suffix.lower() == ".mp4", "请使用两个 MP4 版次")
    need(
        len({Fraction(i["video"]["avg_frame_rate"]) for i in videos}) == 1,
        "画面帧率不同",
    )
    end = min(v["duration"] for v in videos)
    need(
        2 <= end <= 180 and max(v["duration"] for v in videos) - end < 0.034,
        "请选同一时轴的 2–180 秒版本",
    )
    controls = []
    for t, name in a.mark or []:
        stamp = seconds(t)
        need(
            stamp < end and 0 < len(name) <= 20 and name.isprintable(),
            "复看点越界或文字过长",
        )
        controls.append([stamp, name])
    x, y = read(left), read(right)
    measurement = offsets(x, y, min(1.0, end * 0.5))
    need(
        (measurement["median_correlation"] or 0) > 0.4
        and len(measurement["over_5ms_or_reversed"]) + len(measurement["weak_seconds"])
        <= 0.33 * measurement["windows"],
        "两版未能可靠对齐，请先核对首尾和窗口",
    )
    levels = [stats(track)["LUFS"] for track in (x, y)]
    need(all(k is not None and k > -50 for k in levels), "不能比较无声轨")
    volumes = [10 ** ((min(levels) - k) / 20) for k in levels]
    dest = newdir(a.out)
    for f, key in zip([left, right], ["a.mp4", "b.mp4"], strict=True):
        shutil.copyfile(f, dest / key)
        need(rt.sha(dest / key) == rt.sha(f), "文件校验不一致")
    from locked_cut import fingerprint

    same_audio = fingerprint(left) == fingerprint(right)
    frames = paired_preview(dest, videos) if same_audio else None
    data = {
        "sameAudio": same_audio,
        "fps": float(Fraction(videos[0]["video"]["avg_frame_rate"])),
        "duration": end,
        "marks": controls,
        "volumes": volumes,
        "levels": levels,
    }
    encoded = json.dumps(data, ensure_ascii=True, allow_nan=False).replace("<", r"\u003c")
    page = (BASE / "screening.html").read_text(encoding="utf-8").replace("SCREENING_DATA", encoded)
    if same_audio:
        start = page.index('<div class="pair">')
        stop = page.index("</div></main>", start)
        page = (
            page[:start]
            + """<div class="pair joined">
<video src="pair.mp4" playsinline preload="auto" aria-label="两版逐帧并排"></video>
<button data-track="0" class="shot" aria-label="单看上一版"><span class="tag">A · 上一版</span></button>
<button data-track="1" class="shot" aria-label="单看本次精修"><span class="tag">B · 本次精修</span></button>
"""
            + page[stop:]
        )
    (dest / "同帧对照.html").write_text(page, encoding="utf-8")
    report = {
        "page": str(dest / "同帧对照.html"),
        "levels_lufs": levels,
        "identical_aac": same_audio,
        "paired_frames": frames,
        "timing": measurement,
        "note": "两版 AAC 码流一致。pair.mp4 是逐帧并排重编码预览，声音直接复制。a.mp4 与 b.mp4 原样保留。"
        if same_audio
        else "两份视频按原样复制。浏览器按整片响度衰减较响一侧。逐句精听用 compare。",
    }
    (dest / "timing.json").write_text(dump(report), encoding="utf-8")
    return report
