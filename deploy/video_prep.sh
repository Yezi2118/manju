#!/bin/bash
# 视频阶段开始前：停 TTS + 出图，给 H3 让出 45G
cd /root/deploy
bash service_stop.sh tts-custom
bash service_stop.sh images
bash service_stop.sh llm
sleep 3
nvidia-smi --query-gpu=memory.used --format=csv,noheader
