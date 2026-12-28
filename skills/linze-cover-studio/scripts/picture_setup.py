"""Versioned optional Mac picture components. Installing is explicit. Status is read-only."""

import os
import subprocess
import tempfile
from pathlib import Path

import runtime as rt

SDK = rt.ROOT / "picture/gpupixel-1.3.1"
ARCHIVE = "gpupixel_mac_Universal.zip"
DIGEST = "a2ab89a7cb75ce42d2b0003467de9ce67c90a5b875bcce1aac2de36d43f92086"
DYLIB = "lib/gpupixel.framework/Versions/A/gpupixel"
LIB_HASH = "713bb6c8901bd47fe98abc8fdcea069907a1271f2c37106ef06b89a8ed93b41c"
POSE_NAME = "pose_landmarker_full.task"
POSE_HASH = "5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1"
UPSTREAM = {
    ARCHIVE: (
        "https://github.com/pixpark/gpupixel/releases/download/v1.3.1/" + ARCHIVE,
        DIGEST,
    ),
    POSE_NAME: (
        "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/"
        + POSE_NAME,
        POSE_HASH,
    ),
}


def original(name):
    embedded = rt.HERE.parent / "assets/beauty" / name
    return embedded if embedded.is_file() else rt.ROOT / "picture" / name


def exact(p, digest):
    return p.is_file() and not p.is_symlink() and rt.sha(p) == digest


def status():
    return {
        "pose": exact(original(POSE_NAME), POSE_HASH),
        "gpupixel_archive": exact(original(ARCHIVE), DIGEST),
        "gpupixel": exact(SDK / DYLIB, LIB_HASH) and os.access(SDK / "linze-gpu", os.X_OK),
        "version": "1.3.1",
    }


def verify(sdk=SDK):
    if not exact(sdk / DYLIB, LIB_HASH):
        raise ValueError("GPUPixel 库缺失或与固定发行版不符")
    # No user frames. Check for swapped axes, broken channels and an inert backend.
    n = 96
    pixels = bytes(
        x for y in range(n) for j in range(n) for x in (80 + j, 50 + y, 46 + y // 3, 255)
    )
    result = subprocess.run(
        [sdk / "linze-gpu", sdk, str(n), ".32", ".135", ".065"],
        input=pixels,
        capture_output=True,
        check=True,
        timeout=30,
    )
    data = result.stdout
    if (
        len(data) != len(pixels)
        or min(data[3::4]) < 254
        or data == pixels
        or sum(abs(a - b) for a, b in zip(data, pixels)) > len(data) * 28
    ):
        raise ValueError("GPUPixel 未通过像素读写和方向自检")
    return True


def install(fetch=None, helper=None):
    if rt.platform_key() != "mac":
        raise ValueError("此画面增强组件需要 Apple 芯片 Mac")
    root = SDK.parent
    root.mkdir(exist_ok=True, parents=True)
    if root.is_symlink():
        raise ValueError("画面组件目录不能是链接")
    for name, (url, digest) in UPSTREAM.items():
        path = original(name)
        if fetch and not path.exists():
            fetch((path, url, digest))
        if not exact(path, digest):
            raise ValueError("画面组件未通过核验 " + name)
    if SDK.exists():
        if SDK.is_symlink():
            raise ValueError("画面运行目录不能是链接")
        verify()
        return
    with tempfile.TemporaryDirectory(dir=root) as folder:
        temp = Path(folder) / "gpupixel"
        subprocess.run(["/usr/bin/ditto", "-x", "-k", original(ARCHIVE), temp], check=True)
        if not exact(temp / DYLIB, LIB_HASH):
            raise ValueError("GPUPixel 动态库校验失败")
        if helper:
            (temp / "linze-gpu").write_bytes(helper)
            (temp / "linze-gpu").chmod(0o700)
        else:
            subprocess.run(
                [
                    "/usr/bin/clang++",
                    "-O2",
                    "-std=c++17",
                    "-fobjc-arc",
                    rt.HERE / "portrait_gpu.mm",
                    "-I" + str(temp / "include"),
                    "-F" + str(temp / "lib"),
                    "-framework",
                    "gpupixel",
                    "-framework",
                    "AppKit",
                    "-framework",
                    "Foundation",
                    "-Wl,-rpath,@executable_path/lib",
                    "-o",
                    temp / "linze-gpu",
                ],
                check=True,
            )
        verify(temp)
        temp.rename(SDK)
