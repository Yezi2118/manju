# -*- coding: utf-8 -*-
import json, urllib.request, urllib.error, re
from pathlib import Path

def mask(k):
    k=str(k or "")
    return (k[:4]+"…"+k[-4:]) if len(k)>8 else ("***" if k else "")

def scrub(s):
    return re.sub(r"ark-[A-Za-z0-9_\-]{8,}", "ark-***", str(s or ""))

s = json.loads(Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\data\settings.json").read_text(encoding="utf-8"))
key = s["doubao_api_key"]
base = s.get("doubao_base_url") or "https://ark.cn-beijing.volces.com/api/v3"
print("key", mask(key), "base", base)

# raw 404 body for chat
payload = {
  "model": s.get("doubao_llm_model") or "doubao-seed-evolving",
  "messages": [{"role":"user","content":"只回复一个字：通"}],
  "temperature": 0,
}
url = base.rstrip("/") + "/chat/completions"
data = json.dumps(payload).encode("utf-8")
req = urllib.request.Request(url, data=data, headers={
  "Authorization": "Bearer " + key,
  "Content-Type": "application/json",
  "Accept": "application/json",
}, method="POST")
try:
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read().decode("utf-8","replace")
        print("CHAT_HTTP", r.status, scrub(body)[:500])
except urllib.error.HTTPError as e:
    body = e.read().decode("utf-8","replace")
    print("CHAT_HTTP", e.code, scrub(body)[:800])

# search models for seed / evolving / seedream
req2 = urllib.request.Request(base.rstrip("/")+"/models", headers={"Authorization":"Bearer "+key,"Accept":"application/json"})
with urllib.request.urlopen(req2, timeout=30) as r:
    models = json.loads(r.read().decode())
ids = []
for item in (models.get("data") or []):
    if isinstance(item, dict):
        ids.append(str(item.get("id") or ""))
print("total models", len(ids))
for needle in ("seed", "evolv", "seedream", "seedance", "1-6", "1.6", "pro-32k", "lite"):
    hits = [i for i in ids if needle.lower() in i.lower()]
    print("needle", needle, "hits", len(hits), "sample", hits[:12])

# try a known cheap model from list
cheap = None
for cand in ("doubao-lite-4k-240328", "doubao-lite-32k-240828", "doubao-lite-32k-240428", "doubao-pro-32k-241215"):
    if cand in ids:
        cheap = cand
        break
if not cheap:
    # pick any lite
    for i in ids:
        if "lite" in i.lower():
            cheap = i
            break
print("trying cheap model", cheap)
if cheap:
    payload2 = dict(payload)
    payload2["model"] = cheap
    req3 = urllib.request.Request(url, data=json.dumps(payload2).encode("utf-8"), headers={
      "Authorization": "Bearer " + key,
      "Content-Type": "application/json",
      "Accept": "application/json",
    }, method="POST")
    try:
        with urllib.request.urlopen(req3, timeout=60) as r:
            body = r.read().decode("utf-8","replace")
            print("CHEAP_CHAT_HTTP", r.status, scrub(body)[:400])
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8","replace")
        print("CHEAP_CHAT_HTTP", e.code, scrub(body)[:800])
