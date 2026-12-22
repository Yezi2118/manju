#!/usr/bin/env bash
# 漫剧开源四服务 · 停止脚本
# 用法：bash service_stop.sh [images|h3|tts|music|gateway|all]
set -uo pipefail
cd "$(dirname "$0")"
RUN="$PWD/run"

stop_one() {
  local name="$1"
  local pidf="$RUN/$name.pid"
  if [ -f "$pidf" ] && kill -0 "$(cat "$pidf")" 2>/dev/null; then
    kill "$(cat "$pidf")" 2>/dev/null && echo "已停止 $name（pid $(cat "$pidf")）" || true
    rm -f "$pidf"
  else
    echo "$name 未在运行"
  fi
}

case "${1:-all}" in
  images)  stop_one images ;;
  h3)      stop_one h3 ;;
  tts)     stop_one tts-custom; stop_one tts-base ;;
  tts-custom) stop_one tts-custom ;;
  music)   stop_one music ;;
  llm)     stop_one llm ;;
  gateway) stop_one gateway ;;
  all)     for s in images h3 tts-custom tts-base music gateway; do stop_one "$s"; done ;;
  *) echo "用法：service_stop.sh [images|h3|tts|music|gateway|all]"; exit 1 ;;
esac
