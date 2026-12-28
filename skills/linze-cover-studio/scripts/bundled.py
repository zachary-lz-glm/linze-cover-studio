"""Original, hash-pinned upstream distributions. No extraction or network access."""

import json
import sys
from pathlib import Path

import runtime as rt

DIRECTORY = Path(__file__).resolve().parents[1] / "assets" / "vendor"
INDEX_SHA = "7db7ac8ed78d66aa720c7a8af2feaea6e699739cda6f1d74269939fe19f91e73"
SEGMENT = "human_segmentation_pphumanseg_2023mar.onnx"


def inventory(directory=DIRECTORY):
    index = directory / "manifest.json"
    if index.is_symlink() or rt.sha(index) != INDEX_SHA:
        raise ValueError("内置工具清单校验失败，请恢复原包")
    records = json.loads(index.read_text(encoding="utf-8"))
    for name, record in records.items():
        p = directory / name
        if (
            not p.is_file()
            or p.is_symlink()
            or p.stat().st_size != record["size"]
            or rt.sha(p) != record["sha256"]
        ):
            raise ValueError("内置工具缺失或校验失败 " + name)
    return records


def activate():
    # All seven wheels are pure Python. Never execute the archived Go service.
    for name in inventory():
        if name.endswith(".whl"):
            p = str(DIRECTORY / name)
            if p not in sys.path:
                sys.path.insert(0, p)
    return DIRECTORY / SEGMENT
