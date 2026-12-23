#!/bin/bash
# 出图阶段前：先 TTS（占位）后 images（auto-tune 看真实空闲）
# 坏实例护栏：端口在监听但 /health 非 200（sglang broker 死、uvicorn 残留）→ 强制重启
cd /root/deploy || exit 1
HI=$(curl -s -m 3 -o /dev/null -w '%{http_code}' http://127.0.0.1:9101/health 2>/dev/null || true)
if [ -n "$HI" ] && [ "$HI" != "000" ] && [ "$HI" != "200" ]; then
  echo "images 坏实例（health=$HI），强制重启"
  bash service_stop.sh images
fi
_TOT=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1)
if [ "${_TOT:-0}" -lt 40000 ]; then
  # 24G 卡时序（实测唯一稳定组合）：
  #  1) TTS 先占位加载 → 出图服务在显存紧张下 auto-tune 出 offload 档（全驻留档跑 i2i 必崩，sglang bug）
  #  2) 出图就绪后驱逐 TTS（生成期 15.2G 独占，大画布多参考 i2i 才放得下）
  #  3) 配音阶段 voice_prep 反向交接
  echo "24G 卡：TTS 占位引导出图 offload 档，就绪后驱逐 TTS"
  bash service_stop.sh images
  bash service_stop.sh tts-custom
  sleep 3
  bash service_start.sh tts-custom
  for i in $(seq 1 24); do
    sleep 5
    HT=$(curl -s -m 3 -o /dev/null -w '%{http_code}' http://127.0.0.1:9103/health 2>/dev/null || true)
    [ "$HT" = "200" ] && break
  done
  bash service_start.sh images
  for i in $(seq 1 40); do
    sleep 5
    HI=$(curl -s -m 3 -o /dev/null -w '%{http_code}' http://127.0.0.1:9101/health 2>/dev/null || true)
    [ "$HI" = "200" ] && break
  done
  bash service_stop.sh tts-custom
  sleep 3
  nvidia-smi --query-gpu=memory.used --format=csv,noheader
  exit 0
else
  HT=$(curl -s -m 3 -o /dev/null -w '%{http_code}' http://127.0.0.1:9103/health 2>/dev/null || true)
  if [ "$HT" = "200" ]; then
    echo "tts-custom 已健康，跳过占位等待"
  else
    bash service_start.sh tts-custom
    sleep 95
    ss -ltn | grep -oE ":9103" | head -1
  fi
fi
bash service_start.sh images
sleep 2
nvidia-smi --query-gpu=memory.used --format=csv,noheader
