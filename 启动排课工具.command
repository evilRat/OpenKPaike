#!/bin/sh
set -e
cd "$(dirname "$0")"
if command -v python3 >/dev/null 2>&1; then
  exec python3 app.py
fi
echo "未找到 Python 3，请先安装 Python 3.10 或更高版本。"
read -r _
