"""Phrase-specific corrections on provided isolated vocals. No snapping to a scale."""

import base64
import io
import math

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from listening import octave_edges, pitched
from scipy import ndimage as ndi
from scipy import signal
from scipy.interpolate import PchipInterpolator
from studio import BASE, RATE, dump, load, local, need, newdir, read, seconds


def scalar(x, lo, hi):
    x = float(x)
    need(math.isfinite(x) and lo <= x <= hi, f"值 {x} 超出当前处理范围 {lo}…{hi}")
    return x


def amp(db):
    return 10 ** (db / 20)


def keys(obj, allowed):
    need(isinstance(obj, dict), "需要 JSON 对象")
    extra = set(obj) - set(allowed.split())
    need(not extra, "存在未识别的配置 " + str(sorted(extra)))


def knots(rows, lo, hi, bound, strict=False):
    need(isinstance(rows, list) and rows, "控制点不能为空")
    need(all(isinstance(k, list) and len(k) == 2 for k in rows), "控制点应为 [秒,值]")
    t = np.array([seconds(k[0]) for k in rows])
    vals = np.array([scalar(k[1], -bound, bound) for k in rows])
    need(np.all(np.diff(t) > 0) and t[0] >= lo and t[-1] <= hi, "控制点时间必须递增且在对应区间内")
    if strict:
        need(t[0] > lo and t[-1] < hi, "音高校正点放在元音内部，两端自动归零")
    return t, vals


def correct(x, moves, stereo=False, *, validate_only=False):
    import parselmouth as pm
    from parselmouth.praat import call

    out = x.copy()
    end = 0.0
    audit = []
    for step in moves:
        keys(step, "start end curve floor ceiling solo why shape")
        a, b = seconds(step["start"]), seconds(step["end"])
        need(
            step.get("solo") is True and isinstance(step.get("why"), str) and step["why"].strip(),
            "校音只接受听审后确认的单一声线，请写清依据",
        )
        need(end <= a < b <= len(x) / RATE + 1e-8 and b - a >= 0.12, "校音区间重叠、越界或过短")
        end = b
        f0 = scalar(step.get("floor", 75), 40, 650)
        f1 = scalar(step.get("ceiling", 750), f0 + 20, 1800)
        t, values = knots(step["curve"], a, b, 100, True)
        shape = step.get("shape", "linear")
        need(shape in ("pchip", "linear"), "shape 只接受 pchip 或 linear")
        block_times = np.r_[a, t, b]
        block_offsets = np.r_[0, values, 0]
        arc = (
            PchipInterpolator(block_times, block_offsets, extrapolate=False)
            if shape == "pchip"
            else None
        )
        if not values.any():
            continue  # A zero correction must be a sample-identical bypass.
        i = max(0, round((a - 0.24) * RATE))
        j = min(len(x), round((b + 0.24) * RATE))
        z = x[i:j]
        mono = z.mean(axis=1)
        start = i / RATE

        def sample(y, f0=f0, f1=f1, start=start, a=a, b=b):
            ts, hz, _ = pitched(y, f0, f1)
            pos = ts + start
            return hz[(hz > 0) & (pos >= a) & (pos <= b)]

        before = sample(mono)
        selection_t, selection_hz, strength = pitched(mono, f0, f1)
        jumps = [t + start for t in octave_edges(selection_t, selection_hz) if a <= t + start <= b]
        need(
            not jumps,
            f"校音范围内疑似八度突跳 {jumps[:4]}。先复核断点两侧的谐波间距、缩窄合理音域或旁路此处。",
        )
        need(len(before) >= max(8, (b - a) * 65), "稳定有声证据不足，撤回此处校音并重新定位")
        if validate_only:
            # Check the singer and interval here; period-splice constraints belong only
            # to the linked renderer. A short, small shift may need another renderer.
            valid = (selection_hz > 0) & (strength > 0.56)
            inside = (selection_t + start > a) & (selection_t + start < b)
            need(inside.any() and np.mean(valid[inside]) >= 0.76, "校音缺少连续的单声线")
            good = selection_t[valid & inside] + start
            need(np.diff(np.r_[a, good, b]).max() < 0.06, "稳定音中断，保留原声")
            audit.append({"start": a, "end": b, "why": step["why"], "shape": shape})
            continue
        if stereo:
            from acoustics import linked

            def offset(pos, arc=arc, block_times=block_times, block_offsets=block_offsets):
                return arc(pos) if arc is not None else np.interp(pos, block_times, block_offsets)

            linked_output = linked(
                z, selection_t + start, selection_hz, strength, a, b, offset, start
            )
            out[i:j] += linked_output - z
            y = linked_output.mean(axis=1)
        else:
            src = pm.Sound(mono.astype("float64"), sampling_frequency=RATE)
            manip = call(src, "To Manipulation", 0.005, f0, f1)
            orig = call(manip, "Extract pitch tier")
            tier = call("Create PitchTier", "correction", 0.0, len(mono) / RATE)
            for n in range(1, call(orig, "Get number of points") + 1):
                time = call(orig, "Get time from index", n)
                hz = call(orig, "Get value at index", n)
                pos = time + start
                cent = (
                    (float(arc(pos)) if a < pos < b else 0.0)
                    if arc is not None
                    else np.interp(pos, block_times, block_offsets)
                )
                call(tier, "Add point", time, hz * 2 ** (cent / 1200))
            call([tier, manip], "Replace pitch tier")
            y = (
                call(manip, "Get resynthesis (overlap-add)")
                .values[0][: len(mono)]
                .astype("float32")
            )
            need(len(y) == len(mono), "校音改变时间长度，禁止写回")
            times = np.arange(len(y)) / RATE + start
            blend = np.clip(np.minimum(times - a, b - times) / 0.055, 0, 1)
            blend = (blend**2 * (3 - 2 * blend)).astype("float32")

            def power(s):
                return np.maximum(0.0, ndi.uniform_filter1d(s * s, 4201)) + 1e-7

            y *= np.sqrt(power(mono) / power(y)).clip(0.91, 1.10)
            out[i:j] += blend[:, None] * ((y - mono)[:, None] - 0.68 * (z - mono[:, None]))
        after = sample(out[i:j].mean(axis=1))
        need(len(after) >= 8 and np.isfinite(y).all(), "修后音高不可复核，已停止本次处理")

        # Compare steady vowel shape rather than a single cent reading.
        def spread(freq):
            cents = 1200 * np.log2(freq / np.median(freq))
            return round(float(np.percentile(cents, 90) - np.percentile(cents, 10)), 1)

        original_span, updated_span = spread(before), spread(after)
        concerns = []
        if original_span >= 14 and updated_span < 0.65 * original_span:
            concerns.append("起伏收窄，检查是否把颤动、滑入或发力感压没了")
        if updated_span > max(original_span * 1.5, original_span + 25):
            concerns.append("起伏明显扩大，检查介入过量、辅音或换声是否被带入")
        if max(original_span, updated_span) > 900:
            concerns.append("跨度接近八度，核对谐波间距、前后连续性与音区，勿直接采纳")
        audit.append(
            {
                "start": a,
                "end": b,
                "why": step["why"],
                "shape": shape,
                "span_before_after_cents": [original_span, updated_span],
                "listen_again": concerns,
                "measured_median_change_cents": round(
                    float(1200 * np.log2(np.median(after) / np.median(before))), 1
                ),
            }
        )
    return out, audit


def process(x, c):
    y = x.copy()
    if c.get("highpass_hz"):
        freq = scalar(c["highpass_hz"], 20, 200)
        y = signal.sosfilt(
            signal.butter(2, freq, btype="highpass", fs=RATE, output="sos"), y, axis=0
        ).astype("float32")
    for f, q, g in c.get("eq", []):
        w = 2 * np.pi * scalar(f, 24, 19000) / RATE
        al = np.sin(w) / (2 * scalar(q, 0.15, 15))
        z = -2 * np.cos(w)
        k = amp(scalar(g, -12, 12) / 2)
        y = signal.lfilter(
            [1 + al * k, z, 1 - al * k], [1 + al / k, z, 1 - al / k], y, axis=0
        ).astype("float32")
    for lower, upper, threshold, maximum in c.get("dynamic_bands", []):
        lo = scalar(lower, 40, 17000)
        hi = scalar(upper, lo + 10, 21000)
        h = signal.sosfiltfilt(
            signal.butter(2, [lo, hi], fs=RATE, btype="bandpass", output="sos"), y, axis=0
        ).astype("float32")
        lv = 10 * np.log10(ndi.uniform_filter1d((h * h).mean(axis=1), 1681).clip(min=1e-10))
        reduction = ndi.uniform_filter1d(
            ((lv - scalar(threshold, -80, 0)) * 0.5).clip(0, scalar(maximum, 0, 10)), 961
        )
        y += h * (amp(-reduction)[:, None] - 1)
    if "ride" in c:
        t, g = knots(c["ride"], 0, len(y) / RATE, 36)
        y *= amp(np.interp(np.arange(len(y)) / RATE, t, g))[:, None]
    # Only process marked phrases. Crossfade the effect, not adjacent performance takes.
    last_end = 0
    for window in c.get("sections", []):
        keys(window, "range fade gain_db eq dynamic_bands why")
        lo, hi = (round(seconds(k) * RATE) for k in window["range"])
        need(
            last_end <= lo < hi <= len(y)
            and isinstance(window.get("why"), str)
            and window["why"].strip(),
            "分段处理时间越界、重叠或缺少听审依据",
        )
        last_end = hi
        ramp = round(scalar(window.get("fade", 0.06), 0.005, 2) * RATE)
        need(hi - lo >= ramp * 2, "效果淡入和淡出必须放在本区间内部")
        left = max(0, lo - round(0.24 * RATE))
        right = min(len(y), hi + round(0.24 * RATE))
        cfg = {k: window[k] for k in ("gain_db", "eq", "dynamic_bands") if k in window}
        need(cfg, "分段未指定处理")
        wet = process(y[left:right], cfg)[lo - left : hi - left]
        gain = np.ones(hi - lo, dtype=np.float32)
        gain[:ramp] = np.sin(np.linspace(0, np.pi / 2, ramp)) ** 2
        gain[-ramp:] = gain[:ramp][::-1]
        y[lo:hi] += gain[:, None] * (wet - y[lo:hi])
    return y * amp(scalar(c.get("gain_db", 0), -60, 24))


def level(x, target):
    need(len(x) >= RATE * 0.5, "片段过短，无法比较响度")
    lu = float(pyln.Meter(RATE).integrated_loudness(x))
    need(math.isfinite(lu) and lu > -64, "静音或输入电平过低，先核对音轨")
    return x * amp(target - lu)


def mix(args):
    path = local(args.recipe)
    c = load(path)
    keys(c, "bed voices ambience support lufs")
    root = path.parent

    def track(t):
        f = local(root / t["path"])
        need(f.suffix.lower() in (".wav", ".flac", ".aif", ".aiff"), "用已对齐的无损 PCM 轨")
        info = sf.info(f)
        need(info.samplerate == RATE and info.channels in (1, 2), "先准备 48kHz 单声道或双声道分轨")
        x = sf.read(f, dtype="float32", always_2d=True)[0]
        need(len(x) > RATE * 0.5 and np.isfinite(x).all(), "检查分轨时长和异常数值")
        return x if x.shape[1] == 2 else np.repeat(x, 2, axis=1)

    shared = "path gain_db ride eq dynamic_bands highpass_hz sections"
    cbed = c["bed"]
    keys(cbed, shared + " origin sync_checked vocal_content")
    need(cbed["origin"] in ["residual", "isolated", "replacement"], "伴奏来源不明确")
    if cbed["origin"] != "residual":
        need(
            cbed.get("sync_checked") is True
            and cbed.get("vocal_content") in ("instrumental", "harmony", "intentional_pad"),
            "外部轨要先核对同步，区分纯器乐、和声、需保留的垫音或未排除的导唱",
        )
    b = process(track(cbed), cbed)
    paths = {local(root / cbed["path"])}

    def unique(t):
        p = local(root / t["path"])
        need(p not in paths, "有文件被重复使用，先排除重复伴奏或人声")
        paths.add(p)
        z = track(t)
        need(z.shape == b.shape, "分轨时长不同，先对齐，不自动填空、截断或变速")
        return z

    if "support" in c:
        backing = c["support"]
        keys(backing, shared + " role sync_checked")
        need(
            cbed.get("vocal_content") in (None, "instrumental"),
            "伴奏已带垫音，不再重复叠入同一声部",
        )
        need(
            backing.get("role") in ("harmony", "intentional_pad")
            and backing.get("sync_checked") is True
            and "ride" in backing,
            "单独垫音需注明用途、确认同步并按句安排音量",
        )
        b += process(unique(backing), backing)
    if "ambience" in c:
        amb = c["ambience"]
        keys(amb, shared + " isolated")
        need(amb.get("isolated") is True, "禁止把整条相机原声作为环境轨重复叠入")
        b += process(unique(amb), amb)
    final = b.copy()
    log = []
    need(isinstance(c["voices"], list) and c["voices"], "缺人声轨")
    for voice in c["voices"]:
        keys(voice, shared + " role kind edits stereo_locked")
        need(
            voice.get("kind") in ("solo_mic", "vocal_group")
            and isinstance(voice.get("role"), str)
            and voice["role"].strip(),
            "须明确独立麦或分离人声组",
        )
        x = unique(voice)
        edits = voice.get("edits", [])
        tuned, history = correct(x, edits, voice.get("stereo_locked", False))
        b += process(x, voice)
        final += process(tuned, voice)
        log.append({"role": voice["role"], "moves": history})
    target = scalar(c.get("lufs", -14.5), -30, -9)
    tracks = [level(z, target) for z in [b, final]]
    from scipy.signal import resample_poly

    peaks = [float(np.max(np.abs(resample_poly(x, 4, 1, axis=0)))) for x in tracks]
    trim = min(1, amp(-1.8) / max(peaks))
    d = newdir(args.out)
    for name, z in zip(["mix", "polished"], tracks):
        sf.write(d / (name + ".wav"), z * trim, RATE, subtype="FLOAT")
    report = {
        "samples": len(b),
        "LUFS_after_shared_trim": round(float(target + 20 * np.log10(trim)), 2),
        "voices": log,
        "note": "两版各自归一到目标响度，再共同留真峰余量。全局增益可能不同。听审后单独制作成片母带。整段未做自动限幅、时间剪切或自动纠音。",
    }
    (d / "audit.json").write_text(dump(report))
    return report


def conform(a):
    """Read approved time knots. Never synthesize absent source material."""
    recipe = local(a.recipe)
    cfg = load(recipe)
    keys(cfg, "backing take anchors sync_checked")
    need(cfg.get("sync_checked") is True, "请先听审确认同版伴奏及各处时标")
    lo, hi = map(seconds, cfg["take"])
    need(hi > lo, "选区必须递增")
    points = np.array([[seconds(x), seconds(y)] for x, y in cfg["anchors"]])
    need(len(points) >= 2, "至少标注两处已确认的瞬态")
    src, bed = points.T
    need(np.all(np.diff(src) > 0) and np.all(np.diff(bed) > 0), "匹配时标不能倒序或重复")
    need(src[0] <= lo and hi <= src[-1], "确认时标必须覆盖整段，不外推")
    rates = np.diff(bed) / np.diff(src)
    need(np.all(np.abs(rates - 1) <= 0.003), "速度差过大。先排除跳段、错误编曲或错锚，另作保调处理")
    data = read(recipe.parent / cfg["backing"])
    need(bed[-1] * RATE <= len(data) + 0.001, "匹配点超出已有伴奏，不能补齐缺少内容")
    length = round((hi - lo) * RATE)
    need(length > 0, "无有效采样")
    out = np.empty((length, 2), dtype="float32")
    # Catmull-Rom sample interpolation, not a linear fade between takes.
    for start in range(0, length, 3 * RATE):
        end = min(length, start + 3 * RATE)
        pos = np.interp(lo + np.arange(start, end) / RATE, src, bed) * RATE
        idx = np.floor(pos).astype("int64")
        need(idx.min() >= 0 and idx.max() < len(data), "偏移越过音轨边界")
        t = (pos - idx).astype("float32")[:, None]
        l, b, c, r = (data[np.clip(idx + j, 0, len(data) - 1)] for j in (-1, 0, 1, 2))
        out[start:end] = b + 0.5 * t * (
            (c - l) + t * ((2 * l - 5 * b + 4 * c - r) + t * (3 * (b - c) + r - l))
        )
    d = newdir(a.out)
    dest = d / "aligned.wav"
    sf.write(dest, out, RATE, subtype="FLOAT")
    return {
        "path": str(dest),
        "samples": length,
        "origin_s": lo,
        "max_clock_shift_cents": round(float(np.max(abs(1200 * np.log2(rates)))), 3),
        "note": "仅细微校时，未做音调补偿、内容分离或声部审核。复听后才混音。",
    }


def compare(a):
    start, end = a.span
    need(1 <= end - start <= 30, "选择同一句 1 至 30 秒片段")
    paths = [local(p) for p in a.files]
    count = len(paths)
    need(2 <= count <= 5, "试听需要 2 至 5 条同起点文件")
    need(
        count < 5 or getattr(a, "labels", None),
        "五轨必须指明确切标签，勿混淆上版、未修对照与原唱参考",
    )
    tags = (
        getattr(a, "labels", None)
        or {
            2: ["上一版", "候选"],
            3: ["原声", "只混音", "加修音"],
            4: ["原声", "只混音", "上版修音", "本轮细修"],
        }[count]
    )
    tags = [t.strip() for t in tags]
    need(
        len(tags) == count
        and len(set(tags)) == count
        and all(0 < len(t) <= 16 and t.isprintable() for t in tags),
        "试听标签须与版本一一对应，互不重复且不超过 16 字",
    )
    labels = [chr(65 + i) + " " + t for i, t in enumerate(tags)]
    tracks = [read(p, a.span) for p in paths]
    length = round((end - start) * RATE)
    need(all(abs(len(x) - length) <= 2 for x in tracks), "有音轨缺头或少尾，先对齐")
    n = min(map(len, tracks))
    # All versions share the same brief edge ramps so looping introduces no clicks.
    edge = round(0.025 * RATE)
    taper = np.sin(np.linspace(0, np.pi / 2, edge)) ** 2
    wav = []
    for track in tracks:
        z = track[:n].copy()
        z[:edge] *= taper[:, None]
        z[-edge:] *= taper[::-1, None]
        wav.append(level(z, -18))
    trim = min(1, amp(-2) / max(np.max(abs(z)) for z in wav))
    encoded = []
    for z in wav:
        buf = io.BytesIO()
        sf.write(buf, z * trim, RATE, format="WAV", subtype="PCM_16")
        encoded.append(base64.b64encode(buf.getvalue()).decode())
    template = (BASE / "listen.html").read_text()
    dest = newdir(a.out) / "试听.html"
    import json

    names = json.dumps(labels, ensure_ascii=True).replace("<", r"\u003c")
    dest.write_text(template.replace("AUDIO_JSON", dump(encoded)).replace("LABELS_JSON", names))
    return {
        "path": str(dest),
        "labels": labels,
        "samples": n,
        "preview_LUFS": round(float(-18 + 20 * np.log10(trim)), 2),
        "note": "同时间轨切换。文件内含录音，不自动分享。",
    }
