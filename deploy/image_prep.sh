#!/bin/bash
# 出图阶段前：先 TTS（占位）后 images（auto-tune 看真实空闲）
cd /root/deploy
bash service_start.sh tts-custom
sleep 95
ss -ltn | grep -oE ":9103" | head -1
bash service_start.sh images
sleep 2
nvidia-smi --query-gpu=memory.used --format=csv,noheader
