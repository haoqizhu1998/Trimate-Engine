#!/bin/bash
set -eu
cd "$(dirname "$0")"
if ! bash ./安装Trimate.command --web; then
  echo "Trimate 未能启动，请查看上方提示。" >&2
  if [ -t 0 ]; then read -r -p "按回车关闭窗口..." _; fi
  exit 1
fi
