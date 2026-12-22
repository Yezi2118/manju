#!/bin/bash
# 视频阶段结束→配音阶段前的显存交接：释放 ComfyUI 缓存的 H3 模型，再拉起配音
curl -s -m 30 -X POST http://127.0.0.1:9106/free -H "Content-Type: application/json" -d '{"unload_models":true,"free_memory":true}' -o /dev/null -w "free:%{http_code}\n"
sleep 5
nvidia-smi --query-gpu=memory.used --format=csv,noheader
cd /root/deploy && bash service_start.sh tts-custom
sleep 3
ss -ltn | grep -oE ":9103" | head -1
