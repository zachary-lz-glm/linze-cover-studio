#!/usr/bin/env bash
# Linze Cover Studio. Download the fixed release bundle and verify it before extraction.
# The function is invoked only once its entire body has been read from stdin.
linze_install() (
    set -euo pipefail
    umask 077
    local version='v4.4.0'
    local asset='linze-cover-studio.zip'
    local digest='5baa822a5ad77ca296c32bf3c47895cee513872d4f58608885ee4be3e0ad465b'
    local url="https://github.com/zachary-lz-glm/linze-cover-studio/releases/download/$version/$asset"
    local work zip actual flag local_file=''
    local args=()
    case "$(uname -s)-$(uname -m)" in
        Darwin-arm64)
            if [ "$(sw_vers -productVersion | cut -d. -f1)" -lt 15 ]; then
                echo "需要 macOS 15 或更新版本。" >&2
                exit 2
            fi ;;
        Linux-x86_64) echo "Linux x86_64 目前为实验支持。" >&2 ;;
        *) echo "支持 Apple 芯片 Mac 和 Linux x86_64。Windows 请使用 Release 的 ZIP。" >&2; exit 2 ;;
    esac
    for flag in "$@"; do
        case "$flag" in
            --studio|--core-only|--no-register|--upgrade) args+=("$flag") ;;
            --file=*) local_file="${flag#--file=}" ;;
            --help) echo "bash install.sh [--studio] [--core-only] [--no-register] [--upgrade] [--file=/path/to/linze-cover-studio.zip]"; exit 0 ;;
            *) echo "不支持的参数。使用 --help 查看选项。" >&2; exit 2 ;;
        esac
    done
    for tool in curl unzip mktemp cut; do
        command -v "$tool" >/dev/null || { echo "缺少 $tool" >&2; exit 2; }
    done
    work=$(mktemp -d "${TMPDIR:-/tmp}/linze-studio.XXXXXXXX")
    # Only the throwaway ZIP and its extracted installer live here.
    trap 'if [ -n "$work" ] && [ -d "$work" ]; then rm -rf -- "$work"; fi' EXIT
    zip="$work/$asset"
    if [ -n "$local_file" ]; then
        cp -- "$local_file" "$zip"
    else
        echo "林泽翻唱工作室  $version   正在下载并校验安装包…"
        curl -q --fail --show-error --silent --location --retry 3 --connect-timeout 25 \
            --proto '=https' --proto-redir '=https' "$url" --output "$zip"
    fi
    if command -v shasum >/dev/null; then
        actual=$(shasum -a 256 < "$zip" | cut -d' ' -f1)
    elif command -v sha256sum >/dev/null; then
        actual=$(sha256sum < "$zip" | cut -d' ' -f1)
    else
        echo "需要 shasum 或 sha256sum，未解压安装包。" >&2
        exit 2
    fi
    if [ "$actual" != "$digest" ]; then
        echo "安装包 SHA-256 不匹配，已停止。请从项目 Releases 重新下载。" >&2
        exit 1
    fi
    unzip -q "$zip" -d "$work"
    bash "$work/Linze-Studio/Start-Mac.command" ${args[@]+"${args[@]}"} </dev/null
)
linze_install "$@"
