"""Find stable interchannel delay on the detail band of a solo microphone pair."""

import numpy as np
from scipy import signal

from studio import RATE, need


def assess(x):
    need(x.ndim == 2 and x.shape[1] == 2 and len(x) > 0.45 * RATE, "需要双声道样本")
    y = signal.sosfilt(
        signal.butter(3, [1450, 6600], fs=RATE, btype="bandpass", output="sos"), x, axis=0
    )
    size = min(len(y), RATE)
    power = np.array([np.mean(y[k : k + size] ** 2) for k in range(0, len(y) - size + 1, size)])
    data = []
    for j, p in enumerate(power):
        if p < max(1e-10, power.max() * 0.014):
            continue
        l, r = y[j * size : (j + 1) * size].T
        d = np.linalg.norm(l) * np.linalg.norm(r)
        if d < 1e-7:
            continue
        cc = signal.correlate(l, r, method="fft")[size - 1 - 24 : size + 24] / d
        data.append((cc.argmax() - 24, cc[24], cc.max()))
    result = {
        "eligible_windows": len(data),
        "applied_samples": 0,
        "rate": RATE,
        "band_hz": [1450, 6600],
    }
    if data:
        estimates, baseline, optimum = np.array(data).T
        lag = int(np.rint(np.median(estimates)))
        support = np.mean(abs(estimates - lag) <= 1)
        before, best = map(float, [np.median(baseline), np.median(optimum)])
        result.update(
            median_lag=int(lag),
            consistent=round(float(support), 3),
            correlation=round(before, 3),
            best_correlation=round(best, 3),
        )
        if (
            len(data) >= 4
            and 1 <= abs(lag) <= 14
            and support >= 0.82
            and best > 0.54
            and best - before > 0.20
            and before > -0.7
        ):
            result["applied_samples"] = lag
    return result


def aligned(x, apply):
    info = assess(x)
    lag = info["applied_samples"]
    if not apply or not lag:
        info["applied_samples"] = 0
        return x, info
    # Keep left on the camera clock. Shift right, never roll the end into the beginning.
    y = x.copy()
    if lag < 0:
        y[:lag, 1] = x[-lag:, 1]
        y[lag:, 1] = x[-1, 1]
    else:
        y[lag:, 1] = x[:-lag, 1]
        y[:lag, 1] = x[0, 1]
    # Reject any solution which hurts broadband mono compatibility.
    energy = lambda z: float(np.mean(z.mean(axis=1, dtype=float) ** 2))
    after = assess(y)
    if energy(y) < 0.98 * energy(x) or after.get("correlation", -1) < info["correlation"] + 0.15:
        info.update(applied_samples=0, rejected=True)
        return x, info
    info["after_correlation"] = after["correlation"]
    return y, info
