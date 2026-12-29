"""Optional temporal matte. Use the review interpreter and a private wheel target.
Weights and the shared library remain outside the editor. Do not keep a frame cache.
"""

import json
import os
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import runtime as rt

NAME = "rvm_mobilenetv3_fp32.onnx"
MODEL_HASH = "88d4531297118f595bf2fd60f6f566aec2e559393802d1f436c380f0cbbd2828"
SOURCE = "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/" + NAME
WHEELS = rt.HERE / "locks/optical-mac.json"
ENGINE = rt.ROOT / "picture" / "ort-1.32.0-py312"
CACHE = rt.ROOT / "picture" / "wheels"


def model_path():
    path = rt.HERE.parent / "assets/beauty" / NAME
    return path if path.is_file() else ENGINE.parent / NAME


def status():
    p = model_path()
    return {
        "model": p.is_file() and not p.is_symlink() and rt.sha(p) == MODEL_HASH,
        "worker": (ENGINE / "onnxruntime/__init__.py").is_file() and rt.vpython("review").is_file(),
    }


def verify(target=ENGINE):
    if not status()["model"]:
        raise ValueError("RVM 模型校验未通过")
    test = subprocess.run(
        [rt.vpython("review"), "-I", "-B", Path(__file__).resolve(), "verify", target],
        capture_output=True,
        check=False,
        timeout=60,
    )
    if test.returncode or test.stdout.strip() != b"matte-ready":
        raise ValueError(
            "RVM 两帧连续推理未通过，请检查模型和复核环境。"
            + test.stderr.decode(errors="replace")[-200:]
        )


def wheel_sources():
    for url, digest in json.loads(WHEELS.read_text(encoding="utf8")).values():
        filename = urllib.parse.unquote(url.rsplit("/", 1)[-1])
        if (
            not url.startswith("https://files.pythonhosted.org/")
            or Path(filename).name != filename
            or not filename.endswith(".whl")
        ):
            raise ValueError("画面扩展依赖地址异常")
        yield filename, url, digest


def install(fetch=None, cache=CACHE, uv=None):
    if rt.platform_key() != "mac":
        raise ValueError("此 RVM 依赖清单仅匹配 Apple 芯片 Mac")
    if fetch and not model_path().exists():
        fetch((model_path(), SOURCE, MODEL_HASH))
    if ENGINE.exists():
        verify()
        return
    files = []
    for filename, url, digest in wheel_sources():
        p = Path(cache) / filename
        if fetch and not p.exists():
            fetch((p, url, digest))
        if p.is_symlink() or not p.is_file() or rt.sha(p) != digest:
            raise ValueError("合成组件依赖校验失败 " + filename)
        files.append(p)
    ENGINE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ENGINE.parent) as folder:
        assembled = Path(folder) / "installed"
        subprocess.run(
            [
                uv or rt.ROOT / "uv",
                "pip",
                "install",
                "--offline",
                "--no-index",
                "--no-deps",
                "--link-mode",
                "copy",
                "--target",
                assembled,
                "--python",
                rt.vpython("review"),
                *files,
            ],
            check=True,
        )
        verify(assembled)
        assembled.rename(ENGINE)


def serve(args):
    from importlib.metadata import version

    import numpy as np

    sys.path.insert(0, str(Path(args[1]).resolve()))
    import onnxruntime as ort

    if ort.__version__ != "1.32.0" or version("protobuf") != "7.37.1":
        raise ValueError("画面扩展版本不同")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(
        str(model_path()), sess_options=options, providers=["CPUExecutionProvider"]
    )
    states = [np.zeros((1, 1, 1, 1), np.float32)] * 4
    size = 64 if args[0] == "verify" else int(args[0])
    if not 64 <= size <= 1024:
        raise ValueError("无效分区尺寸")
    down = np.float32([min(1.0, 432 / size)])
    count = 0
    while True:
        if args[0] == "verify":
            if count == 2:
                print("matte-ready", flush=True)
                return
            raw = bytes([87, 104, 120]) * (size * size)
        else:
            raw = sys.stdin.buffer.read(size * size * 3)
            if not raw:
                return
        x = (
            np.frombuffer(raw, np.uint8)
            .reshape(1, size, size, 3)
            .transpose(0, 3, 1, 2)
            .astype("float32")
            / 255
        )
        _, alpha, *states = session.run(
            None,
            {
                "src": x,
                "r1i": states[0],
                "r2i": states[1],
                "r3i": states[2],
                "r4i": states[3],
                "downsample_ratio": down,
            },
        )
        if alpha.shape != (1, 1, size, size) or not np.isfinite(alpha).all():
            raise ValueError("分区模型输出无效")
        count += 1
        if args[0] != "verify":
            sys.stdout.buffer.write((alpha.clip(0, 1) * 255 + 0.5).astype(np.uint8).tobytes())
            sys.stdout.buffer.flush()


class Matte:
    def __init__(self, size):
        if not all(status().values()):
            raise ValueError("RVM 组件未安装或权重已变动")
        self.size = size
        self.proc = subprocess.Popen(
            [rt.vpython("review"), "-I", "-B", Path(__file__).resolve(), str(size), ENGINE],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )

    def run(self, patch):
        import select
        import time

        import numpy as np

        if patch.shape != (self.size, self.size, 3) or patch.dtype != np.uint8:
            raise ValueError("人物区域尺寸不一致")
        buf = memoryview(np.ascontiguousarray(patch)).cast("B")
        resp = bytearray()
        a = self.proc.stdin.fileno()
        b = self.proc.stdout.fileno()
        start = time.monotonic()
        amount = self.size**2
        while buf or len(resp) < amount:
            wait = max(0.0, 30 - (time.monotonic() - start))
            if wait == 0:
                raise ValueError("人物分区耗时过长")
            read, write, _ = select.select([b], [a] if buf else [], [], wait)
            if write:
                buf = buf[os.write(a, buf[:8192]) :]
            if read:
                piece = os.read(b, min(65536, amount - len(resp)))
                if not piece:
                    raise ValueError("人物分区中断")
                resp.extend(piece)
        return np.frombuffer(resp, np.uint8).reshape(self.size, self.size)

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()


if __name__ == "__main__":
    serve(sys.argv[1:])
