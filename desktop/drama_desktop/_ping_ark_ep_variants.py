# -*- coding: utf-8 -*-
import json, urllib.request, urllib.error, re
from pathlib import Path

def scrub(s):
    return re.sub(r"ark-[A-Za-z0-9_\-]{8,}", "ark-***", str(s or ""))

s = json.loads(Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\data\settings.json").read_text(encoding="utf-8"))
key = str(s["doubao_api_key"]).strip()
base = "https://ark.cn-beijing.volces.com/api/v3"
model = "ep-20261101120953-2l55z"

# try a few variants
variants = [
    ("chat_max8", "/chat/completions", {"model": model, "messages":[{"role":"user","content":"hi"}], "max_tokens": 8}),
    ("chat_no_temp", "/chat/completions", {"model": model, "messages":[{"role":"user","content":"hi"}]}),
    ("responses", "/responses", {"model": model, "input": "hi"}),
]

for name, path, payload in variants:
    url = base + path
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={
        "Authorization": "Bearer " + key,
        "Content-Type": "application/json",
    }, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            print(name, "HTTP", r.status, scrub(r.read().decode())[:300])
    except urllib.error.HTTPError as e:
        print(name, "HTTP", e.code, scrub(e.read().decode())[:400])
    except Exception as e:
        print(name, "ERR", type(e).__name__, e)

# also confirm foundation model still ModelNotOpen
for m in ("doubao-seed-evolving", "doubao-seed-evolving-latest-version"):
    payload = {"model": m, "messages":[{"role":"user","content":"hi"}], "max_tokens": 8}
    req = urllib.request.Request(base+"/chat/completions", data=json.dumps(payload).encode(), headers={
        "Authorization":"Bearer "+key, "Content-Type":"application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print("found", m, r.status)
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        code = ""
        try: code = json.loads(body).get("error",{}).get("code")
        except: pass
        print("found", m, e.code, code, scrub(body)[:180])
