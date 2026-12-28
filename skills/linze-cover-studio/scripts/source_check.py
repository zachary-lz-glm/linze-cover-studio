"""Read-only stem bookkeeping on a common pre-limiter timeline; no audio is emitted."""

from contextlib import ExitStack

import numpy as np
import soundfile as sf
from scipy import signal
from studio import RATE, local, need, window


def stereo(stream, start, size):
    stream.seek(start)
    block = stream.read(size, always_2d=True, dtype="float64")
    need(len(block) == size and np.isfinite(block).all(), "分轨缺失、截短或包含无效样本")
    return np.repeat(block, 2, axis=1) if block.shape[1] == 1 else block


def rms_db(x):
    power = float(np.mean(x * x))
    return None if power < 1e-14 else round(10 * np.log10(power), 3)


def likeness(a, b):
    # Signed lag is only a diagnostic. Similarity alone does not identify the singer.
    x = a.mean(axis=1)
    y = b.mean(axis=1)
    x = x - x.mean()
    y = y - y.mean()
    scale = np.linalg.norm(x) * np.linalg.norm(y)
    if scale < 1e-8:
        return None
    half = min(len(x) // 4, round(RATE * 0.04))
    corr = (
        signal.correlate(x, y, mode="full", method="fft")[len(x) - 1 - half : len(x) + half] / scale
    )
    j = int(np.argmax(abs(corr)))
    return {
        "correlation": round(float(corr[j]), 4),
        "lag_ms": round(float(1000 * (j - half) / RATE), 3),
    }


def bus_check(a):
    names = ["mix", "lead", "music", "room", "pad", "reference"]
    paths = {n: local(getattr(a, n)) for n in names if getattr(a, n, None)}
    need(len(set(paths.values())) == len(paths), "同一文件承担多种角色，请先核对声源")
    with ExitStack() as stack:
        tracks = {name: stack.enter_context(sf.SoundFile(src)) for name, src in paths.items()}
        need(
            all(
                t.samplerate == RATE
                and t.channels in (1, 2)
                and t.subtype.startswith(("PCM_", "FLOAT", "DOUBLE"))
                for t in tracks.values()
            ),
            "各路需要同一时钟的 48kHz 无损分轨",
        )
        duration = min(len(t) / RATE for t in tracks.values())
        start, end = window(a.span, duration)
        need(0.12 <= end - start <= 90, "分段复核，每段 0.12 至 90 秒")
        i = round(start * RATE)
        size = round(end * RATE) - i
        parts = {k: stereo(track, i, size) for k, track in tracks.items()}
    mix = parts.pop("mix")
    ref = parts.pop("reference", None)
    residual = mix - sum(parts.values())
    err = float(np.max(abs(residual)))
    report = {
        "range": [start, end],
        "sum_of": list(parts),
        "status": "measured" if err <= 1e-6 else "review",
        "max_abs_residual": err,
        "rms_dbfs": {k: rms_db(v) for k, v in parts.items()},
        "note": "只核对指定窗口、已处理分轨与限幅前预混的一致性。不能证明分离无串音或身份。参考只读，不加入求和。",
    }
    if ref is not None and "pad" in parts:
        report["pad_reference"] = likeness(parts["pad"], ref)
        report["caution"] = (
            "垫音与参考分离人声的相关性受时钟、乐器残留和时段影响。数值高时单听主唱、垫音和静音垫音版，不给声纹归属结论。"
        )
    return report
