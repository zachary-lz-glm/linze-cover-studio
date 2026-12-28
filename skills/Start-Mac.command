#!/bin/bash
# The macOS and Linux entry points depend only on standard shell tools.
set -eu
umask 077
cd "$(dirname "$0")"
KIT="$PWD"
case "$(uname -s)-$(uname -m)" in
 Darwin-arm64)
    FILE=2a/33/ef14dc7c9c4cfaf0c3a4aed5a298b76b5dea94c75b233f7620c49c9b2e09/uv-0.12.13-py3-none-macosx_11_0_arm64.whl
    HASH=f86e5f02883c2e7a21bf522f4aa520c20d4f779d9a3368fbd6cdfe4a8f9549b5
    if [ "$(sw_vers -productVersion | cut -d. -f1)" -lt 15 ]; then echo '需要 macOS 15 或更高版本。'; exit 2; fi
    ;;
 Linux-x86_64)
    FILE=0c/31/f774e18ea9282f63fb3a4f83db8b818b860fb10efda1d295e4547e993bf8/uv-0.12.13-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl
    HASH=5312891392eb5b72eaca9b880e85fe3e706a2b11342e59f7a5cf0304d14d5cc5
    ;;
 *) echo "这份包支持 Apple 芯片 Mac 与 Linux x86_64。Windows x64 请运行 Start-Windows.cmd。"; exit 2;;
esac
unset PYTHONHOME PYTHONPATH VIRTUAL_ENV CONDA_PREFIX LINZE_RUNTIME LINZE_CHECKPOINTS LINZE_FACE_MODEL LINZE_FFMPEG_DIR UV_PYTHON UV_PYTHON_INSTALL_MIRROR UV_PYTHON_DOWNLOADS_JSON_URL UV_INSECURE_HOST
export PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 UV_NO_CONFIG=1
export LINZE_HOME="${LINZE_HOME:-$HOME/.linze-cover-studio}"
case "$LINZE_HOME" in /*) ;; *) echo "LINZE_HOME 需使用绝对路径。"; exit 2;; esac
ROOT="$LINZE_HOME/v4"
export UV_PYTHON_INSTALL_DIR="$ROOT/python" UV_CACHE_DIR="$ROOT/uv-cache"
offline=0
for flag in "$@"; do
    case "$flag" in
    --offline) offline=1 ;;
    --core-only|--no-register|--upgrade|--studio) ;;
    *) echo "参数可用 --studio、--offline、--core-only、--no-register、--upgrade"; exit 2;;
    esac
done
cache="$ROOT/cache"
mkdir -p "$cache"
if [ -d "$KIT/offline" ]; then
    offline=1
    cache="$KIT/offline"
fi
echo "林泽翻唱工作室   1/4  正在准备独立环境"
echo "不需要管理员权限。不会读取作品、上传或发帖。安装中断后可原样重试。"
whl="$cache/uv.whl"
check_uv() {
    [ -f "$whl" ] || return 1
    if command -v shasum >/dev/null; then
        actual=$(shasum -a 256 "$whl" | cut -d' ' -f1)
    else
        actual=$(sha256sum "$whl" | cut -d' ' -f1)
    fi
    [ "$actual" = "$HASH" ]
}
if ! check_uv; then
    if [ "$offline" = 1 ]; then echo "离线文件 uv.whl 缺失或校验失败。"; exit 1; fi
    curl --fail --location --silent --show-error --retry 3 --proto '=https' --proto-redir '=https' "https://files.pythonhosted.org/packages/$FILE" -o "$whl.part"
    mv "$whl.part" "$whl"
    check_uv || { echo "uv 校验失败，安装已停止。"; exit 1; }
fi
uv="$ROOT/uv"
unzip -p "$whl" uv-0.12.13.data/scripts/uv > "$uv.new.$$"
chmod 700 "$uv.new.$$"
mv "$uv.new.$$" "$uv"
if [ "$offline" = 1 ]; then
    export UV_OFFLINE=1
    "$uv" python install --no-bin --mirror "file://$cache/mirror" 3.12.14 3.11.16
else
    "$uv" python install --no-bin 3.12.14 3.11.16
fi
python=$("$uv" python find --offline --managed-python 3.12.14)
"$python" -I -X utf8 -B "$KIT/install.py" "$@"
