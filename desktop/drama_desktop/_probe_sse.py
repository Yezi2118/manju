# -*- coding: utf-8 -*-
"""诊断：638KB SSE 里到底有什么。"""
import sys, json, urllib.request
sys.path.insert(0, r'E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\custom_nodes\comfyui_drama_pipeline')
import nodes

s = json.load(open(r'E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\data\settings.json', encoding='utf-8'))
script = s.get('script') or ''
shots = int(s.get('shots') or 12)

system = (
    f"你是短剧分镜师。\n"
    f"1. 把剧本切成一集约 {shots} 个镜头。\n"
    f"2. 每镜输出一行，七列，用竖线分隔："
    f"镜号|画面提示词|台词|时长(秒)|运镜|情绪|关键人物\n"
)
user = "【剧本】\n" + script

body = json.dumps({
    'model': s['llm_model'],
    'messages': [
        {'role': 'system', 'content': system},
        {'role': 'user', 'content': user},
    ],
    'max_tokens': 2000,
}).encode()
url = s['llm_base_url'].rstrip('/') + '/chat/completions'
req = urllib.request.Request(url, data=body, headers={
    'Content-Type': 'application/json',
    'Authorization': 'Bearer ' + s['llm_api_key'],
    'User-Agent': 'drama-desktop/1.0',
})
with urllib.request.urlopen(req, timeout=300) as r:
    raw = r.read()
    ct = r.headers.get('Content-Type')

text = raw.decode('utf-8', 'replace')
lines = text.splitlines()
print('总字节:', len(raw))
print('总行数:', len(lines))
print()

n_data = 0
n_content = 0
n_reason = 0
content_buf = []
reason_buf = []
bad_json = 0
for line in lines:
    line = line.strip()
    if not line.startswith('data:'):
        continue
    n_data += 1
    p = line[5:].strip()
    if not p or p == '[DONE]':
        continue
    try:
        o = json.loads(p)
    except Exception:
        bad_json += 1
        continue
    for ch in (o.get('choices') or []):
        d = ch.get('delta') or {}
        if d.get('content'):
            n_content += 1
            content_buf.append(d['content'])
        if d.get('reasoning_content'):
            n_reason += 1
            reason_buf.append(d['reasoning_content'])

print('data: 行数      :', n_data)
print('JSON 解析失败    :', bad_json)
print('content chunk    :', n_content)
print('reasoning chunk  :', n_reason)
print()
print('content 总长     :', len(''.join(content_buf)))
print('reasoning 总长   :', len(''.join(reason_buf)))
print()
print('=== content 前 800 字 ===')
print(''.join(content_buf)[:800])
print()
print('=== reasoning 前 500 字 ===')
print(''.join(reason_buf)[:500])
print()
print('=== 最后 3 行原始数据 ===')
for l in lines[-3:]:
    print(' ', l[:200])
