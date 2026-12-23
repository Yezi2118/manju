# -*- coding: utf-8 -*-
import json, urllib.request, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

def req(method, path, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    r = urllib.request.Request(
        "http://127.0.0.1:8760" + path, data=data, method=method,
        headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            j = json.loads(raw)
        except Exception:
            j = {"raw": raw[:800]}
        return e.code, j

code, out = req("POST", "/api/run", {
    "mode": "stage",
    "stage": "i2v",
    "shots": [1],
    "params": {
        "drama_name": "旧花轿",
        "img_channel": "remote",
        "video_local": True,
    },
})
print("RUN", code, json.dumps(out, ensure_ascii=False)[:1000])
