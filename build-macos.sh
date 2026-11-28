#!/bin/bash
set -euo pipefail

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$ROOT"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "此脚本必须在 macOS 上运行。PyInstaller 不能从 Windows 交叉生成 macOS 应用。" >&2
  exit 1
fi

PYTHON="${PYTHON:-python3}"
VENV="$ROOT/.venv-macos-build"
APP="$ROOT/dist/OpenKPaike.app"
ARCHIVE="$ROOT/dist/OpenKPaike-macOS-$(uname -m).zip"

if ! command -v "$PYTHON" >/dev/null 2>&1; then
  echo "未找到 python3。请先安装 Python 3.10 或更高版本。" >&2
  exit 1
fi

"$PYTHON" -m venv "$VENV"
"$VENV/bin/python" -m pip install --upgrade pip
"$VENV/bin/python" -m pip install -r requirements.txt "pyinstaller>=6.10"
"$VENV/bin/python" -m PyInstaller --noconfirm --clean OpenKPaike.spec

if [[ ! -d "$APP" ]]; then
  echo "打包失败：没有生成 $APP" >&2
  exit 1
fi

# Ad-hoc signing is enough for local distribution. Public distribution without
# an Apple Developer ID may still require Finder's right-click Open action.
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

rm -f "$ARCHIVE"
ditto -c -k --sequesterRsrc --keepParent "$APP" "$ARCHIVE"

echo "macOS 应用：$APP"
echo "可分发包：$ARCHIVE"
