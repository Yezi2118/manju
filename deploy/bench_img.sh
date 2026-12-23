#!/bin/bash
# 出图耗时实测：t2i 小画布基线 vs i2i 大画布三参考（桌面真实形状）
cd /root/deploy || exit 1
# 准备参考图：从上次冒烟结果里取 b64 存成 PNG
python3 - <<'PYEOF'
import json, base64
try:
    d = json.load(open('/tmp/img_out24.json'))
    b64 = d['data'][0].get('b64_json') or ''
    if b64:
        open('/tmp/ref1.png','wb').write(base64.b64decode(b64))
        print('ref1 ok', len(b64))
    else:
        print('no b64 in img_out24')
except Exception as e:
    print('ref fail', e)
PYEOF
ls -la /tmp/ref1.png 2>/dev/null || { echo NO-REF; exit 0; }
echo '--- T2I 768x1152 12步 ---'
curl -s -m 300 -X POST http://127.0.0.1:9101/v1/images/generations \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen-image-2.1-turbo","prompt":"雨夜沈府后巷，青砖高墙，旧木轿，动漫风格","size":"768x1152","n":1,"num_inference_steps":12,"response_format":"b64_json"}' \
  -o /tmp/t2i_out.json -w 'T2I_%{http_code}_t%{time_total}s\n'
echo '--- I2I 1024x1792 三参考 ---'
curl -s -m 300 -X POST http://127.0.0.1:9101/v1/images/edits \
  -F 'image=@/tmp/ref1.png' -F 'image=@/tmp/ref1.png' -F 'image=@/tmp/ref1.png' \
  -F 'prompt=中景，侧拍，苏小满站在旧木桌旁，油灯暖光，动漫风格' \
  -F 'size=1024x1792' -F 'response_format=b64_json' \
  -o /tmp/i2i_out.json -w 'I2I_%{http_code}_t%{time_total}s\n'
head -c 80 /tmp/i2i_out.json; echo
