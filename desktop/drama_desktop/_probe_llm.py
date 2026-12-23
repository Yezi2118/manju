# -*- coding: utf-8 -*-
import sys, json, urllib.request, time
sys.path.insert(0, r'E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\custom_nodes\comfyui_drama_pipeline')
import nodes

s = json.load(open(r'E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\data\settings.json', encoding='utf-8'))
url = s['llm_base_url'].rstrip('/') + '/chat/completions'

print('连续 8 次测试（看稳定性）:')
for i in range(8):
    body = json.dumps({
        'model': s['llm_model'],
        'messages': [{'role': 'user', 'content': '回复四个字：连接成功'}],
        'max_tokens': 50,
    }).encode()
    req = urllib.request.Request(url, data=body, headers={
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + s['llm_api_key'],
        'User-Agent': 'drama-desktop/1.0',
    })
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            raw = r.read()
            ct = r.headers.get('Content-Type')
        c, e = nodes.chat_content(raw, ct)
        # 统计有多少个 chunk 带 content
        n_content = 0
        n_reason = 0
        for line in raw.decode('utf-8', 'replace').splitlines():
            line = line.strip()
            if not line.startswith('data:'):
                continue
            p = line[5:].strip()
            if not p or p == '[DONE]':
                continue
            try:
                o = json.loads(p)
            except Exception:
                continue
            for ch in (o.get('choices') or []):
                d = ch.get('delta') or {}
                if d.get('content'):
                    n_content += 1
                if d.get('reasoning_content'):
                    n_reason += 1
        print('  #%d len=%-5d content_chunks=%-3d reasoning_chunks=%-3d result=%-14r err=%s'
              % (i + 1, len(raw), n_content, n_reason, c[:12], (e[:45] if e else 'ok')))
    except Exception as ex:
        print('  #%d EXC %s' % (i + 1, str(ex)[:70]))
    time.sleep(1)
