#!/bin/bash
# narrowing：i2i 崩溃触发条件（参考数 × 画布）
cd /root/deploy || exit 1
R=/tmp/ref1.png
t() { echo "--- $1 ---"; }
t "i2i 768x1152 x1ref"
curl -s -m 300 -X POST http://127.0.0.1:9101/v1/images/edits \
  -F "image=@$R" -F 'prompt=中景，苏小满站在旧木桌旁，油灯暖光' \
  -F 'size=768x1152' -F 'response_format=b64_json' \
  -o /tmp/n1.json -w 'N1_%{http_code}_t%{time_total}s\n'
t "i2i 1024x1792 x1ref"
curl -s -m 300 -X POST http://127.0.0.1:9101/v1/images/edits \
  -F "image=@$R" -F 'prompt=中景，苏小满站在旧木桌旁，油灯暖光' \
  -F 'size=1024x1792' -F 'response_format=b64_json' \
  -o /tmp/n2.json -w 'N2_%{http_code}_t%{time_total}s\n'
t "i2i 1024x1792 x2ref"
curl -s -m 300 -X POST http://127.0.0.1:9101/v1/images/edits \
  -F "image=@$R" -F "image=@$R" -F 'prompt=中景，苏小满站在旧木桌旁，油灯暖光' \
  -F 'size=1024x1792' -F 'response_format=b64_json' \
  -o /tmp/n3.json -w 'N3_%{http_code}_t%{time_total}s\n'
