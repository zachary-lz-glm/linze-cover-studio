"""Rebuild only the isolated Apple Silicon host from the original OpenTune tree and prepared SDKs.
No global installer or network. Clang sees two compatibility edits via an external VFS.
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

COMMIT = "8b2f7497b4f7cdeb6f56273d5af99314cdb3716b"
ARCHIVE = "9550a5d05d6da7134955a6c55e803b3e2fce767739fdc4573a8e3380b891be25"
PKG = "OpenTune-1.8.4-macOS-Universal2.pkg"
PKG_HASH = "c9ffcec884015e3d205e222f1eeed64ee4267ea3bb842c3eedce799ad1636b3e"
FIXES = [
    (
        "Source/Control/Ops/PrefsOps.cpp",
        "8e466456e0bbc994de05621a31d63f31606f3fde70f81a06fb4a93e9afa85937",
        "auto job = std::make_shared<PrefsApplyJob>",
        "std::shared_ptr<ControlJobTask> job = std::make_shared<PrefsApplyJob>",
    ),
    (
        "Source/Control/Edit/ControlUndoId.cpp",
        "25da6fa517876476c68b92eb1ca71665a10293ca3e3ac38488c6c32a3133a465",
        "text.size() > 12 && text[0] == 'u'",
        "text.size() >= 12 && text[0] == 'u'",
    ),
]


def overlay(source, build):
    build.mkdir(exist_ok=True, parents=True)
    cmake = ["function(linze_apple_compat)"]
    vfs = []
    for path, digest, before, after in FIXES:
        original = source / path
        data = original.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest or data.count(before.encode()) != 1:
            raise ValueError(f"不适用此版兼容文件 {path}")
        dest = build / (original.stem + ".local.cpp")
        dest.write_bytes(data.replace(before.encode(), after.encode()))
        vfs.append({"type": "file", "name": str(original), "external-contents": str(dest)})
        cmake.append(
            '  set_property(SOURCE "${CMAKE_CURRENT_SOURCE_DIR}/' + path + '" APPEND PROPERTY '
            'COMPILE_OPTIONS "-ivfsoverlay" "${CMAKE_CURRENT_BINARY_DIR}/compat.json")'
        )
    cmake.extend(["endfunction()", "cmake_language(DEFER CALL linze_apple_compat)"])
    (build / "compat.json").write_text(
        json.dumps({"version": 0, "use-external-names": False, "roots": vfs})
    )
    f = build / "linze-local.cmake"
    f.write_text("\n".join(cmake) + "\n")
    return f


def build_host(source, build, output, upstream_zip=None):
    import wave

    if output.exists():
        raise ValueError("请选择空的新宿主目录，不替换现有宿主")
    zip_path = (
        upstream_zip
        or Path(__file__).resolve().parents[1] / "assets/voice/opentune/OpenTune-8b2f7497.zip"
    )
    if hashlib.sha256(zip_path.read_bytes()).hexdigest() != ARCHIVE:
        raise ValueError("OpenTune 源文件校验失败")
    with zipfile.ZipFile(zip_path) as upstream:
        for path in upstream.namelist():
            rel = path.partition("/")[2]
            if (
                rel.startswith(
                    (
                        "Source/",
                        "cmake/",
                        "Integrations/opentune-mcp/",
                        "CMakeLists.txt",
                    )
                )
                and not path.endswith("/")
                and (source / rel).read_bytes() != upstream.read(path)
            ):
                raise ValueError("上游工作副本不符 " + rel)
    if not (source / "assets").exists():
        # CMake requires these inputs. No demo audio or projects ship in the local host.
        (source / "assets").mkdir()
        (source / "assets/Demo.otproj").touch()
        with wave.open(str(source / "assets/Silent.wav"), "wb") as file:
            file.setparams((1, 2, 48000, 48000, "NONE", "not compressed"))
            file.writeframes(bytes(96000))
    config = overlay(source, build)

    def run(*parts):
        subprocess.run([str(x) for x in parts], check=True)

    run(
        "cmake",
        "-S",
        source,
        "-B",
        build,
        "-G",
        "Ninja",
        "-DCMAKE_OSX_ARCHITECTURES=arm64",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DOPENTUNE_ENABLE_CONTROL_API=ON",
        "-DOPENTUNE_CONTROL_BUILD_COMMIT=" + COMMIT,
        "-DOPENTUNE_CONTROL_COMMIT_TAG=local-apple-silicon",
        "-DCMAKE_PROJECT_OpenTune_INCLUDE=" + str(config),
    )
    run(
        "cmake",
        "--build",
        build,
        "--target",
        "OpenTuneStandalone_Standalone",
        "--parallel",
        "7",
    )
    app = build / "OpenTuneStandalone_artefacts/Release/Standalone/OpenTune.app"
    dest = output / "OpenTune.app"
    shutil.copytree(
        app,
        dest,
        symlinks=True,
        ignore=shutil.ignore_patterns("Demo", "_CodeSignature"),
    )
    run("codesign", "--force", "--sign", "-", dest)
    run("codesign", "--verify", "--strict", "--deep", dest)
    for path, sha, *_ in FIXES:
        if hashlib.sha256((source / path).read_bytes()).hexdigest() != sha:
            raise ValueError("原版源代码校验失败 " + path)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("build", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    if sys.platform != "darwin":
        p.error("仅用于 Apple Silicon 本地宿主")
    build_host(a.source.resolve(), a.build.resolve(), a.output.resolve())
