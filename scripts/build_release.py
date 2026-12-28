"""Check the distribution manifest and optionally rebuild the ZIP from versioned inputs."""

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from prompts import refresh

ROOT = Path(__file__).resolve().parents[1]
KITS = ROOT / "skills"
SKILL = KITS / "linze-cover-studio"
OUTER = (
    "Start-Mac.command",
    "完整安装-Mac.command",
    "一键剪片.command",
    "Start-Windows.cmd",
    "install.py",
    "start-linux.sh",
    "先读我.txt",
    "linze-prompts.html",
    "THIRD-PARTY.md",
    "files.json",
)


def check(requirement, message):
    if not requirement:
        raise ValueError(message)


def contents():
    refresh(SKILL, KITS / "linze-prompts.html", verify=True)
    for name in OUTER:
        check(not (KITS / name).is_symlink(), name)
    manifest = json.loads((KITS / "files.json").read_text(encoding="utf-8"))
    data = {name: (KITS / name).read_bytes() for name in OUTER}
    unexpected = [
        f
        for f in SKILL.rglob("*")
        if f.is_file()
        and f.name != ".DS_Store"
        and "__pycache__" not in f.parts
        and f.relative_to(SKILL).as_posix() not in manifest
    ]
    check(not unexpected, f"Unexpected files in skill: {unexpected}")
    for key, expected in manifest.items():
        source = SKILL / key
        check(not source.is_symlink() and source.resolve().is_relative_to(SKILL), key)
        raw = source.read_bytes()
        check(sha256(raw).hexdigest() == expected, "Checksum mismatch: " + key)
        data[SKILL.name + "/" + key] = raw
    return data


def build(target):
    data = contents()
    with ZipFile(target, "x") as z:
        for name, value in sorted(data.items()):
            info = ZipInfo("Linze-Studio/" + name, (2026, 12, 28, 12, 0, 0))
            info.create_system = 3
            info.external_attr = (
                0o100755 if name.endswith((".command", ".sh", "/studio")) else 0o100644
            ) << 16
            z.writestr(info, value, compress_type=ZIP_DEFLATED)
    with ZipFile(target) as z:
        check(z.testzip() is None and len(z.namelist()) == len(data), "ZIP integrity")
    digest = sha256(target.read_bytes()).hexdigest()
    print(digest, "", target.name)
    expected = re.search(
        "local digest='([a-f0-9]{64})'", (ROOT / "install.sh").read_text(encoding="utf-8")
    )
    check(
        expected and expected[1] == digest,
        "ZIP digest differs from install.sh. Verify compression toolchain and contents.",
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--zip", type=Path)
    args = cli.parse_args()
    if args.zip:
        build(args.zip)
    else:
        print("verified", len(contents()), "files")
