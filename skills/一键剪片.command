#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")"
if [ -x "$PWD/linze-cover-studio/scripts/studio" ]; then
    studio="$PWD/linze-cover-studio/scripts/studio"
elif [ -x "$HOME/.codex/skills/linze-cover-studio/scripts/studio" ]; then
    studio="$HOME/.codex/skills/linze-cover-studio/scripts/studio"
else
    studio="$HOME/.agents/skills/linze-cover-studio/scripts/studio"
fi
if [ ! -x "$studio" ]; then
    echo "请先从完整工作室安装包运行 Start-Mac.command。"
    exit 2
fi
interactive=0
if [ "$#" -eq 0 ]; then
    interactive=1
    movie=$(osascript -e 'POSIX path of (choose file with prompt "选一条单人、单曲的路演原片。全程本机处理，保留原片。" of type {"public.movie"})') || exit 0
else
    movie=$1
    shift
fi
if [ ! -f "$movie" ]; then
    echo "需要一条本地录像。"
    exit 2
fi
root="${LINZE_PROJECTS:-$HOME/Movies/林泽翻唱工作室}"
dest="$root/$(date +%Y-%m-%d_%H%M%S)_试片_$$"
echo "正在本机选段、分轨、按选定音质处理、跟拍、保护手势和选封面。较长的录像可能需要几分钟。"
echo "试片目录 $dest"
"$studio" onecut "$movie" --out "$dest" "$@"
if [ "$interactive" -eq 1 ]; then
    open -R "$dest/preview/竖屏试片.mp4"
fi
echo "可先看 preview。请核对演唱者、收尾与封面。歌词和逐字校音交给工作室听审，未上传。"
