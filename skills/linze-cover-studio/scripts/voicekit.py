"""Local vocal tools. Pin original downloads separately from the compiled host."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import runtime as rt
from opentune_build import PKG, PKG_HASH

AUDIO_ROOT = Path(__file__).resolve().parents[1] / "assets/voice"
if not (AUDIO_ROOT / "sources.json").is_file():
    AUDIO_ROOT = rt.ROOT / "voice-assets"
VOICE_INDEX_SHA = "7028f254cde57fe51b7e0d749145c25445c8dac1902f136bafa8f126c9a2b3a6"
HOST_ROOT = rt.ROOT / "OpenTune-1.8.4"
APP = HOST_ROOT / "control/OpenTune.app/Contents/MacOS/OpenTune"
SERVER = HOST_ROOT / "opentune-mcp/dist/main.js"
STRETCH = rt.ROOT / "vocal" / ("shift.exe" if os.name == "nt" else "shift")
MODELS = {
    "fcpe.onnx": "013b507acd406de122b61ee497300ac6be082511101bc2136b886e48d9737e5d",
    "hifigan.onnx": "b297c0c790dbcfe6b2123d87cc20bf8718969f91ffa3170a198c8fb53686155d",
}


def check_file(p, digest):
    if p.is_symlink() or not p.is_file() or rt.sha(p) != digest:
        raise ValueError("修音组件缺失或已改变 " + p.name)


def inventory(root=AUDIO_ROOT, groups=None):
    idx = root / "sources.json"
    check_file(idx, VOICE_INDEX_SHA)
    records = json.loads(idx.read_text(encoding="utf-8"))
    for name, rec in records.items():
        if groups and name.partition("/")[0] not in groups:
            continue
        p = root / name
        if not p.resolve().is_relative_to(root.resolve()):
            raise ValueError("修音资源不在工作室内")
        check_file(p, rec["sha256"])
    return records


def node_binary():
    for candidate in [
        HOST_ROOT / "node",
        shutil.which("node"),
        *[Path(p) / "node" for p in rt.OWNER.get("bins", [])],
    ]:
        if candidate and os.access(candidate, os.X_OK):
            version = subprocess.run(
                [str(candidate), "--version"],
                capture_output=True,
                check=False,
                text=True,
                timeout=6,
            )
            if not version.returncode and version.stdout.startswith("v24."):
                return str(candidate)
    raise ValueError("OpenTune MCP 需本机 Node.js 24")


def host_check():
    if not APP.is_file() or not SERVER.is_file():
        raise ValueError("没有启用本地控制的 OpenTune 宿主和 MCP")
    node = node_binary()
    signed = subprocess.run(
        ["/usr/bin/codesign", "--verify", "--strict", "--deep", str(APP.parents[2])],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
        timeout=25,
    )
    if signed.returncode:
        raise ValueError("本机专用宿主签名不匹配，停止调用")
    check_file(SERVER, "b3d38d5c6eb5f1d58922bb55a479757b92037a3c2419cca19363ab262a8f7089")
    if not os.access(APP, os.X_OK):
        raise ValueError("无法启动 OpenTune 宿主")
    for name, sha in MODELS.items():
        check_file(APP.parents[1] / "Resources/models" / name, sha)
    return node


def status():
    result = {
        "archive": False,
        "inference_environment": rt.vpython("vocal").is_file(),
        "signalsmith": STRETCH.is_file(),
        "host": False,
        "original_mac_pkg": False,
    }
    if (AUDIO_ROOT / "sources.json").exists():
        result["archive"] = len(inventory())
    installer = AUDIO_ROOT.parent / "opentune-original" / PKG
    if installer.exists():
        check_file(installer, PKG_HASH)
        result["original_mac_pkg"] = True
    try:
        host_check()
        result["host"] = True
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        result["host_note"] = str(e)
    result["scope"] = "检查文件与前置环境。实跑证明见具体工程的 opentune.json。"
    return result
