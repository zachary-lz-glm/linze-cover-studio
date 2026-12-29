"""Build a first cut from a single local camera file. No network, uploads or overwrite."""

from argparse import Namespace
from fractions import Fraction
from pathlib import Path

import camera
import director
import listening
import numpy as np
import qc
import reference
import runtime as rt
import soundfile as sf
from audio_chain import keys
from cutmix import phrases, process_take
from jacket import capture_in_take, covers, nominate
from posting import check_copy
from studio import RATE, dump, load, local, need, newdir, probe, read, seconds, window


def store(path, data):
    path.write_text(dump(data) + "\n", encoding="utf-8")


def clock(info, start, end):
    import math

    video = info["video"]
    fps = Fraction(video["avg_frame_rate"])
    need(
        1 <= fps <= 120 and fps == Fraction(video["r_frame_rate"]),
        "请先按原始时标转换可变帧率",
    )
    begin = math.ceil(start * fps - 1e-6)
    finish = math.floor(end * fps + 1e-6)
    need(finish - begin >= fps * 2, "至少圈选两秒")
    return [begin / float(fps), finish / float(fps)]


def snap_visual_boundaries(brief, requested, take):
    """Only retime visual points inside the sub-frame slivers removed by clock()."""
    from copy import deepcopy

    result = deepcopy(brief)

    def snap(stamp):
        n = seconds(stamp)
        need(requested[0] - 1e-6 <= n <= requested[1] + 1e-6, "视觉时码超出指定选段")
        return min(take[1], max(take[0], n))

    for row in result.get("shots", []) + result.get("stage", {}).get("cues", []):
        row[0] = snap(row[0])
    for row in result.get("captions", []):
        row[0], row[1] = snap(row[0]), snap(row[1])
    for row in result.get("protect", []):
        row[0] = min(take[1] - 1e-6, snap(row[0]))
    return result


def stage_for_shot(custom, requested, session, take):
    """Keep the lighting decision independent of tracking and manual camera cues."""
    look = custom.get("look", "concert" if requested == "classic" or custom.get("cues") else "live")
    if look == "concert" and not session and requested != "classic":
        from stage import settings

        # Validate the requested controls even though a single-frame matte must
        # not replace the temporal one when the camera falls back.
        settings({**custom, "look": look}, take)
        return {**custom, "look": "live", "cues": []}, True
    return {**custom, "look": look}, False


def select_motion(src, info, song, take, params, work, voice, master):
    area = params.get("box") or director.framing_area(src, info, take)
    track, scan = director.scan(src, info, take, area, work / "movement.csv")
    scan["box"] = area
    store(work / "scan.json", scan)
    need(
        scan["coverage"] > 0.40,
        "主体观测不足，请检查 movement.csv，限定 box 或手动构图",
    )
    need(not scan["cuts"], "检测到源片切镜，先查看 scan.json 并分镜处理，避免跨镜追踪")
    need(
        scan["multiple"] <= 0.23 * scan["observations"],
        "多人同框，请核实主体范围或用对唱分镜",
    )
    times = track[np.isfinite(track[:, 3]), 0]
    need(
        np.diff(np.r_[take[0], times, take[1]]).max() < 2.0,
        "主体连续丢失超过两秒，需调整主角活动区域",
    )
    auto, light = director.phrase_cues(voice, take, track, info["upright"])
    from cinema_motion import clearance, design, phrase_plan
    from portrait_scan import observe

    observations = observe(src, info, take, track)
    faces, body, detector = observations
    import performance_camera as performance
    from session_light import phrase_lights

    requested = params.get("visual", "auto")
    custom = params.get("stage", {})
    compatible = performance.available(info, track, faces)
    session = compatible and (
        requested == "performance"
        or (
            requested == "auto"
            and not params.get("shots")
            and custom.get("look", "live") in ("live", "concert")
        )
    )
    custom, light_fallback = stage_for_shot(custom, requested, session, take)
    look = custom["look"]
    natural = look == "live"
    if session:
        cues = params.get("shots") or performance.choose(
            voice, take, auto, params.get("captions", []), track, faces, body, info["upright"]
        )
        light = phrase_lights(voice, take)
    else:
        cues = params.get("shots") or phrase_plan(
            take, params.get("captions", []), auto, track, info["upright"]
        )
    if natural:
        light = []
    protection = [
        [seconds(t), name, list(camera.box(box))] for t, name, box in params.get("protect", [])
    ]
    grip_log = []
    shots = (
        performance.compose(cues, take, track, info, faces, body, protection, grip_log)
        if session
        else design(cues, take, track, info["upright"], faces, protection, body)
    )
    store(
        work / "direction.json",
        {
            "requested": requested,
            "effective": "performance" if session else "classic",
            "reliable_landscape": compatible,
            "look": look,
            "concert_fallback": light_fallback,
            "cues": cues,
            "light_cues": custom.get("cues", light),
        },
    )
    cfg = {
        "source": str(src),
        "visual": "performance" if session else "classic",
        "opening": params.get("opening", "none" if params.get("captions") else "brush"),
        "credit": params.get("credit", ""),
        "master": str(master),
        "take": take,
        "song": song,
        "shots": shots,
        "protect": protection,
        "captions": params.get("captions", []),
        "grade": params.get(
            "grade",
            {}
            if session or natural
            else {"saturation": 0.96, "contrast": 1.02, "highlight_rolloff": 0.32},
        ),
        "stage": {
            "strength": 0.96 if natural else 0.91 if session else 0.85,
            "caption_y": 0.710 if session else 0.721,
            "look": look,
            "fade_out": 0.35,
            "cues": light,
            **custom,
        },
        "portrait": {
            **({"strength": 0.59, "clarity": 0.40, "fill": 0.48} if natural else {}),
            **params.get("portrait", {}),
        },
        "portrait_box": area,
        "song_title": params.get("title", ""),
        "lock_audio": params.get("lock_audio", False),
    }
    plan, ts, moves, titles = camera.geometry(cfg, info)
    audit = director.audit_motion(ts, moves, track, info, plan)
    if grip_log:
        audit["grip_room"] = grip_log
    if light_fallback:
        audit["light_fallback"] = "兼容构图使用整幅现场调色，未应用 concert 分区灯光和灯光节点"
    if session and titles and custom.get("caption_style", "concert") == "concert":
        from performance_type import place

        layout = place(
            titles,
            take,
            ts,
            moves,
            body,
            info["upright"],
            custom.get("caption_y"),
            params.get("caption_align", "auto"),
        )
        cfg["caption_align"] = layout["align"]
        cfg["stage"]["caption_y"] = layout["height"]
        audit["caption_layout"] = layout
        store(work / "caption-layout.json", layout)
    edge = clearance(ts, moves, faces, body, info["upright"])
    edge["detector"] = detector
    audit["pose"] = {k: len(v) if isinstance(v, list) else v for k, v in edge.items()}
    store(work / "clearance.json", edge)
    store(work / "motion.json", audit)
    store(work / "camera.json", cfg)
    return cfg, track, audit, observations


def stem_data(src, info, work, cache, scope):
    # Cached audio is accepted only with a manifest and sample-identical source.
    files = ["source.wav", "vocals.wav", "bed.wav"]
    if cache:
        folder = Path(cache)
        tag = load(folder / "inputs.json")
        need(
            tag["scope"] == list(scope) and tag["sha256"] == rt.sha(src),
            "缓存原片或时间范围不一致",
        )
        need(
            all(rt.sha(folder / n) == tag["files"][n] for n in files),
            "缓存分轨已被修改",
        )
    else:
        folder = work / "stems"
        listening.analyze(
            Namespace(action="split", source=src, span=scope, stream=None, out=folder)
        )
        store(
            folder / "inputs.json",
            {
                "scope": scope,
                "sha256": rt.sha(src),
                "files": {n: rt.sha(folder / n) for n in files},
            },
        )
    tracks = []
    for name in files:
        v, sr = sf.read(local(folder / name), always_2d=True, dtype="float32")
        need(v.shape[1] == 2 and sr == RATE and np.isfinite(v).all(), "分轨格式有误")
        tracks.append(v)
    x, v, y = tracks
    need(
        x.shape == v.shape == y.shape and np.max(abs(x - (v + y))) < 2e-6,
        "分轨回加未还原该原片",
    )
    if cache:
        need(np.array_equal(x, read(src, scope)), "分轨源与当前原片不同")
    return v, y


def draft(song, data, out):
    if not song:
        return
    defaults = {
        "xhs": {"title": f"《{song}》翻唱", "text": "", "tags": ["翻唱"]},
        "douyin": {"text": f"唱了一段《{song}》。", "tags": ["翻唱"]},
    }
    lines = []
    need(
        isinstance(data, dict) and set(data) <= set(defaults),
        "文案只接受 xhs 和 douyin",
    )
    for platform, name in (("xhs", "小红书"), ("douyin", "抖音")):
        fields = data.get(platform, defaults[platform])
        keys(fields, "title text tags")
        checked = check_copy(platform, fields, song)
        lines.extend([name, checked["title"], checked["body"], ""])
    (out / "文案草稿.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def build(a):
    from run_check import record

    src = local(a.source)
    info = probe(src)
    brief = load(a.brief) if a.brief else {}
    keys(
        brief,
        "song_range take title shots box protect captions sound stage grade cover copy listen_marks portrait visual opening credit caption_align",
    )
    if getattr(a, "visual", None):
        brief["visual"] = a.visual
    need(brief.get("visual", "auto") in ("performance", "classic", "auto"), "未知画面模式")
    need(brief.get("opening", "brush") in ("brush", "serif", "none"), "片头可选 brush、serif、none")
    need(brief.get("caption_align", "auto") in ("auto", "center", "left"), "未知字幕对齐方式")
    need("video" in info and len(info["audio"]) == 1, "需单机位、单音轨的本地录像")
    need(
        abs(info["audio"][0]["relative_start_s"]) <= 0.001,
        "先校准音轨起点，再生成同步竖片",
    )
    need(not (a.span and "take" in brief), "选段只填一处")
    duration = min(
        float(info["video"].get("duration", info["duration"])),
        float(info["audio"][0].get("duration", info["duration"])),
        info["duration"],
    )
    song = window(brief.get("song_range"), duration)
    selected = a.span or brief.get("take")
    scope = window(selected, duration) if selected else song
    need(
        song[0] <= scope[0] < scope[1] <= song[1] and scope[1] - scope[0] <= 360,
        "按一首歌圈选，自动分析一次最多六分钟",
    )
    need(
        selected
        or not any(k in brief for k in ("shots", "protect", "captions"))
        and not any(k in brief.get("sound", {}) for k in ("edits",)),
        "指定时码前先锁定 take，避免套用错误时间轴",
    )
    title = a.song or brief.get("title", "")
    if a.song and brief.get("title"):
        need(a.song == brief["title"], "两处歌名不一致")
    from beauty import portrait_settings

    if getattr(a, "portrait", None):
        brief["portrait"] = {**brief.get("portrait", {}), "backend": a.portrait}
    portrait_settings(brief.get("portrait", {}))
    lock = getattr(a, "lock_audio", None)
    if lock:
        need(
            selected
            and not any(
                getattr(a, k, None)
                for k in (
                    "audio_only",
                    "cache",
                    "quality",
                    "pitch_engine",
                    "verify_host",
                    "reference",
                    "index",
                    "library",
                )
            )
            and not brief.get("sound"),
            "锁音需指定 take 或 --range，不能同时分轨、调音、引用参考或只导出音频",
        )
        brief["lock_audio"] = True
    brief["title"] = title
    package = newdir(a.out)
    work = newdir(package / "work")
    output = newdir(package / "preview")
    store(work / "input.json", info)
    if not lock:
        voice, bed = stem_data(src, info, work, a.cache, scope)
    if selected:
        options = []
        span = scope
    else:
        options = phrases(voice, bed, live=brief.get("visual", "auto") != "classic")
        for opt in options:
            opt["take"] = [scope[0] + v for v in opt["take"]]
        span = options[0]["take"]
    take = clock(info, *span)
    brief = snap_visual_boundaries(brief, span, take)
    store(
        work / "selection.json",
        {
            "take": take,
            "candidates": options,
            "clock": "原片秒。自动候选按人声、间隙和伴奏对比估计。arc 只供定位复听，需核对人物、断句和现场回应。",
        },
    )
    start = round(take[0] * RATE) - round(scope[0] * RATE)
    n = round((take[1] - take[0]) * RATE)
    if lock:
        import locked_cut

        master = local(lock)
        # Use the approved soundtrack only for phrase timing. The muxer copies the original packets.
        proof = locked_cut.verify(
            master,
            src,
            {
                "source_seconds": take,
                "fps": info["video"]["avg_frame_rate"],
                "frames": round(
                    (take[1] - take[0]) * float(Fraction(info["video"]["avg_frame_rate"]))
                ),
                "seconds": take[1] - take[0],
            },
        )
        store(work / "locked.json", proof)
        lead = read(master)[:n]
        sound = {"quality": "locked", "voices": [{"moves": []}], "warnings": []}
    else:
        need(
            start >= 0 and start + n <= len(voice),
            "原片音轨未覆盖完整选区，换一个自然收尾",
        )
        lead, backing = voice[start : start + n], bed[start : start + n]
    audio = dict(brief.get("sound", {}))
    if getattr(a, "quality", None):
        audio["quality"] = a.quality
    if getattr(a, "pitch_engine", None):
        audio["pitch_engine"] = a.pitch_engine
    if getattr(a, "verify_host", False):
        audio["verify_host"] = True
    if not lock:
        master, sound = process_take(lead, backing, take[0], audio, work)
    store(work / "sound-settings.json", audio)
    reference_summary = None
    if a.reference or a.library or a.index:
        ref_args = Namespace(**vars(a))
        ref_args.span = take
        ref_args.context = song if not selected or "song_range" in brief else take
        ref_args.isolate = True
        ref_args.live_stem = (Path(a.cache) if a.cache else work / "stems") / "vocals.wav"
        ref_args.origin = scope[0]
        ref_args.song = title
        ref_args.out = work / "private-reference"
        try:
            analysis = reference.analyze(ref_args)
            reference_summary = {
                "status": analysis["status"],
                "frames": analysis["frame_count"],
                "review_fraction": analysis["review_fraction"],
            }
        except (OSError, ValueError) as e:
            reference_summary = {"status": "unavailable", "reason": str(e)}
        store(work / "reference-status.json", reference_summary)
    if getattr(a, "audio_only", False):
        delivery = output / "无损母带.wav"
        sf.write(delivery, sf.read(master, dtype="float32")[0], RATE, subtype="PCM_24")
        result = {
            "status": "review",
            "take": take,
            "quality": sound["quality"],
            "master": str(master),
            "lossless": str(delivery),
            "samples": n,
            "pitch_edits": len(sound["voices"][0]["moves"]),
            "review": sound.get("warnings", []),
        }
        result["reference"] = reference_summary
        result["title"] = title
        store(work / "result.json", result)
        store(work / "reproduction.json", record(src, brief, work, result))
        return result
    recipe, track, motion, observations = select_motion(
        src, info, song, take, brief, work, lead, master
    )
    chosen = brief.get("cover", {})
    planned = None
    fps = float(Fraction(info["video"]["avg_frame_rate"]))
    stills = capture_in_take(chosen, recipe, fps)
    if recipe["visual"] == "performance" and "at" not in chosen:
        from performance_cover import moments

        planned = moments(chosen, observations[0], take, fps)
        stills = dict.fromkeys(planned[2])
    result = camera.camera(
        Namespace(recipe=work / "camera.json", action="render", out=work / "film", stills=stills),
        observations,
    )
    movie = output / "竖屏试片.mp4"
    Path(result["review"]).rename(movie)
    result["review"] = str(movie)
    store(work / "film/plan.json", result)
    measured = qc.check(
        Namespace(film=movie, source=src, start=take[0], stream=None, master=master)
    )
    if sound["voices"][0]["moves"]:
        # Pitch edits can decorrelate sustained notes. Preserve original warnings and
        # cross-check untreated time with a true no-pitch pass and a band envelope.
        control = sf.read(work / "mix.wav")[0]
        measured["unpitched_vs_source"] = qc.offsets(control, read(src, take), 1.0)
        measured["edited_envelope"] = qc.edit_sync(
            control, read(movie), measured["original"]["over_5ms_or_reversed"]
        )
    store(work / "qc.json", measured)
    need(not measured["errors"], "成片技术检查失败，请查看 work/qc.json")
    if motion.get("light_fallback"):
        result["alerts"].append(motion["light_fallback"])
    if motion.get("grip_room"):
        marks = "、".join(f"{m['film_s']:.2f}" for m in motion["grip_room"])
        result["alerts"].append(f"根据握姿给话筒预留空间，复看成片第 {marks} 秒附近的麦尾和手势")
    if motion["out_of_frame"] or motion["review_times"]:
        result["alerts"].append("主体靠近画边，请按 work/motion.json 核对动作和右侧遮挡")
    if any(motion["pose"].get(k) for k in ("face_review", "hand_review", "wide_feet_out")):
        result["alerts"].append("按 work/clearance.json 复看脸、手势和宽景边界")
    if not motion["pose"]["body_samples"]:
        result["alerts"].append("未取得可靠姿态，请人工复看四肢和话筒")
    for voice_log in sound["voices"]:
        for edit in voice_log["moves"]:
            for detail in edit["listen_again"]:
                result["alerts"].append(f"成片 {edit['start']:.2f} 秒，{detail}")
    cover_recipe = {**recipe, "fps": Fraction(result["fps"])}
    if planned is not None:
        from performance_cover import covers as concert_covers

        cover = concert_covers(info, cover_recipe, planned, title, work, observations, stills)
    else:
        if "at" not in chosen:
            scope_for_cover = song if not selected or "song_range" in brief else take
            candidate = nominate(src, info, scope_for_cover, take, track, work)
            chosen = {**candidate, **chosen}
        cover = covers(src, info, track, cover_recipe, chosen, title, work, stills=stills)
        cover["auto"] = "at" not in brief.get("cover", {})
    for key in ("xhs", "douyin"):
        (work / (key + ".jpg")).rename(
            output / ("小红书封面.jpg" if key == "xhs" else "抖音封面.jpg")
        )
    draft(title, brief.get("copy", {}), output)
    from listen_studio import auto

    try:
        player = None if lock else auto(work, output, title, brief, take, sound)
    except ValueError as error:
        player = None
        sound.setdefault("warnings", []).append("未生成三版试听。" + str(error))
    result = {
        "status": "review",
        "film": str(movie),
        "player": player,
        "take": take,
        "frames": result["frames"],
        "motion": motion,
        "portrait": result.get("portrait"),
        "visual": recipe["visual"],
        "lighting": result.get("session_light", result.get("light")),
        "edge_review": result.get("edge_review"),
        "locked_aac": result.get("locked", {}).get("aac"),
        "master": str(master),
        "quality": sound["quality"],
        "title": title,
        "technical": measured["status"],
        "review": result["alerts"] + measured["review"] + sound.get("warnings", []),
        "pitch_edits": len(sound["voices"][0]["moves"]),
        "captions": len(recipe["captions"]),
        "reference": reference_summary,
        "cover": cover,
        "drafts": bool(title),
        "note": "自动试片需完整听看。仅按审过的控制点校音和排字。参考只供比对，未混入，未投稿。",
    }
    store(work / "result.json", result)
    store(work / "reproduction.json", record(src, brief, work, result))
    return result
