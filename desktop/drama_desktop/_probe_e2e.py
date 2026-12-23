# -*- coding: utf-8 -*-
import json, os, urllib.request
from pathlib import Path

base = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
ep = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧\旧花轿")

def redact(o):
    if isinstance(o, dict):
        out = {}
        for k, v in o.items():
            lk = str(k).lower()
            if any(x in lk for x in ("key", "token", "secret", "password", "passwd", "auth", "jwt", "cookie")):
                out[k] = "<redacted len=%d>" % (len(str(v)) if v is not None else 0)
            else:
                out[k] = redact(v)
        return out
    if isinstance(o, list):
        return [redact(x) for x in o[:40]] + (["...<%d>" % len(o)] if len(o) > 40 else [])
    return o

cands = [
    base / "data" / "settings.json",
    base / "settings.json",
    Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\user") / "default" / "comfy.settings.json",
]
# also search under data
if (base / "data").exists():
    for p in (base / "data").rglob("*.json"):
        cands.append(p)

seen = set()
for cand in cands:
    try:
        rp = str(cand.resolve())
    except Exception:
        rp = str(cand)
    if rp in seen or not cand.exists():
        continue
    seen.add(rp)
    try:
        d = json.loads(cand.read_text(encoding="utf-8"))
    except Exception as e:
        print("BAD_JSON", cand, e)
        continue
    # only print if looks like settings (has remote/comfy/xgc etc)
    keys = set(d.keys()) if isinstance(d, dict) else set()
    blob = json.dumps(d, ensure_ascii=False).lower()
    if any(k in blob for k in ("remote", "xgc", "仙宫", "comfy_url", "img_channel", "server")):
        print("=== SETTINGS", cand)
        print(json.dumps(redact(d), ensure_ascii=False, indent=2)[:5000])
        print("---")

meta_path = ep / "shots_meta.json"
print("=== META", meta_path, "exists", meta_path.exists(), "size", meta_path.stat().st_size if meta_path.exists() else 0)
if meta_path.exists():
    m = json.loads(meta_path.read_text(encoding="utf-8"))
    print("meta_type", type(m).__name__, "top_keys", list(m.keys())[:20] if isinstance(m, dict) else "list_len="+str(len(m)))
    shots = m.get("shots") if isinstance(m, dict) else m
    if isinstance(shots, dict):
        print("shots_dict_keys", list(shots.keys())[:20])
        items = list(shots.items())[:3]
        for k, s in items:
            if isinstance(s, dict):
                print("shot", k, {kk: s.get(kk) for kk in ("ref_image","ref_scene","who","_who_appearance","id","shot_id")})
    elif isinstance(shots, list):
        print("shots_list", len(shots))
        for s in shots[:3]:
            print({kk: s.get(kk) for kk in ("ref_image","ref_scene","who","_who_appearance","id","shot_id","index")})

print("=== clips")
clips = ep / "clips"
if clips.exists():
    for p in sorted(clips.glob("*")):
        print(p.name, p.stat().st_size)

print("=== refs")
refs = ep / "refs"
if refs.exists():
    for p in sorted(refs.rglob("*")):
        if p.is_file():
            print(p.relative_to(ep), p.stat().st_size)

# desk APIs
for url in [
    "http://127.0.0.1:8760/api/status",
    "http://127.0.0.1:8760/api/settings",
    "http://127.0.0.1:8760/api/config",
    "http://127.0.0.1:8760/api/refs/autobind",
]:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=8) as r:
            body = r.read()[:1500]
            print("GET", url, r.status, body[:800])
    except Exception as e:
        print("GET", url, "ERR", e)
