#!/bin/bash
# StopWatch 安装入口。只负责找到一个能用的 Python，然后交给 setup/installer.py。
#   ./install.sh            从头装到"签好名的固件"，最后问你要不要刷
#   ./install.sh --help     全部命令
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
for p in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
    exec "$p" "$HERE/setup/installer.py" "$@"
  fi
done
echo "没找到 Python 3.9 或更新的版本。"
echo "macOS：先运行 xcode-select --install，装完再来。Linux：用系统的软件管理器装 python3。"
exit 1
