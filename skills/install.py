"""Per-user installer. No source material, editor session or user POST data is ever read."""

import argparse
import concurrent.futures
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

KIT = Path(__file__).resolve().parent
SKILL = KIT / "linze-cover-studio"
sys.path.insert(0, str(SKILL / "scripts"))
import runtime as rt

FF = {
    "mac": (
        "darwin_arm64",
        "b2da44a8169c4d09a97db996250690c3346f72e4795521d23d3dbb1e72421207",
    ),
    "linux": (
        "linux",
        "ca75b05e887c7a97676632f673031875847be83daa9794298fed9cef8cac14ad",
    ),
    "windows": (
        "win32",
        "92662c2241e93fe71b3f3a01e94a0b0dc8cfad726019f96b83bc109ce44c5d0b",
    ),
}
MODELS = {
    rt.VOICE: "https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/" + rt.VOICE,
    rt.LANDMARKER: "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/"
    + rt.LANDMARKER,
}
ROOT = rt.DEFAULT
UV = ROOT / ("uv.exe" if os.name == "nt" else "uv")
MIRROR = KIT / "offline"
CACHE = MIRROR if MIRROR.is_dir() else ROOT / "cache"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fetch(spec, offline):
    url, digest = spec
    filename = urllib.parse.unquote(url.rsplit("/", 1)[-1])
    require(
        filename not in ("", ".", "..")
        and not any(x in filename for x in "/\\:\0")
        and url.startswith("https://"),
        "资源地址无效",
    )
    path = CACHE / filename
    require(not path.is_symlink(), f"缓存不能是符号链接 {filename}")
    if path.is_file() and rt.sha(path) == digest:
        return path
    require(
        not offline,
        f"离线文件缺失或校验未通过 {filename}，请使用完整缓存或重跑联网安装",
    )
    for attempt in range(3):
        try:
            with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as f:
                tmp = Path(f.name)
                try:
                    with urllib.request.urlopen(url, timeout=100) as response:
                        require(response.url.startswith("https://"), "安装源重定向无效")
                        shutil.copyfileobj(response, f)
                except BaseException:
                    f.close()
                    tmp.unlink(missing_ok=True)
                    raise
            if rt.sha(tmp) != digest:
                tmp.unlink()
                raise OSError("下载不完整或 SHA-256 不符")
            tmp.replace(path)
            return path
        except OSError as exc:
            if attempt == 2:
                raise RuntimeError(
                    f"{filename} 下载失败，已保留通过校验的文件。检查到 {urllib.parse.urlsplit(url).hostname} 的连接后重试。{exc}"
                ) from exc
            time.sleep(attempt + 1)
    raise RuntimeError("下载失败")


def pins(key):
    return json.loads((SKILL / "scripts/locks" / (key + ".json")).read_text(encoding="utf-8"))


def gather(key, groups, offline):
    records = {url: digest for group in groups.values() for url, digest in group.values()}
    name, checksum = FF[key]
    archive = f"https://media.githubusercontent.com/media/zackees/ffmpeg_bins/main/v8.0/{name}.zip"
    records[archive] = checksum
    if "separation" in groups:
        records.update({url: rt.DIGESTS[k] for k, url in MODELS.items()})
    CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        downloaded = [pool.submit(fetch, row, offline) for row in records.items()]
        files = {}
        for i, done in enumerate(concurrent.futures.as_completed(downloaded), 1):
            f = done.result()
            files[f.name] = f
            if i % 15 == 0 or i == len(records):
                print(f"  已校验 {i}/{len(records)}", flush=True)
    return files, files[name + ".zip"]


def run(*cmd):
    subprocess.run([str(i) for i in cmd], check=True, cwd=KIT)


def install_env(name, groups, files):
    py = rt.vpython(name, ROOT)
    if not py.is_file():
        require(
            not (ROOT / name).exists(),
            f"{name} 目录不完整，保留现场。请改用新的 LINZE_HOME 安装。",
        )
        version = "3.11.16" if name == "separation" else "3.12.14"
        run(
            UV,
            "venv",
            "--offline",
            "--managed-python",
            "--python",
            version,
            ROOT / name,
        )
    for tag in ["build", name] if name == "separation" else [name]:
        paths = [files[urllib.parse.unquote(url.split("/")[-1])] for url, _ in groups[tag].values()]
        run(
            UV,
            "pip",
            "install",
            "-q",
            "--offline",
            "--no-index",
            "--python",
            py,
            "--no-deps",
            "--no-build-isolation",
            "--link-mode",
            "copy",
            *paths,
        )
    run(UV, "pip", "check", "--offline", "--python", py)


def put(stream, destination, digest=None, executable=False):
    destination.parent.mkdir(parents=True, exist_ok=True)
    require(not destination.is_symlink(), f"阻止写入符号链接 {destination.name}")
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as tmp:
        shutil.copyfileobj(stream, tmp)
    new = Path(tmp.name)
    try:
        if digest:
            require(rt.sha(new) == digest, f"{destination.name} 内容不完整")
        if destination.exists() and rt.sha(new) == rt.sha(destination):
            if executable and os.name != "nt":
                destination.chmod(0o700)
            return
        if executable:
            new.chmod(0o700)
        new.replace(destination)
    finally:
        new.unlink(missing_ok=True)


def install_assets(key, files, archive):
    name, digest = FF[key]
    require(rt.sha(archive) == digest, "FFmpeg 缓存已变化")
    with zipfile.ZipFile(archive) as z:
        for program in ("ffmpeg", "ffprobe"):
            filename = program + (".exe" if key == "windows" else "")
            with z.open(name + "/" + filename) as stream:
                put(stream, ROOT / "bin" / filename, executable=True)
    for model in MODELS:
        if model in files:
            with files[model].open("rb") as stream:
                put(stream, ROOT / "models" / model, rt.DIGESTS[model])


def verify_manifest():
    tree = json.loads((KIT / "files.json").read_text(encoding="utf-8"))
    required = {
        "scripts/runtime.py",
        "scripts/onecut.py",
        "scripts/picture_setup.py",
        "scripts/matte_runtime.py",
        "scripts/locks/optical-mac.json",
        "assets/voice/renaissance/LICENSE",
        "assets/voice/renaissance/smule-renaissance-small.pt",
        "scripts/performance_cover.py",
        "scripts/performance_camera.py",
        "scripts/performance_type.py",
        "scripts/session_light.py",
        "scripts/live_tone.py",
        *("assets/performance/" + f for f in rt.PERFORMANCE_PINS),
        "scripts/install_studio.py",
        "assets/vendor/manifest.json",
        "SKILL.md",
        "scripts/studio.py",
        "scripts/selftest.py",
        "assets/NotoSansSC.ttf",
        "assets/yunet.onnx",
    }
    require(required.issubset(tree), "安装清单缺少核心文件")
    for key, digest in tree.items():
        item = SKILL / key
        require(
            item.resolve().is_relative_to(SKILL)
            and not item.is_symlink()
            and item.is_file()
            and rt.sha(item) == digest,
            f"分享包有缺失或变动 {key}。请用未修改的完整压缩包重新解压。",
        )
    actual = {
        p.relative_to(SKILL).as_posix()
        for p in SKILL.rglob("*")
        if p.is_file() and p.name != ".DS_Store" and "__pycache__" not in p.parts
    }
    require(actual == set(tree), "分享包里混入清单外文件，请重新解压原包。")
    return tree


PREVIOUS = "74b7ecacffa7cb3da5e12dfd6e0d23a546cd9fa92fc5e000a362a9db7c0f6dda"


def fingerprint(folder):
    require(
        folder.is_dir() and not folder.is_symlink(),
        "已存在个人版、软链接或同名文件，未覆盖。",
    )
    items = {}
    for item in folder.rglob("*"):
        require(not item.is_symlink(), "发现链接，保留现有工作区。")
        if (
            item.is_dir()
            or item.name == ".DS_Store"
            or ("__pycache__" in item.parts and item.suffix == ".pyc")
        ):
            continue
        require(item.is_file(), "检测到特殊文件，保留原目录。")
        items[item.relative_to(folder).as_posix()] = rt.sha(item)
    return items


def previous(items):
    return hashlib.sha256(
        json.dumps(items, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest() in {
        PREVIOUS,
        "a8131b0da5bef98e7817e754888250e62e5d5d1cd7efa05f498a28dcd8b1b582",
        "c6678839e66ff5a755c3509946fd38a14aad2f3630775591eef66678edfb17f4",
        "e354928d6c08eb1f4caad0f14dabe9743affea1d9ecb787d0b45e858201b4a9e",
        "603a05fcb6fabcf674f4a05ea03c7fa6ae7550a84d1644b5a9505aacd096569c",
        "613fccb204f0ac5ebbf7864d4c8f0fdcdcb836ed855359e5a4635f7a8006ba37",
    }


def destination(tree, upgrade=False):
    preferred = Path.home() / ".agents/skills" / SKILL.name
    existing = [
        p
        for p in dict.fromkeys(
            (
                preferred,
                Path(os.getenv("CODEX_HOME", Path.home() / ".codex")) / "skills" / SKILL.name,
            )
        )
        if p.exists() or p.is_symlink()
    ]
    if not existing:
        return preferred
    require(len(existing) == 1, "已发现多个同名 Skill，保留原版。请先确认要使用哪一份。")
    dest = existing[0]
    current = fingerprint(dest)
    if current == tree:
        return dest
    require(
        previous(current),
        f"现有目录有修改或版本未知，未覆盖 {dest}。只测试工具可使用 --no-register。",
    )
    require(upgrade, "已安装旧版。若要备份旧版并更新到 4.5，请在启动命令后加 --upgrade。")
    return dest


def register(dest, tree, upgrade=False):
    require(not dest.is_symlink(), "现有路径是链接，已停止。")
    if dest.exists() and fingerprint(dest) == tree:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / SKILL.name
        for key, digest in tree.items():
            with (SKILL / key).open("rb") as src:
                put(src, stage / key, digest, executable=key.endswith("/studio"))
        require(fingerprint(stage) == tree, "新版本写入不完整，保留原版。")
        backup = None
        if dest.exists():
            require(upgrade and previous(fingerprint(dest)), "现有目录已变化，未覆盖。")
            vault = dest.parent.parent / "linze-backups"
            require(not vault.is_symlink(), "请检查备份目录，未改动旧版。")
            vault.mkdir(mode=0o700, exist_ok=True)
            backup = Path(tempfile.mkdtemp(prefix="before-4.5-", dir=vault)) / dest.name
            dest.rename(backup)
        try:
            require(not dest.is_symlink() and not dest.exists(), "出现同名路径，停止登记。")
            stage.rename(dest)
        except BaseException:
            if backup and not dest.exists() and not dest.is_symlink():
                backup.rename(dest)
            raise
        if backup:
            print(f"旧版已备份到 {backup}")


def install_vocal():
    """Private offline variant. No pkg installer or global settings are touched."""
    import voicekit as vk
    from opentune_build import PKG, PKG_HASH

    root = SKILL / "assets/voice"
    vk.inventory(root)
    record = json.loads((root / "owner-pack.json").read_text(encoding="utf-8"))
    original = SKILL / "assets/opentune-original" / PKG
    vk.check_file(original, PKG_HASH)
    host = KIT / "offline/OpenTune-Host.zip"
    vk.check_file(host, record["host"])
    cache = KIT / "offline/vocal"
    records = json.loads((SKILL / "scripts/locks/vocal-mac.json").read_text(encoding="utf-8"))
    require(len(records) == record["files"], "修音依赖不完整")
    files = []
    for url, sha in records.values():
        item = cache / urllib.parse.unquote(url.split("/")[-1])
        require(item.parent == cache and item.suffix == ".whl", "依赖名异常")
        vk.check_file(item, sha)
        files.append(item)
    files.extend(
        [
            root / "crepe/torchcrepe-0.0.24-py3-none-any.whl",
            root / "fcpe/torchfcpe-0.0.4-py3-none-any.whl",
        ]
    )
    py = rt.vpython("vocal", ROOT)
    if not py.is_file():
        require(not (ROOT / "vocal").exists(), "保留未完成的声轨环境，请更换安装目录")
        run(
            UV,
            "venv",
            "--offline",
            "--managed-python",
            "--python",
            "3.11.16",
            ROOT / "vocal",
        )
    run(
        UV,
        "pip",
        "install",
        "--offline",
        "--no-index",
        "--no-deps",
        "--python",
        py,
        "--link-mode",
        "copy",
        *files,
    )
    run(UV, "pip", "check", "--offline", "--python", py)
    with zipfile.ZipFile(host) as z:
        for info in z.infolist():
            path = ROOT / info.filename
            require(
                info.filename.startswith("OpenTune-1.8.4/") or info.filename == "vocal/shift",
                "错误的应用目录",
            )
            require(
                path.resolve().is_relative_to(ROOT.resolve())
                and ".." not in Path(info.filename).parts
                and not info.is_dir()
                and not path.is_symlink(),
                "无效应用文件",
            )
            needed = (
                info.filename in ("vocal/shift", "OpenTune-1.8.4/node")
                or "/Contents/MacOS/" in info.filename
            )
            if path.exists():
                with z.open(info) as f:
                    require(
                        rt.sha(path) == hashlib.file_digest(f, "sha256").hexdigest(),
                        "已安装宿主有本地改动，保留文件。请换新的 LINZE_HOME。",
                    )
            with z.open(info) as f:
                put(f, path, executable=needed)
    run(
        "/usr/bin/codesign",
        "--verify",
        "--strict",
        "--deep",
        vk.HOST_ROOT / "control/OpenTune.app",
    )
    run(vk.host_check(), vk.SERVER, "--help")
    run(py, "-I", "-B", "-c", "import torch, torchaudio, torchfcpe, torchcrepe")


def main():
    parser = argparse.ArgumentParser(description="林泽翻唱工作室 · 只在本机安装，不读取作品")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--core-only", action="store_true")
    parser.add_argument("--no-register", action="store_true")
    parser.add_argument(
        "--upgrade",
        action="store_true",
        help="仅备份并更新未经修改的 4.0、4.1、4.2、4.3 或 4.4 发行版",
    )
    parser.add_argument(
        "--studio",
        action="store_true",
        help="Apple 芯片 Mac 本机构建 OpenTune、修音与人像组件",
    )
    args = parser.parse_args()
    require(
        not (args.studio and (args.core_only or args.offline or MIRROR.is_dir())),
        "增强组件需联网安装，不能与 --offline 或 --core-only 混用",
    )
    if args.studio:
        require(rt.platform_key() == "mac", "增强组件需 Apple 芯片 Mac")
        require(
            subprocess.run(
                ["/usr/bin/xcode-select", "-p"], capture_output=True, check=False
            ).returncode
            == 0,
            "请先安装 Xcode 命令行工具，或省略 --studio 使用标准版。",
        )
    require(not (args.upgrade and args.no_register), "升级与跳过登记不能同时使用")
    key = rt.platform_key()
    if key == "mac":
        require(
            int(platform.mac_ver()[0].split(".")[0]) >= 15,
            "这套锁定的 OpenCV 需要 macOS 15 或以上",
        )
    tree = verify_manifest()
    dest = None if args.no_register else destination(tree, args.upgrade)
    require(not rt.OWNER and rt.ROOT == ROOT, "请在独立环境安装分享包")
    groups = pins(key)
    if args.core_only:
        groups = {"core": groups["core"]}
    print(
        "2/4  核验离线资源"
        if args.offline or MIRROR.is_dir()
        else "2/4  获取工具和模型并核对 SHA-256，重复安装会复用缓存",
        flush=True,
    )
    files, archive = gather(key, groups, args.offline or MIRROR.is_dir())
    install_assets(key, files, archive)
    for name in groups:
        if name != "build":
            print("3/4  安装独立环境", name, flush=True)
            install_env(name, groups, files)
    if "assets/voice/owner-pack.json" in tree and not args.core_only:
        require(key == "mac" and MIRROR.is_dir(), "个人修音包只在本机 Mac 离线安装")
        print("3/4  核对原件，配置独立声音环境与本地编辑器", flush=True)
        install_vocal()
        import picture_setup

        picture_setup.install(helper=(SKILL / "assets/beauty/linze-gpu").read_bytes())
        import matte_runtime

        matte_runtime.install(cache=MIRROR / "optics")
    elif args.studio:
        import install_studio

        install_studio.install()
    print("4/4  使用校准信号自检，首次可能需要一两分钟", flush=True)
    run(
        rt.vpython("core", ROOT),
        "-E",
        "-s",
        "-X",
        "utf8",
        "-B",
        SKILL / "scripts/studio.py",
        "selftest",
        "--install-progress",
        *(["--core-only"] if args.core_only else []),
        *(
            ["--require-studio"]
            if args.studio or ("assets/voice/owner-pack.json" in tree and not args.core_only)
            else []
        ),
    )
    if dest:
        register(dest, tree, args.upgrade)
        print(
            f"已安装到 {dest}\n新开 Codex 会话，输入 $linze-cover-studio。精修时附原片，只写文案给歌名和演唱信息就好。\n也可以说“给我一句只选封面、不动成片的提示词”。"
        )
    else:
        print("校验完成。没有更改 Codex 的技能目录。")
    if args.core_only:
        print("本次限基础版，未验收分离和进阶复核。再次运行普通安装即可补齐。")


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        subprocess.CalledProcessError,
        zipfile.BadZipFile,
    ) as exc:
        print("未通过安装验收。", str(exc)[:560], file=sys.stderr)
        sys.exit(1)
