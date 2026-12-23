# -*- coding: utf-8 -*-
import json, urllib.request, urllib.error, re
from pathlib import Path

def mask(k):
    k=str(k or "")
    return (k[:4]+"…"+k[-4:]) if len(k)>8 else ("***" if k else "")
def scrub(s):
    return re.sub(r"ark-[A-Za-z0-9_\-]{8,}", "ark-***", str(s or ""))

root = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
s = json.loads((root/"data"/"settings.json").read_text(encoding="utf-8"))
key = s["doubao_api_key"]
base = (s.get("doubao_base_url") or "https://ark.cn-beijing.volces.com/api/v3").rstrip("/")
print("key", mask(key), "len", len(key))

# models list
req = urllib.request.Request(base+"/models", headers={"Authorization":"Bearer "+key,"Accept":"application/json"})
with urllib.request.urlopen(req, timeout=30) as r:
    models = json.loads(r.read().decode())
ids = [str(i.get("id") or "") for i in (models.get("data") or []) if isinstance(i, dict)]
print("models_count", len(ids))
for needle in ("ep-20261101120953-2l55z", "ep-20261101121113-244n7", "seed-evolving", "seedream", "2l55z", "244n7"):
    hits = [i for i in ids if needle.lower() in i.lower()]
    print("needle", needle, "hits", len(hits), hits[:8])

# try endpoints API if any
for path in ("/endpoints", "/inference_endpoints", "/bots"):
    try:
        req2 = urllib.request.Request(base+path, headers={"Authorization":"Bearer "+key,"Accept":"application/json"})
        with urllib.request.urlopen(req2, timeout=20) as r:
            print("PATH", path, r.status, scrub(r.read().decode())[:300])
    except urllib.error.HTTPError as e:
        print("PATH", path, e.code, scrub(e.read().decode())[:200])
    except Exception as e:
        print("PATH", path, type(e).__name__, e)

# bootstrap from local app
try:
    req3 = urllib.request.Request("http://127.0.0.1:8760/api/bootstrap", headers={"Accept":"application/json"})
    with urllib.request.urlopen(req3, timeout=10) as r:
        b = json.loads(r.read().decode())
    # print relevant bits
    cloud = b.get("cloud") or b.get("doubao") or {}
    print("bootstrap_keys", list(b.keys())[:30])
    for k in ("cloud", "doubao", "settings", "app"):
        if k in b:
            v = b[k]
            if isinstance(v, dict):
                slim = {kk: vv for kk, vv in v.items() if "doubao" in kk.lower() or "llm" in kk.lower() or "img_channel" in kk or "video_channel" in kk or "ready" in kk.lower() or "key" in kk.lower()}
                print(k, json.dumps(slim, ensure_ascii=False)[:800])
except Exception as e:
    print("bootstrap_err", e)
