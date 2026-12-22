#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")"
APP_HOME="${TRIMATE_APP_HOME:-$HOME/.local/share/athlete-growth}"
AUTOMATED=0
HOST=""
WEB=0
if [ "${1:-}" = "--web" ]; then WEB=1; fi
if [ "${1:-}" = "--automated" ]; then
  AUTOMATED=1
  HOST="${2:-}"
  if [ "$HOST" != "codex" ] && [ "$HOST" != "workbuddy" ] && [ "$HOST" != "deepseek-harness" ]; then
    echo "自动安装须指定 deepseek-harness、workbuddy 或 codex 宿主。" >&2
    exit 2
  fi
fi
on_error() {
  echo "安装未完成，请查看上方错误并确认网络可用后重试。" >&2
  if [ "$AUTOMATED" -eq 0 ]; then read -r -p "按回车关闭窗口..." _; fi
}
trap on_error ERR
WHEELS=(./athlete_growth-*.whl)
if [ "${#WHEELS[@]}" -ne 1 ] || [ ! -f "${WHEELS[0]}" ]; then
  echo "安装包缺少产品文件或混有多个版本，请将新 ZIP 完整解压到空目录。"
  if [ "$AUTOMATED" -eq 0 ]; then read -r -p "按回车关闭窗口..." _; fi
  exit 1
fi
WHEEL="${WHEELS[0]}"

PYTHON="$APP_HOME/venv/bin/python"
CLI="$APP_HOME/venv/bin/athlete-growth"
web_status() {
  "$PYTHON" -I check-web-install.py "$WHEEL" "$CLI"
}
if [ "$WEB" -eq 1 ] && [ -x "$PYTHON" ]; then
  STATUS="$(web_status)"
  if [ "$STATUS" = ready ]; then exec "$CLI" web --open; fi
  echo "正在更新 Trimate 网页，保留现有个人档案。"
fi

echo "Trimate安装到：$APP_HOME"
echo "个人训练数据保存在：${ATHLETE_GROWTH_HOME:-$HOME/.athlete-growth}"
echo "首次安装需要网络下载 Python 运行环境和依赖。"
mkdir -p "$APP_HOME"

if command -v uv >/dev/null 2>&1; then
  UV_BIN="$(command -v uv)"
elif [ -x "$HOME/.local/bin/uv" ]; then
  UV_BIN="$HOME/.local/bin/uv"
else
  echo "正在从 Astral 官方站安装 uv 运行环境管理器..."
  curl --fail --location --silent --show-error --proto '=https' --tlsv1.2 \
    https://astral.sh/uv/install.sh -o "$APP_HOME/uv-install.sh"
  UV_NO_MODIFY_PATH=1 sh "$APP_HOME/uv-install.sh"
  UV_BIN="$HOME/.local/bin/uv"
  if [ ! -x "$UV_BIN" ]; then
    echo "uv 未安装成功，请检查网络后重试。"
    if [ "$AUTOMATED" -eq 0 ]; then read -r -p "按回车关闭窗口..." _; fi
    exit 1
  fi
fi

if [ ! -x "$APP_HOME/venv/bin/python" ]; then
  "$UV_BIN" venv --python 3.12 "$APP_HOME/venv"
fi
"$UV_BIN" pip install --reinstall-package athlete-growth \
  --python "$APP_HOME/venv/bin/python" "$WHEEL"

if [ "$WEB" -eq 1 ]; then
  if [ ! -x "$CLI" ] || [ "$(web_status)" != ready ]; then
    echo "安装后网页版本核对失败，请关闭旧服务后重新安装。" >&2
    exit 1
  fi
  exec "$CLI" web --open
fi

if [ ! -x "$APP_HOME/venv/bin/athlete-growth-mcp" ]; then
  echo "安装未完成：MCP 入口不存在。"
  if [ "$AUTOMATED" -eq 0 ]; then read -r -p "按回车关闭窗口..." _; fi
  exit 1
fi

cp "开始使用.command" "$APP_HOME/开始使用.command"
chmod 700 "$APP_HOME/开始使用.command"
cp "卸载Trimate.command" "$APP_HOME/卸载Trimate.command"
chmod 700 "$APP_HOME/卸载Trimate.command"
if [ "$AUTOMATED" -eq 1 ]; then
  "$APP_HOME/venv/bin/python" "bootstrap-local.py" --host "$HOST" \
    --cli "$APP_HOME/venv/bin/athlete-growth"
  exit 0
fi
echo "请选择使用 Trimate 的客户端：1 DeepSeek Harness；2 WorkBuddy；3 Codex。"
read -r -p "选择 [1]：" HOST_CHOICE
case "${HOST_CHOICE:-1}" in
  1) HOST="deepseek-harness" ;;
  2) HOST="workbuddy" ;;
  3) HOST="codex" ;;
  *) echo "选择无效，请重新运行安装程序。" >&2; exit 2 ;;
esac
"$APP_HOME/venv/bin/python" "bootstrap-local.py" --host "$HOST" \
  --cli "$APP_HOME/venv/bin/athlete-growth"
echo "本机安装和自检完成。请在所选客户端打开上方 workspace 目录，信任后新建对话。"
echo "设备授权可在首次对话中按需完成。"
read -r -p "按回车关闭窗口..." _
