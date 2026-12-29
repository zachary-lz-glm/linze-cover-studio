"""Location and provenance of the local tools. Importing this module never installs anything."""

import hashlib
import json
import os
import platform
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RELEASE = "4.5.0"
PERFORMANCE_PINS = {
    "mashanzheng/MaShanZheng-Regular.ttf": "6d2546bb189c732a8ca29af9e22457b152387d158aa459e4ac2ce1e51788b7fb",
    "mashanzheng/OFL.txt": "d7bdb1cee215b689e23c2f95672a6084c790542170648267a55114103d756a08",
    "notoserifsc/NotoSerifSC[wght].ttf": "050080d9255a86808f2945bffac582b31ef32bc36411ce29563b4961670c66f9",
    "notoserifsc/OFL.txt": "5e0da210fb04058a8c0087985d2d456b931c2579811a49655721d3cf0c36b6d6",
}
HOME = (
    Path(os.environ.get("LINZE_HOME") or Path.home() / ".linze-cover-studio").expanduser().resolve()
)
DEFAULT = HOME / "v4"
PRIVATE = HERE / "owner.json"
OWNER = (
    json.loads(PRIVATE.read_text(encoding="utf-8"))
    if PRIVATE.is_file() and not (os.environ.get("LINZE_HOME") or os.environ.get("LINZE_RUNTIME"))
    else {}
)
ROOT = Path(os.environ.get("LINZE_RUNTIME") or OWNER.get("root") or DEFAULT).expanduser().absolute()
MODELS = ROOT / "models"
VOICE = "955717e8-8726e21a.th"
LANDMARKER = "face_landmarker.task"
FONT = "NotoSansSC.ttf"
DETECTOR = "yunet.onnx"
MODEL = Path(
    os.environ.get("LINZE_CHECKPOINTS")
    or (Path.home() / ".cache/torch/hub/checkpoints" if OWNER else MODELS)
).expanduser()
FACE_TASK = Path(
    os.environ.get("LINZE_FACE_MODEL") or OWNER.get("face") or MODELS / LANDMARKER
).expanduser()
DIGESTS = {
    VOICE: "8726e21a993978c7ba086d3872e7608d7d5bfca646ca4aca459ffda844faa8b4",
    LANDMARKER: "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
    FONT: "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da",
    DETECTOR: "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
}


def platform_key():
    ident = (sys.platform, platform.machine().lower())
    if ident == ("darwin", "arm64"):
        return "mac"
    if ident[1] in ("amd64", "x86_64") and ident[0] in ("linux", "win32"):
        return "windows" if ident[0] == "win32" else "linux"
    raise ValueError(f"此安装包没有匹配 {ident} 的依赖，请勿混装其他架构")


def vpython(group, root=ROOT):
    return root / group / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def sha(path):
    result = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def verified(path, name):
    return path.is_file() and sha(path) == DIGESTS[name]


def asset(name):
    included = HERE.parent / "assets" / name
    return included if included.is_file() else ROOT / "assets" / name


def executable(name):
    binary = name + (".exe" if os.name == "nt" else "")
    if os.environ.get("LINZE_FFMPEG_DIR"):
        return str(Path(os.environ["LINZE_FFMPEG_DIR"]).expanduser() / binary)
    local = ROOT / "bin" / binary
    if local.is_file():
        return str(local)
    if OWNER:
        path = shutil.which(name)
        if path:
            return path
        for folder in OWNER.get("bins", []):
            candidate = Path(folder) / binary
            if os.access(candidate, os.X_OK):
                return str(candidate)
    return shutil.which(name) or name


def has_vision():
    # Invoking Apple's swift stub on a Mac without developer tools triggers an install dialog.
    if sys.platform != "darwin" or not shutil.which("swift"):
        return False
    return any(
        Path(p).exists()
        for p in (
            "/Library/Developer/CommandLineTools/usr/bin/swift",
            "/Applications/Xcode.app/Contents/Developer/usr/bin/swift",
        )
    )
