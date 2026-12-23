#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════
# 漫剧开源四服务 · 启停脚本（按显存档位分时复用单卡）
#
# 端口约定：9100 网关（对外唯一入口）· 9101 出图 · 9102 H3
#           9103 TTS-CustomVoice · 9104 Music3 · 9105 TTS-Base
#
# 用法：
#   TIER=24g bash service_start.sh 24g        # 网关+TTS 常驻，其余按需
#   bash service_start.sh images              # 按需启动单个服务
#   bash service_start.sh all48               # 48G 档常驻组
#   bash service_stop.sh [名字|all]
# ══════════════════════════════════════════════════════════════
set -euo pipefail
cd "$(dirname "$0")"

TIER="${TIER:-24g}"
VENV="${VENV:-$PWD/venvs}"
MODELS_ROOT="${MODELS_ROOT:-/root/cloud/models}"
LOGS="$PWD/logs"; RUN="$PWD/run"; mkdir -p "$LOGS" "$RUN"
export HF_HUB_OFFLINE="${HF_HUB_OFFLINE:-1}"
unset HTTP_PROXY HTTPS_PROXY http_proxy https_proxy ALL_PROXY all_proxy || true

log() { printf '\033[1;32m[服务]\033[0m %s\n' "$*"; }

# 各 venv 的 bin 置顶注入 PATH：服务内 subprocess 会按名字找 CLI
# （sglang JIT 的 ninja、hf/modelscope 等——venv python 直跑不带这些目录）
export PATH="$VENV/images/bin:$VENV/omni/bin:$VENV/music/bin:$VENV/gateway/bin:$PATH"

QWEN_ROOT="${QWEN_ROOT:-/root/models/qwen-image-2.1}"; [ -d "$QWEN_ROOT" ] || QWEN_ROOT="$MODELS_ROOT/qwen-image-2.1"
QWEN_DIR="$QWEN_ROOT"
TTS_CKPT="Qwen/Qwen3-TTS-12Hz-1.7B"   # vLLM 直接用 HF id；已下载时走本地目录
TTS_ROOT="${TTS_ROOT:-/root/models_tts}"; [ -d "$TTS_ROOT" ] || TTS_ROOT="$MODELS_ROOT/qwen3-tts"
TTS_CUSTOM="${TTS_CUSTOM:-$TTS_ROOT/custom}"
TTS_BASE_DIR="${TTS_BASE_DIR:-$TTS_ROOT/base}"
H3_DIR="${H3_DIR:-$MODELS_ROOT/minimax-h3}"
MUSIC_ROOT="${MUSIC_ROOT:-/root/models_music}"; [ -d "$MUSIC_ROOT" ] || MUSIC_ROOT="$MODELS_ROOT/minimax-music3"
MUSIC_DIR="${MUSIC_DIR:-$MUSIC_ROOT}"
[ -d "$TTS_CUSTOM" ] || TTS_CUSTOM="Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
[ -d "$TTS_BASE_DIR" ] || TTS_BASE_DIR="Qwen/Qwen3-TTS-12Hz-1.7B-Base"

start_bg() {  # start_bg <名字> <venv> <日志> -- <命令...>
  local name="$1" venv="$2" logf="$3"; shift 3; shift  # 吃掉 --
  if [ -f "$RUN/$name.pid" ] && kill -0 "$(cat "$RUN/$name.pid")" 2>/dev/null; then
    log "$name 已在运行（pid $(cat "$RUN/$name.pid")）"; return 0
  fi
  ( nohup "$@" >"$LOGS/$logf" 2>&1 & echo $! >"$RUN/$name.pid" )
  log "$name 启动（pid $(cat "$RUN/$name.pid")，日志 logs/$logf）"
}

wait_http() {  # wait_http <名字> <url> <最长秒>
  local name="$1" url="$2" deadline=$(( $(date +%s) + $3 ))
  while [ "$(date +%s)" -lt "$deadline" ]; do
    if curl -sf -o /dev/null "$url"; then log "$name 探活通过 $url"; return 0; fi
    if [ -f "$RUN/$name.pid" ] && ! kill -0 "$(cat "$RUN/$name.pid")" 2>/dev/null; then
      log "$name 进程退出！日志尾部："; tail -20 "$LOGS/$name.log" || true; return 1
    fi
    sleep 5
  done
  log "$name 探活超时，日志尾部："; tail -20 "$LOGS/$name.log" || true; return 1
}

start_images() {  # 24G 卡：全驻留快档 + expandable_segments（大画布 i2i 激活峰值 ~8G，防碎片 OOM）
  [ -d "$QWEN_DIR" ] || { echo "缺 $QWEN_DIR，先跑 download_models.py --only images"; return 1; }
  start_bg images "$VENV/images" images.log -- env PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True \
    "$VENV/images/bin/sglang" serve \
    --model-path "$QWEN_DIR" --host 127.0.0.1 --port 9101 --performance-mode speed
}
start_h3() {  # 单卡块级 offload 档（官方 recipe）；需 ffmpeg 与大内存，见 README
  start_bg h3 "$VENV/omni" h3.log -- env CUDA_VISIBLE_DEVICES="${H3_CUDA:-0}" \
    VLLM_WORKER_MULTIPROC_METHOD=spawn VLLM_OMNI_VIDEO_SYNC_TIMEOUT=14400 \
    "$VENV/omni/bin/vllm" serve "$H3_DIR" --omni --host 127.0.0.1 --port 9102 \
    --trust-remote-code --task-type fl2va --num-gpus 1 \
    --diffusion-offload-config '{"mode":"layer","components":["dit","text_encoder"]}' \
    --enforce-eager --diffusion-attention-backend FLASH_ATTN
}
start_tts_custom() {
  # 配额按卡容量自适应：48G 用 0.15（约8.6G），24G 用 0.28（约6.8G，KV 需 ≥0.44G）
  _TOT=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1)
  if [ "${_TOT:-0}" -lt 40000 ]; then _TQ=0.28; else _TQ=0.15; fi
  start_bg tts-custom "$VENV/omni" tts-custom.log -- "$VENV/omni/bin/vllm" serve \
    "$TTS_CUSTOM" --omni --host 127.0.0.1 --port 9103 --trust-remote-code \
    --stage-overrides "{\"0\":{\"enforce_eager\":true,\"gpu_memory_utilization\":${_TQ}},\"1\":{\"enforce_eager\":true,\"gpu_memory_utilization\":${_TQ}}}"
}

start_tts() {
  start_tts_custom
  start_bg tts-base "$VENV/omni" tts-base.log -- "$VENV/omni/bin/vllm" serve \
    "$TTS_BASE_DIR" --omni --host 127.0.0.1 --port 9105 --trust-remote-code \
    --stage-overrides '{"0":{"enforce_eager":true,"gpu_memory_utilization":0.15},"1":{"enforce_eager":true,"gpu_memory_utilization":0.15}}'
}
start_music() {
  start_bg music "$VENV/music" music.log -- "$VENV/music/bin/sgl-omni" serve \
    --model-path "$MUSIC_DIR" --host 127.0.0.1 --port 9104
}
LLM_DIR="${LLM_DIR:-/root/cloud/models/qwen3-8b}"
start_llm() {  # 自托管剧本 LLM（错峰用：纯文字阶段在线，出图/视频阶段让位）
  [ -d "$LLM_DIR" ] || { echo "缺 $LLM_DIR，先下载 Qwen3-8B"; return 1; }
  # bf16 权重 16G：24G 卡 0.88 独占（KV 留 ~3G）；48G 卡 0.48 可与出图/配音共存
  _LT=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1)
  if [ -n "${LLM_MEM_FRAC:-}" ]; then _LQ="${LLM_MEM_FRAC}"
  elif [ "${_LT:-0}" -lt 40000 ]; then _LQ=0.88; else _LQ=0.48; fi
  start_bg llm "$VENV/omni" llm.log -- "$VENV/omni/bin/vllm" serve \
    "$LLM_DIR" --host 127.0.0.1 --port 9107 --trust-remote-code \
    --served-model-name qwen3-8b \
    --gpu-memory-utilization "$_LQ" --max-model-len 16384
}
start_gateway() {
  GATEWAY_PORT="${GATEWAY_PORT:-9100}" GATEWAY_TOKEN="${GATEWAY_TOKEN:-}" \
  GATEWAY_DATA="$PWD/gateway_data" \
  UPSTREAM_IMAGES="http://127.0.0.1:9101" UPSTREAM_H3="http://127.0.0.1:9102" \
  UPSTREAM_TTS_CUSTOM="http://127.0.0.1:9103" UPSTREAM_TTS_BASE="http://127.0.0.1:9105" \
  UPSTREAM_MUSIC="http://127.0.0.1:9104" UPSTREAM_LLM="http://127.0.0.1:9107" \
  UPSTREAM_H3_MODE="${UPSTREAM_H3_MODE:-comfy}" COMFY_URL="${COMFY_URL:-http://127.0.0.1:9106}" \
  COMFY_INPUT="${COMFY_INPUT:-$PWD/comfyui/input}" \
  H3_STEPS="${H3_STEPS:-20}" H3_TURBO="${H3_TURBO:-1}" \
  H3_TURBO_LORA="${H3_TURBO_LORA:-minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors}" \
  H3_TURBO_STEPS="${H3_TURBO_STEPS:-4}" H3_TIMEOUT="${H3_TIMEOUT:-1800}" \
    start_bg gateway "$VENV/gateway" gateway.log -- "$VENV/gateway/bin/python" gateway.py
}

case "${1:-$TIER}" in
  images)  start_images ;;
  h3)      start_h3 ;;
  tts)     start_tts ;;
  tts-custom) start_tts_custom ;;
  auto)
    # 按显卡容量自动选档：>=40G 用 all48，否则用 24g 档
    _TOT=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1)
    if [ "${_TOT:-0}" -ge 40000 ]; then
      log "auto 档：检测到 ${_TOT}MiB，走 all48"
      start_gateway; start_tts_custom; sleep 150; start_images
    else
      log "auto 档：检测到 ${_TOT}MiB，走 24g（网关+TTS 常驻，出图按需）"
      start_gateway; start_tts_custom
    fi
    ;;
  music)   start_music ;;
  llm)     start_llm ;;
  gateway) start_gateway ;;
  24g)
    start_gateway; start_tts
    log "24g 档：网关+双 TTS 已起。出图/视频/配乐按需：bash service_start.sh images|h3|music"
    wait_http gateway http://127.0.0.1:9100/healthz 30 || true
    ;;
  all48)
    start_gateway; start_tts_custom
    log "等待 TTS 占位后延时 150s 再拉出图（auto-tune 需看到真实空闲显存）"
    sleep 150
    start_images
    log "48g 档：网关+TTS-Custom+出图 常驻（先 TTS 后出图防装载竞态）；TTS-Base/H3/Music3 按需"
    ;;
  all80)
    start_gateway; start_tts; start_images; start_music
    log "80g 档：网关+TTS+出图+配乐常驻；H3 分时"
    ;;
  *) echo "用法：service_start.sh [24g|all48|all80|images|h3|tts|music|gateway]"; exit 1 ;;
esac
