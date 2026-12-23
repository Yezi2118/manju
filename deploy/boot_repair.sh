#!/bin/bash
# 漫剧工作流开机自修复（幂等；由 /scripts/start.d/99-manju-boot.sh 在每次开机自动调用）
# 修三件事：① xgcos 重链剥执行权限的 CUDA 二进制（三次时间窗重扫防竞态）
#           ② GPU 心跳进程（对抗平台"闲置半小时自动关机"）
#           ③ 服务栈自动拉起（开关：/root/deploy/autostart.off 存在则跳过）
# 日志：/root/deploy/logs/boot_repair.log
LOGTAG="[boot_repair $(date '+%F %T')]"
log(){ echo "$LOGTAG $*"; }
log "begin"

fix_pass(){
  local fixed=0 f tgt dd
  local dirs="/usr/local/cuda/bin /usr/local/cuda/nvvm/bin /usr/local/cuda/nvvm/lib64 /usr/local/cuda/lib64"
  for d in $dirs; do
    [ -d "$d" ] || continue
    while IFS= read -r f; do
      tgt=$(readlink "$f")
      case "$tgt" in
        *.xgcos*|*.links*)
          if [ ! -x "$f" ] || [ ! -e "$f" ]; then
            if [ -e "$tgt" ]; then
              dd=$(dirname "$f")
              cp --dereference "$tgt" "$dd/.mrfix" && chmod 755 "$dd/.mrfix" && mv -f "$dd/.mrfix" "$f" && { log "fixed: $f"; fixed=1; }
            fi
          fi
        ;;
      esac
    done < <(find "$d" -maxdepth 2 2>/dev/null)
  done
  if [ ! -e /usr/local/cuda/bin/cicc ] && [ -e /usr/local/cuda/nvvm/bin/cicc ]; then
    cp /usr/local/cuda/nvvm/bin/cicc /usr/local/cuda/bin/cicc && chmod 755 /usr/local/cuda/bin/cicc && { log "restored: /usr/local/cuda/bin/cicc"; fixed=1; }
  fi
  SP=/root/deploy/venvs/music/lib/python3.11/site-packages
  if [ -f "$SP/xgrammar/libxgrammar_bindings.so" ] && [ ! -f "$SP/tvm_ffi/lib/libxgrammar_bindings.so" ]; then
    mkdir -p "$SP/tvm_ffi/lib" && cp "$SP/xgrammar/libxgrammar_bindings.so" "$SP/tvm_ffi/lib/" && { log "xgrammar binding relocated"; fixed=1; }
  fi
  if [ "$fixed" = 1 ]; then log "pass done (some fixed)"; else log "pass clean"; fi
}
fix_pass
( sleep 60;  fix_pass ) >>/root/deploy/logs/boot_repair.log 2>&1 &
( sleep 300; fix_pass ) >>/root/deploy/logs/boot_repair.log 2>&1 &

if ! pgrep -f gpu_heartbeat.py >/dev/null 2>&1; then
  ( setsid nohup python3 /root/gpu_heartbeat.py >/root/gpu_heartbeat.log 2>&1 & )
  sleep 1
  pgrep -f gpu_heartbeat.py >/dev/null 2>&1 && log "heartbeat started" || log "heartbeat START-FAIL"
else
  log "heartbeat alive"
fi

# ⓪ 部署件自举：云机不固定，每次开机用账号级云存储里的最新部署件覆盖 /root/deploy
#    （约定：本地改部署件 → 推 GitHub → 同步 /root/cloud/deploy-latest/；云存储随账号走，新盒开机即最新代码）
if [ -d /root/cloud/deploy-latest ]; then
  for f in /root/cloud/deploy-latest/*; do
    [ -f "$f" ] || continue
    cp -f "$f" /root/deploy/ 2>/dev/null || true
  done
  chmod +x /root/deploy/*.sh 2>/dev/null || true
  mkdir -p /root/deploy/patches
  [ -f /root/cloud/deploy-latest/patches_scheduler_client.py ] && cp -f /root/cloud/deploy-latest/patches_scheduler_client.py /root/deploy/patches/scheduler_client.py
  log "deploy-latest synced from cloud storage"
fi
# 出图服务 zmq 崩溃补丁：sglang broker 偶发 spurious EAGAIN 带崩 lifespan（已修 scheduler_client.py）
if [ -f /root/deploy/patches/scheduler_client.py ]; then
  SP=/root/deploy/venvs/images/lib/python3.11/site-packages/sglang/multimodal_gen/runtime
  if [ -d "$SP" ] && ! grep -q "except zmq.Again" "$SP/scheduler_client.py" 2>/dev/null; then
    cp -f /root/deploy/patches/scheduler_client.py "$SP/scheduler_client.py" && log "sglang zmq patch installed"
  fi
fi
if [ -f /root/deploy/autostart.off ]; then
  log "autostart disabled by flag"
else
  if ! curl -sf -m 2 http://127.0.0.1:9106/system_stats >/dev/null 2>&1 \
     && ! pgrep -f "main.py --port 9106" >/dev/null 2>&1; then
    ( cd /root/deploy/comfyui && setsid nohup ../venvs/comfy/bin/python main.py --port 9106 --listen 127.0.0.1 >>/root/deploy/logs/comfyui.log 2>&1 & echo $! >/root/deploy/run/comfyui.pid )
    log "comfyui dispatched (9106)"
  else
    log "comfyui already up/starting"
  fi
  if ! curl -sf -m 2 http://127.0.0.1:9100/healthz >/dev/null 2>&1; then
    if [ -f /root/deploy/run/gateway.pid ] && kill -0 "$(cat /root/deploy/run/gateway.pid 2>/dev/null)" 2>/dev/null; then
      log "services mid-start (gateway pid alive)"
    else
      MODELS_ROOT=/root/cloud/models \
      UPSTREAM_H3_MODE=comfy COMFY_URL=http://127.0.0.1:9106 \
      H3_TURBO=1 H3_TURBO_LORA=minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors H3_TURBO_STEPS=4 \
      bash /root/deploy/service_start.sh "${DEPLOY_TIER:-auto}" >>/root/deploy/logs/service_all48.log 2>&1
      log "services autostart dispatched (tier=${DEPLOY_TIER:-auto})"
    fi
  else
    log "gateway already up"
  fi
fi
log "end"
