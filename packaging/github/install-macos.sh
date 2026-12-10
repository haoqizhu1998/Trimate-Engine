#!/bin/bash
# Download a pinned public release, verify it, then run the existing local installer.
set -euo pipefail

HOST=""
VERSION="1.19.0"
DOWNLOAD_ONLY=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --host) HOST="${2:-}"; shift 2 ;;
    --version) VERSION="${2:-}"; shift 2 ;;
    --download-only) DOWNLOAD_ONLY=1; shift ;;
    *) echo "未知参数：$1" >&2; exit 2 ;;
  esac
done
VERSION="${VERSION#V}"
if ! [[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "版本须为 1.19.0 这样的明确版本号。" >&2; exit 2
fi
if [ "$HOST" != "deepseek-harness" ] && [ "$HOST" != "workbuddy" ]; then
  echo "请指定 --host deepseek-harness 或 --host workbuddy。" >&2; exit 2
fi
if [ "$(uname -s)" != "Darwin" ]; then
  echo "此入口仅支持 macOS；Windows 请使用 install-windows.ps1。" >&2; exit 2
fi

DOWNLOAD_DIR="$(mktemp -d "${TMPDIR:-/tmp}/trimate-github.XXXXXX")"
ASSET="Trimate-V${VERSION}.zip"
BASE="https://github.com/haoqizhu1998/Trimate-Engine/releases/download/V${VERSION}"
for NAME in "$ASSET" SHA256SUMS.txt; do
  curl --fail --location --silent --show-error --retry 2 --max-time 180 \
    --proto '=https' --proto-redir '=https' --max-filesize 52428800 \
    "$BASE/$NAME" -o "$DOWNLOAD_DIR/$NAME"
done
EXPECTED="$(awk -v name="$ASSET" '$2 == name {print $1}' "$DOWNLOAD_DIR/SHA256SUMS.txt")"
if ! [[ "$EXPECTED" =~ ^[0-9a-f]{64}$ ]]; then
  echo "Release 校验文件缺失或包含重复记录，已停止安装。" >&2; exit 1
fi
ACTUAL="$(shasum -a 256 "$DOWNLOAD_DIR/$ASSET" | awk '{print $1}')"
if [ "$EXPECTED" != "$ACTUAL" ]; then
  echo "安装包 SHA-256 不匹配，已停止安装。" >&2; exit 1
fi
ditto -x -k "$DOWNLOAD_DIR/$ASSET" "$DOWNLOAD_DIR/bundle"
PACK_VERSION="$(plutil -extract release_version raw -o - "$DOWNLOAD_DIR/bundle/release.json")"
if [ "$PACK_VERSION" != "$VERSION" ]; then
  echo "包内版本与 Release 不一致，已停止安装。" >&2; exit 1
fi
if [ "$DOWNLOAD_ONLY" -eq 1 ]; then
  echo "$DOWNLOAD_DIR/bundle"
  exit 0
fi
bash "$DOWNLOAD_DIR/bundle/install/macOS/安装Trimate.command" --automated "$HOST"
