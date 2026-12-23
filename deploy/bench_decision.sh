#!/bin/bash
# 决策测试：t2i 大画布 / i2i 768x1344 多参考
cd /root/deploy || exit 1
R=/tmp/ref1.png
t() { echo "--- $1 ---"; }
t "t2i 1024x1792"
curl -s -m 300 -X POST http://127.0.0.1:9101/v1/images/generations \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen-image-2.1-turbo","prompt":"雨夜沈府后院，三间土坯瓦房，油灯暖光，动漫风格","size":"1024x1792","n":1,"num_inference_steps":12,"response_format":"b64_json"}' \
  -o /tmp/m1.json -w 'M1_%{http_code}_t%{time_total}s\n'
t "i2i 768x1344 x2ref"
curl -s -m 300 -X POST http://127.0.0.1:9101/v1/images/edits \
  -F "image=@$R" -F "image=@$R" -F 'prompt=中景，苏小满站在旧木桌旁，油灯暖光' \
  -F 'size=768x1344' -F 'response_format=b64_json' \
  -o /tmp/m2.json -w 'M2_%{http_code}_t%{time_total}s\n'
t "i2i 768x1344 x3ref"
curl -s -m 300 -X POST http://127.0.0.1:9101/v1/images/edits \
  -F "image=@$R" -F "image=@$R" -F "image=@$R" -F 'prompt=中景，苏小满站在旧木桌旁，油灯暖光' \
  -F 'size=768x1344' -F 'response_format=b64_json' \
  -o /tmp/m3.json -w 'M3_%{http_code}_t%{time_total}s\n'
