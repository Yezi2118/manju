# -*- coding: utf-8 -*-
"""场景图 API 冒烟：旧花轿至少 1 张 → refs/scene/。不打印密钥。"""
from __future__ import annotations
import json, os, sys, time, urllib.request
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
BASE = os.environ.get("DRAMA_API", "http://127.0.0.1:8760")
SCENE_TEXT = (
    "沈府后巷小门：雨夜青石巷，一顶旧花轿停在掉了半扇漆的小门前，"
    "轿顶漏水，红灯笼昏黄，门缝透出暖光，空镜无人近景脸"
)

def post(path, body, timeout=900):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        BASE + path, data=data, method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

def get(path, timeout=30):
    with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

def main():
    print("BOOT", BASE)
    boot = get("/api/bootstrap")
    st = (boot.get("settings") or {})
    safe = {
        "drama_name": st.get("drama_name"),
        "img_channel": st.get("img_channel"),
        "custom_genre": st.get("custom_genre"),
        "ckpt": st.get("ckpt"),
        "comfy_url_host": (st.get("comfy_url") or "").split("//")[-1][:40],
    }
    print("SETTINGS", json.dumps(safe, ensure_ascii=True))
    try:
        post("/api/settings", {"scenes": SCENE_TEXT})
        print("SETTINGS_SAVED scenes")
    except Exception as e:
        print("SETTINGS_SAVE_WARN", repr(e)[:120])

    t0 = time.time()
    print("CALL /api/scenes/sheets ...")
    r = post("/api/scenes/sheets", {
        "scenes": SCENE_TEXT,
        "names": ["沈府后巷小门"],
        "overwrite": True,
    }, timeout=900)
    dt = time.time() - t0
    out = {
        "ok": r.get("ok"),
        "dir": r.get("dir"),
        "error": r.get("error"),
        "items": [
            {"name": it.get("name"), "path": it.get("path"),
             "skipped": it.get("skipped"),
             "exists": bool(it.get("path") and os.path.isfile(it["path"])),
             "size": (os.path.getsize(it["path"]) if it.get("path") and os.path.isfile(it["path"]) else 0),
             }
            for it in (r.get("items") or [])
        ],
        "errors": r.get("errors"),
        "seconds": round(dt, 1),
    }
    print("RESULT", json.dumps(out, ensure_ascii=True, indent=2))
    ok_files = [it for it in out["items"] if it.get("exists") and it.get("size", 0) > 1000]
    if not ok_files:
        sys.exit(2)
    print("SMOKE_OK", ok_files[0]["path"])

if __name__ == "__main__":
    main()