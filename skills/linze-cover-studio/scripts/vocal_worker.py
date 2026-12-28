"""Run the unmodified Smule, FCPE and TorchCREPE releases in a separate local process."""

import hashlib
import json
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
import torchaudio
import voicekit as assets
from scipy import signal


def extract_pitch(mid, fc, audit):
    mono = signal.resample_poly(mid, 1, 3).astype("float32")
    x = torch.from_numpy(np.ascontiguousarray(mono))[None]
    grid = np.arange(0, len(mid), 480) / 48000.0
    hz = fc.infer(x, 16000, interp_uv=False).flatten().cpu().numpy()
    frame = np.rint(grid / (fc.get_hop_size_ms() / 1000)).astype(int)
    if abs(len(hz) - frame[-1] - 1) > 2 or not np.isfinite(hz).all():
        raise ValueError("FCPE 时间轴或模型结果异常")
    values = {"fcpe": hz[frame.clip(0, len(hz) - 1)]}
    if audit:
        import torchcrepe

        f, p = torchcrepe.predict(
            x,
            16000,
            160,
            65,
            650,
            model="tiny",
            batch_size=256,
            device="cpu",
            return_periodicity=True,
        )
        values["crepe"] = f[0, : len(grid)].cpu().numpy()
        values["periodicity"] = p[0, : len(grid)].cpu().numpy()
    return values


def fcpe():
    from torchfcpe.models_infer import DotDict, InferCFNaiveMelPE

    # Load the weights from the already verified original wheel, rather than unpickling a local path.
    whl = assets.AUDIO_ROOT / "fcpe/torchfcpe-0.0.4-py3-none-any.whl"
    with zipfile.ZipFile(whl) as archive:
        (key,) = [n for n in archive.namelist() if n.endswith("/fcpe_c_v001.pt")]
        with archive.open(key) as raw:
            saved = torch.load(raw, map_location="cpu", weights_only=True)
    cfg = saved["config_dict"]
    cfg["model"].update(conv_dropout=0.0, atten_dropout=0.0)
    return InferCFNaiveMelPE(DotDict(cfg), saved["model"]).eval()


class Restore:
    def __init__(self):
        folder = assets.AUDIO_ROOT / "renaissance"
        sys.path.insert(0, str(folder))
        from model import Renaissance
        from spectral_ops import STFT, iSTFT

        self.device = (
            "mps"
            if torch.backends.mps.is_available()
            else "cuda"
            if torch.cuda.is_available()
            else "cpu"
        )
        self.model = Renaissance()
        self.model.load_state_dict(
            torch.load(
                folder / "smule-renaissance-small.pt", weights_only=True, map_location="cpu"
            ),
            strict=True,
        )
        self.model.eval().to(self.device)
        self.stft = STFT(4096, 2048, 4096)
        self.inverse = iSTFT(4096, 2048, 4096)

    def block(self, pcm):
        n = pcm.shape[-1]
        peak = pcm.abs().max().item()
        if peak < 1e-6:
            return pcm[0].numpy().copy()
        pad = 4096
        signal_in = torch.nn.functional.pad(pcm / peak, (pad, pad + (-n) % 2048), mode="reflect")
        spectrum = self.stft(signal_in).to(self.device)
        out = self.inverse(self.model(spectrum).cpu())[0].numpy()
        data = out[pad : pad + n] * peak
        if len(data) != n or not np.isfinite(data).all():
            raise ValueError("修复轨采样数量或数值异常")
        return data

    def render(self, mid):
        inp = torchaudio.functional.highpass_biquad(torch.from_numpy(mid[None].copy()), 48000, 60.0)
        n = len(mid)
        if n <= 48000 * 64:
            return self.block(inp)
        # Preserve the STFT grid, use context on both sides and sum complementary crossfades.
        hop = 768 * 2048
        pad = 48 * 2048
        y = np.zeros(n, dtype=np.float32)
        for start in range(0, n, hop):
            if start and start + pad >= n:
                break
            a = max(0, start - pad)
            z = min(n, start + hop + pad)
            if n - z < pad:
                z = n
            v = self.block(inp[:, a:z])
            if start:
                overlap = min(2 * pad, z - a)
                w = np.sin(np.linspace(0, np.pi / 2, overlap)) ** 2
                v[:overlap] = v[:overlap] * w + y[a : a + overlap] * (1 - w)
            y[a:z] = v
            if z == n:
                break
        return y


@torch.inference_mode()
def run(folder, roles, audit):
    assets.inventory(groups={"renaissance", "fcpe", "crepe"})
    torch.set_num_threads(3)
    torch.manual_seed(12)
    net = Restore() if not audit else None
    fc = fcpe()
    logs = {}
    for role in roles:
        if role not in ("take", "untuned", "check", "base"):
            raise ValueError("未知轨道")
        src = folder / (role + ".wav")
        v, sr = sf.read(src, dtype="float32", always_2d=True)
        if (
            sr != 48000
            or v.shape[1] != 2
            or not np.isfinite(v).all()
            or not 48000 <= len(v) <= 48000 * 360
        ):
            raise ValueError("输入须为 48 kHz 双声道现场分轨，长度 1–360 秒")
        mid = v.mean(1)
        t = time.perf_counter()
        results = extract_pitch(mid, fc, audit)
        record = {
            "hash": hashlib.sha256(src.read_bytes()).hexdigest(),
            "frames": len(mid),
            "hop_ms": 10,
        }
        if not audit:
            try:
                wet = net.render(mid)
            except RuntimeError:
                if net.device == "cpu":
                    raise
                net.device = "cpu"
                net.model.cpu()
                wet = net.render(mid)
                record["fallback"] = "cpu"
            results["restored_fcpe"] = extract_pitch(wet, fc, False)["fcpe"]
            sf.write(folder / (role + "-srs.wav"), wet, sr, subtype="FLOAT")
            record.update(backend=net.device)
        record.update(seconds=round(time.perf_counter() - t, 3))
        logs[role] = record
        np.savez(folder / (role + "-pitch.npz"), **results)
    print(json.dumps(logs))


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[3:], sys.argv[2] == "audit")
