"""Demucs worker with an explicit local model repository. No network fallback."""

import random
import sys
from pathlib import Path

import numpy as np
import runtime as rt
import soundfile as sf
import torch
import torchaudio
from demucs.apply import apply_model
from demucs.pretrained import get_model


def run(folder, repo):
    if not rt.verified(repo / rt.VOICE, rt.VOICE):
        raise ValueError("HTDemucs 校验失败")
    random.seed(241)
    torch.manual_seed(241)
    torch.set_num_threads(3)
    model = get_model("955717e8", repo=repo).eval()
    x, sr = sf.read(folder / "source.wav", dtype="float32", always_2d=True)
    y = torchaudio.functional.resample(torch.from_numpy(x.T.copy()), sr, model.samplerate)
    avg = y.mean(0)
    scale = avg.std()
    if scale < 1e-7:
        raise ValueError("单声道相消或静音，先检查原片")
    with torch.no_grad():
        est = apply_model(
            model,
            ((y - avg.mean()) / scale)[None],
            device="cpu",
            split=True,
            shifts=1,
            overlap=0.35,
            progress=False,
            num_workers=0,
        )[0]
        v = est[model.sources.index("vocals")] * scale + avg.mean()
        vocal = torchaudio.functional.resample(v, model.samplerate, sr).T.numpy()[: len(x)]
    if vocal.shape != x.shape or not np.isfinite(vocal).all():
        raise ValueError("分离时长或数值异常")
    sf.write(folder / "vocals.wav", vocal, sr, subtype="FLOAT")
    sf.write(folder / "bed.wav", x - vocal, sr, subtype="FLOAT")
    print("htdemucs / 955717e8")


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
