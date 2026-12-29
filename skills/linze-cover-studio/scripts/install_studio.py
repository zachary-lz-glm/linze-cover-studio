"""Opt-in Apple Silicon build. Fetch pinned upstream software, no user projects or credentials."""

import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.parse
import zipfile
from pathlib import Path

import opentune_build as build
import runtime as rt
import voicekit as vk

LOCKS = rt.HERE / "locks"
WORK = rt.ROOT / "studio-cache"
UV = rt.ROOT / "uv"


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def execute(*cmd, cwd=None, env=None):
    quiet = env is not None or str(cmd[0]).endswith(("/bash", "/node"))
    if not quiet:
        subprocess.run(
            [str(x) for x in cmd],
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            check=True,
        )
        return
    log = WORK / "build.log"
    with log.open("ab") as out:
        code = subprocess.run(
            [str(x) for x in cmd],
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            check=False,
        ).returncode
    if code:
        raise ValueError(f"构建未完成，保留缓存。请检查 {log}")


def obtain(item):
    dest, url, sha = item
    dest.parent.mkdir(parents=True, exist_ok=True)
    check(
        not dest.is_symlink() and dest.resolve().is_relative_to(rt.ROOT.resolve()),
        "组件路径不受信任",
    )
    if dest.exists():
        vk.check_file(dest, sha)
        return dest
    if url.startswith("https://github.com/") and "/blob/" in url:
        url = url.replace("https://github.com/", "https://raw.githubusercontent.com/", 1).replace(
            "/blob/", "/", 1
        )
    check(url.startswith("https://") and len(sha) == 64, "无效的组件地址或摘要")
    with tempfile.TemporaryDirectory(dir=dest.parent) as d:
        tmp = Path(d) / "component"
        args = (
            "/usr/bin/curl",
            "-q",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--connect-timeout",
            "25",
            "--retry",
            "3",
            "--max-time",
            "900",
            "-o",
            tmp,
            url,
        )
        # Retry interrupted transports only. HTTP errors, certificate validation and
        # SHA-256 mismatches never justify changing origins or accepting a partial file.
        for attempt in range(3):
            try:
                execute(*args)
                break
            except subprocess.CalledProcessError as err:
                if err.returncode not in (18, 35, 52, 55, 56) or attempt == 2:
                    raise
                delay = 2 ** (attempt + 1)
                print(
                    f"  {dest.name} 连接中断，{delay} 秒后从原地址重试（{attempt + 1}/2）",
                    flush=True,
                )
                time.sleep(delay)
        vk.check_file(tmp, sha)
        tmp.replace(dest)
    return dest


def original_or_remote(name, entry, dest):
    """Prefer the authenticated original supplied by the kit. Never execute it at install."""
    source = rt.HERE.parent / "assets/voice" / name
    target = dest / name
    if name.partition("/")[0] != "renaissance" or not source.is_file():
        return (target, entry["source"], entry["sha256"])
    check(
        source.resolve().is_relative_to((rt.HERE.parent / "assets/voice").resolve()),
        "配套文件不在技能包内",
    )
    vk.check_file(source, entry["sha256"])
    if target == source:
        return None
    check(
        target.resolve().is_relative_to(rt.ROOT.resolve()) and not target.is_symlink(),
        "组件目录异常",
    )
    if target.exists():
        vk.check_file(target, entry["sha256"])
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / "component"
        shutil.copyfile(source, staged)
        vk.check_file(staged, entry["sha256"])
        staged.replace(target)
    return None


def fetch_all():
    index = LOCKS / "vocal-assets.json"
    vk.check_file(index, vk.VOICE_INDEX_SHA)
    sources = json.loads(index.read_text())
    dest = vk.AUDIO_ROOT
    dest.mkdir(parents=True, exist_ok=True)
    tasks = []
    for name, entry in sources.items():
        remote = original_or_remote(name, entry, dest)
        if remote is not None:
            tasks.append(remote)
    print(f"  已核对包内修复原件 {len(sources) - len(tasks)} 份", flush=True)
    records = json.loads((LOCKS / "vocal-mac.json").read_text())
    wheels = {}
    for url, digest in records.values():
        filename = urllib.parse.unquote(url.split("/")[-1])
        check(
            Path(filename).name == filename and filename.endswith(".whl"),
            "依赖文件名有误",
        )
        p = WORK / "wheels" / filename
        tasks.append((p, url, digest))
        wheels[filename] = p
    tools = {}
    for name, (url, digest) in json.loads((LOCKS / "mac-build.json").read_text()).items():
        path = WORK / (url.split("/")[-1] if name in ("cmake", "ninja") else name)
        tools[name] = path
        tasks.append((path, url, digest))
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        jobs = [pool.submit(obtain, t) for t in tasks]
        for i, f in enumerate(concurrent.futures.as_completed(jobs), 1):
            f.result()
            if i % 15 == 0 or i == len(tasks):
                print(f"  已核对原件与构建依赖 {i}/{len(tasks)}", flush=True)
    record = dest / "sources.json"
    if not record.exists():
        shutil.copyfile(index, record)
    vk.inventory()
    extras = [dest / name for name in sources if name.endswith(".whl")]
    return [*wheels.values(), *extras], tools


def unpack(archive, path):
    path.mkdir(parents=True, exist_ok=True)
    # Only expand the one pinned tree into a new build directory.
    with tempfile.TemporaryDirectory(dir=path.parent) as d:
        with tarfile.open(archive) as t:
            t.extractall(d, filter="data")
        entries = list(Path(d).iterdir())
        check(len(entries) == 1 and entries[0].is_dir(), "依赖归档目录异常")
        shutil.copytree(entries[0], path, symlinks=True, dirs_exist_ok=True)


def python_tools(name, version, files):
    py = rt.vpython(name)
    if not py.exists():
        execute(
            UV,
            "venv",
            "--offline",
            "--managed-python",
            "--python",
            version,
            rt.ROOT / name,
        )
    execute(
        UV,
        "pip",
        "install",
        "-q",
        "--offline",
        "--no-index",
        "--no-deps",
        "--link-mode",
        "copy",
        "--python",
        py,
        *files,
    )
    execute(UV, "pip", "check", "--offline", "--python", py)
    return py


def source_and_deps(temp, files):
    source = temp / "OpenTune"
    archive = vk.AUDIO_ROOT / "opentune/OpenTune-8b2f7497.zip"
    vk.check_file(archive, build.ARCHIVE)
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            path = info.filename.partition("/")[2]
            if info.is_dir() or path.startswith("assets/"):
                continue
            dest = source / path
            check(dest.resolve().is_relative_to(source.resolve()), "源码目录越界")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as f, dest.open("xb") as w:
                shutil.copyfileobj(f, w)
            if info.external_attr >> 16 & 0o111:
                dest.chmod(0o755)
    juce = source / "JUCE-master"
    unpack(files["juce.tar.gz"], juce)
    patch = source / "scripts/github_actions/juce-opentune.patch"
    for file in re.findall(rb"(?m)^diff --git a/([^\r\n]+) b/", patch.read_bytes()):
        p = juce / file.decode()
        check(p.resolve().is_relative_to(juce.resolve()), "无效 JUCE 补丁")
        if p.is_file():
            p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n"))
    execute("/usr/bin/git", "apply", "--whitespace=nowarn", patch, cwd=juce)
    third = source / "ThirdParty"
    ara = third / "ARA_SDK-releases-2.3.0"
    for name, path in [
        ("ara", ara),
        ("ARA_API", ara / "ARA_API"),
        ("ARA_Library", ara / "ARA_Library"),
        ("soundtouch", third / "soundtouch-2.3.2"),
    ]:
        unpack(files[name + ".tar.gz"], path)
    cache = third / ".onnxruntime-1.20.0-package"
    cache.mkdir()
    pkg = files["OpenTune-1.8.2-macOS-Universal2.pkg"]
    shutil.copy2(pkg, cache / pkg.name)
    shutil.copy2(files["runtime.nupkg"], cache / "microsoft.ml.onnxruntime.1.20.0.nupkg")
    execute("/bin/bash", source / "scripts/build-onnxruntime-macos.sh", cwd=source)
    (source / "models").mkdir(exist_ok=True)
    shutil.copy2(files["fcpe.onnx"], source / "models/fcpe.onnx")
    model = source / "pc_nsf_hifigan_44.1k_ONNX/pc_nsf_hifigan_44.1k_hop512_128bin_2025.02.onnx"
    model.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(files["vocoder.oudep"]) as z:
        matches = [n for n in z.namelist() if Path(n).name == model.name]
        check(len(matches) == 1, "声码器文件不明确")
        model.write_bytes(z.read(matches[0]))
    vk.check_file(model, vk.MODELS["hifigan.onnx"])
    return source


def make_editor(files):
    if vk.HOST_ROOT.exists():
        vk.host_check()
        return
    tools = python_tools("studio-build", "3.12.14", [files["cmake"], files["ninja"]])
    with tempfile.TemporaryDirectory(prefix="editor-", dir=WORK) as d:
        temp = Path(d)
        node = temp / "node24"
        unpack(files["node.tar.gz"], node)
        source = source_and_deps(temp, files)
        mcp = source / "Integrations/opentune-mcp"
        env = dict(
            os.environ,
            PATH=f"{node}/bin:{tools.parent}:/usr/bin:/bin:/usr/sbin:/sbin",
            npm_config_cache=str(WORK / "npm"),
            npm_config_userconfig="/dev/null",
        )
        for k in (
            "NODE_OPTIONS",
            "NPM_TOKEN",
            "NODE_AUTH_TOKEN",
            "GITHUB_TOKEN",
            "GH_TOKEN",
        ):
            env.pop(k, None)
        execute(
            node / "bin/node",
            node / "lib/node_modules/npm/bin/npm-cli.js",
            "ci",
            "--ignore-scripts",
            "--no-fund",
            "--no-audit",
            "--registry=https://registry.npmjs.org",
            cwd=mcp,
            env=env,
        )
        execute(
            node / "bin/node",
            mcp / "node_modules/typescript/bin/tsc",
            "-p",
            "tsconfig.json",
            cwd=mcp,
            env=env,
        )
        vk.check_file(
            mcp / "dist/main.js",
            "b3d38d5c6eb5f1d58922bb55a479757b92037a3c2419cca19363ab262a8f7089",
        )
        print("  正在编译 OpenTune 控制宿主，进度见 studio-cache/build.log", flush=True)
        host = temp / "local-host"
        execute(
            rt.vpython("core"),
            "-I",
            "-B",
            "-c",
            "import sys;sys.path.insert(0,sys.argv[1]);from pathlib import Path;import opentune_build as b;b.build_host(*map(Path,sys.argv[2:]))",
            rt.HERE,
            source,
            temp / "compile",
            host / "control",
            vk.AUDIO_ROOT / "opentune/OpenTune-8b2f7497.zip",
            env=env,
        )
        shutil.copy2(node / "bin/node", host / "node")
        for part in [
            "dist",
            "node_modules",
            "package.json",
            "package-lock.json",
            "README.md",
        ]:
            target = host / "opentune-mcp" / part
            if (mcp / part).is_dir():
                shutil.copytree(mcp / part, target, ignore=shutil.ignore_patterns(".bin"))
            else:
                shutil.copy2(mcp / part, target)
        notes = host / "notes"
        notes.mkdir()
        for file in [
            "LICENSE",
            "NOTICE.txt",
            "Installer/NOTICE.md",
            "BUILDING.md",
            "STATEMENTS.txt",
            "scripts/github_actions/juce-opentune.patch",
        ]:
            shutil.copy2(source / file, notes / Path(file).name)
        shutil.copy2(node / "LICENSE", notes / "NODE-LICENSE")
        check(not vk.HOST_ROOT.exists(), "并行安装检测到现有宿主，保留两个目录")
        host.rename(vk.HOST_ROOT)
    vk.host_check()


def install():
    check(rt.platform_key() == "mac", "完整本地修音构建需 Apple 芯片 Mac")
    execute("/usr/bin/xcode-select", "-p")
    WORK.mkdir(exist_ok=True, parents=True)
    print("正在从各作者的公开源获取原件，只在本机构建。首次安装较久。", flush=True)
    import picture_setup

    print("  核验姿态模型与 GPUPixel 原版，编译并测试本机滤镜", flush=True)
    picture_setup.install(obtain)
    import matte_runtime

    print("  核对视频人像分区原件及依赖，运行连续两帧测试", flush=True)
    matte_runtime.install(obtain)
    wheels, files = fetch_all()
    py = python_tools("vocal", "3.11.16", wheels)
    execute(py, "-I", "-B", "-c", "import torch,torchaudio,torchfcpe,torchcrepe")
    if not vk.STRETCH.exists():
        with tempfile.TemporaryDirectory(dir=WORK) as d:
            exe = Path(d) / "shift"
            execute(
                "/usr/bin/clang++",
                "-O3",
                "-std=c++17",
                "-I",
                vk.AUDIO_ROOT,
                rt.HERE / "voice_shift.cpp",
                "-o",
                exe,
            )
            exe.rename(vk.STRETCH)
    make_editor(files)
    execute(vk.host_check(), vk.SERVER, "--help")
    print(
        "已配置姿态模型、GPUPixel、声音模型、Signalsmith 和 OpenTune。另跑真实人声验收可确认导出。",
        flush=True,
    )
