#!/bin/bash
# LLM 错峰拉起：停出图/配音让显存 → 起 vllm 9107 → 等健康（最长 ~5 分钟）
cd /root/deploy || exit 1
bash service_stop.sh images >/dev/null 2>&1
bash service_stop.sh tts-custom >/dev/null 2>&1
sleep 5
bash service_start.sh llm >/dev/null 2>&1 || exit 1
for i in $(seq 1 55); do
  sleep 5
  code=$(curl -s -m 3 -o /dev/null -w '%{http_code}' http://127.0.0.1:9107/health 2>/dev/null || true)
  [ "$code" = "200" ] && exit 0
done
echo "llm 健康等待超时" >&2
exit 1
