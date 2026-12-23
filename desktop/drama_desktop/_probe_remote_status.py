# -*- coding: utf-8 -*-
import json, urllib.request, ssl, time
from pathlib import Path

base = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
settings = json.loads((base/"data"/"settings.json").read_text(encoding="utf-8"))
comfy = settings.get("comfy_url","").rstrip("/")
inst = settings.get("xgc_instance_id","")
xgc_base = (settings.get("xgc_base") or "https://api.xiangongyun.com").rstrip("/")
token = settings.get("xgc_token") or ""
print("comfy_url", comfy)
print("img_channel", settings.get("img_channel"))
print("image_local", settings.get("image_local"))
print("xgc_instance_id", inst)
print("xgc_base", xgc_base)
print("xgc_token_len", len(token))

ctx = ssl.create_default_context()

def http(url, headers=None, timeout=20, method="GET", data=None):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            body = r.read()[:2000]
            return r.status, dict(r.headers), body
    except Exception as e:
        code = getattr(getattr(e, "code", None), "__int__", lambda: None)()
        if hasattr(e, "code"):
            code = e.code
        body = b""
        if hasattr(e, "read"):
            try: body = e.read()[:500]
            except Exception: pass
        return code, {}, body or str(e).encode("utf-8","replace")

# 1) ping comfy
for path in ["/", "/system_stats", "/object_info", "/queue"]:
    st, hdr, body = http(comfy + path, timeout=15)
    print(f"COMFY {path} -> {st} body[:200]={body[:200]!r}")

# 2) xgc instance status (no token echo)
if token and inst:
    # try common endpoints
    endpoints = [
        f"/api/v1/instances/{inst}",
        f"/api/v1/instance/{inst}",
        f"/open/api/v1/instances/{inst}",
        f"/api/instance/detail?id={inst}",
    ]
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    # also Authorization without Bearer / Token header variants used by xgc
    for ep in endpoints:
        for hname, hval in [("Authorization", f"Bearer {token}"), ("Authorization", token), ("token", token)]:
            h = {"Accept":"application/json", hname: hval}
            st, hdr, body = http(xgc_base + ep, headers=h, timeout=20)
            print(f"XGC {ep} via {hname}={hval[:6]}... -> {st} body[:300]={body[:300]!r}")
            if st and int(st) < 400:
                break
        else:
            continue
        break

# 3) meta shot 2 refs
ep = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧\旧花轿")
m = json.loads((ep/"shots_meta.json").read_text(encoding="utf-8"))
for k in ("2","002","镜002"):
    if k in m:
        print("META", k, json.dumps(m[k], ensure_ascii=False)[:800])
print("META keys sample", list(m.keys())[:5])
s2 = m.get("2") or m.get(2)
if s2:
    print("shot2 refs", s2.get("ref_image"), s2.get("ref_scene"))
