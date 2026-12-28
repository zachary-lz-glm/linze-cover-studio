#!/bin/bash
# Double-click entry for an explicit full Apple Silicon install.
set -eu
cd "$(dirname "$0")"
if [ -d offline ]; then
    exec /bin/bash Start-Mac.command --offline "$@"
fi
echo "完整安装将从各项目上游下载并校验声音与画面组件，在本机编译。请预留 12 GB。"
exec /bin/bash Start-Mac.command --studio "$@"
