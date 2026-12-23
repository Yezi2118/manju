# -*- coding: utf-8 -*-
"""复现区一：用真实剧本调模型，看它到底收到什么、输出什么。"""
import sys, json, urllib.request, re
sys.path.insert(0, r'E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\custom_nodes\comfyui_drama_pipeline')
import nodes

s = json.load(open(r'E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\data\settings.json', encoding='utf-8'))
script = s.get('script') or ''
print('=== 传入的剧本（%d 字）===' % len(script))
print(script[:300])
print('...')
print()

if not script.strip():
    print('❌ 剧本为空！')
    sys.exit(0)

# 复现节点里的 prompt 构造
platform = s.get('platform') or '红果短剧'
genre = s.get('genre') or ''
style = s.get('style_preset') or ''
characters = s.get('characters') or ''
shots = int(s.get('shots') or 12)

system = (
    f"你是短剧分镜师，为「{platform}」竖屏漫剧画分镜。\n"
    f"【题材】{genre}\n"
    f"【画风】{style}\n"
    + (f"【角色设定】{characters}\n" if characters.strip() else '')
    + f"1. 把剧本切成一集约 {shots} 个镜头，按剧情顺序，不增删剧情。\n"
    f"2. 每镜输出一行，七列，用竖线分隔："
    f"镜号|画面提示词|台词|时长(秒)|运镜|情绪|关键人物\n"
)
user = "【剧本】\n" + script

print('=== 发给模型的 user 消息前 400 字 ===')
print(user[:400])
print()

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
print('=== 模型返回 ===')
with urllib.request.urlopen(req, timeout=300) as r:
    raw = r.read()
    ct = r.headers.get('Content-Type')
content, err = nodes.chat_content(raw, ct)
print('err:', repr(err))
print(content[:1500])
print()
rows = nodes.DramaScriptToStoryboard()._parse(content) if content else []
print('解析出 %d 行' % len(rows))
for r_ in rows[:5]:
    print('  ', ' | '.join(str(x)[:60] for x in r_))
