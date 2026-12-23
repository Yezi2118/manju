# -*- coding: utf-8 -*-
"""P0-E2E: upgrade stubs -> sync_refs -> verify remote /view -> zone2 shot2 -> compose."""
import json, os, sys, time, urllib.request, urllib.parse, ssl, shutil, traceback
from pathlib import Path
from io import BytesIO

DESK = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
EP = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧\旧花轿")
sys.path.insert(0, str(DESK))

OUT = DESK / "_e2e_p0_log.json"
log = {"steps": [], "ok": False}

def step(name, **kw):
    rec = {"name": name, **kw}
    log["steps"].append(rec)
    print("STEP", name, json.dumps({k:v for k,v in kw.items() if k!="detail"}, ensure_ascii=False)[:500])
    return rec

def save():
    OUT.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")

# --- 0) upgrade stub refs to valid PNG via PIL ---
try:
    from PIL import Image
except Exception:
    Image = None

def write_valid_png(path: Path, color, size=(512,768), label=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    if Image is None:
        # minimal 1x1 PNG
        import struct, zlib
        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag+data) & 0xffffffff)
        raw = b"\x00" + b"\xff\x00\x00"  # filter+RGB
        data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1,1,8,2,0,0,0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
        path.write_bytes(data)
        return path.stat().st_size
    img = Image.new("RGB", size, color)
    # draw label if possible
    try:
        from PIL import ImageDraw
        d = ImageDraw.Draw(img)
        d.text((20,20), label or path.stem, fill=(255,255,255))
    except Exception:
        pass
    img.save(path, "PNG")
    return path.stat().st_size

refs = {
    EP/"refs"/"character"/"苏小满.png": ((200,80,100), "苏小满"),
    EP/"refs"/"character"/"媒婆.png": ((80,100,160), "媒婆"),
    EP/"refs"/"character"/"沈砚白.png": ((90,90,110), "沈砚白"),
    EP/"refs"/"scene"/"沈府后巷小门.png": ((40,40,60), "沈府后巷小门"),
}
# Prefer cropping from existing shots if available for more realistic refs
shot2 = EP/"shots"/"镜002.png"
for p,(color,label) in refs.items():
    old = p.stat().st_size if p.exists() else 0
    if shot2.exists() and Image is not None and "苏小满" in p.name:
        im = Image.open(shot2).convert("RGB")
        im = im.resize((512,768))
        im.save(p, "PNG")
        sz = p.stat().st_size
    else:
        sz = write_valid_png(p, color, label=label)
    step("upgrade_ref", path=str(p.relative_to(EP)), old=old, new=sz)

# --- 1) load App and sync ---
os.chdir(DESK)
# Import app carefully - it starts server? Check
# Better: call sync logic by constructing minimal or import App class without serving
import importlib.util
# Read settings
settings = json.loads((DESK/"data"/"settings.json").read_text(encoding="utf-8"))
comfy = settings["comfy_url"].rstrip("/")
step("settings", comfy_host=comfy.split("//")[-1].split("/")[0], img_channel=settings.get("img_channel"))

# Ping comfy
ctx = ssl.create_default_context()
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
try:
    with opener.open(comfy + "/system_stats", timeout=20) as r:
        step("comfy_ping", status=r.status, body=r.read()[:80].decode("utf-8","replace"))
except Exception as e:
    step("comfy_ping", status="ERR", err=str(e)[:200])
    save(); raise SystemExit(1)

# Import App
import app as desk_app
App = desk_app.App
# Create app instance without binding port if possible
A = App.__new__(App)
# manually init minimal fields used by sync
A.settings = settings
A.job_params = dict(settings)
# find how App.__init__ works - use existing running server via HTTP instead for zone2,
# but sync via direct call needs methods. Let's init properly...

# Check if we can use urllib to hit a sync-only path - none exists.
# Instantiate App with a flag? Read __init__
