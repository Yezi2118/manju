# -*- coding: utf-8 -*-
import json, time, urllib.request, ssl
from pathlib import Path
import sys
sys.path.insert(0, r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
import xgc

base = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
settings = json.loads((base/"data"/"settings.json").read_text(encoding="utf-8"))
token = settings.get("xgc_token") or ""
inst = settings.get("xgc_instance_id") or ""
comfy = (settings.get("comfy_url") or "").rstrip("/")
print("token_len", len(token), "inst", inst)

info = xgc.instance(token, inst)
# redact any sensitive
def scrub(o):
    if isinstance(o, dict):
        out = {}
        for k,v in o.items():
            lk = str(k).lower()
            if any(x in lk for x in ("key","token","secret","password","ssh","passwd")):
                out[k] = "<redacted>"
            else:
                out[k] = scrub(v)
        return out
    if isinstance(o, list):
        return [scrub(x) for x in o[:50]]
    return o
print("INSTANCE", json.dumps(scrub(info), ensure_ascii=False, indent=2)[:2500])

# normalize status
st = ""
data = info
if isinstance(info, dict):
    data = info.get("data") if isinstance(info.get("data"), dict) else info
    st = str(data.get("status") or "").strip().lower()
print("STATUS", st, "CN", xgc.STATUS_CN.get(st, st))

# if shutdown/stopped, try boot (self-heal for E2E)
booted = False
if st in ("shutdown", "stopped", "offline", "shutting_down", "released", ""):
    print("TRY_BOOT")
    try:
        br = xgc.boot(token, inst)
        print("BOOT_RESP", json.dumps(scrub(br), ensure_ascii=False)[:800])
        booted = True
    except Exception as e:
        print("BOOT_ERR", type(e).__name__, e)

# poll until running or timeout
ctx = ssl.create_default_context()
deadline = time.time() + 180
last = None
while time.time() < deadline:
    try:
        info2 = xgc.instance(token, inst)
        d2 = info2.get("data") if isinstance(info2, dict) and isinstance(info2.get("data"), dict) else info2
        st2 = str((d2 or {}).get("status") or "").strip().lower()
        last = st2
        print("POLL_STATUS", st2, xgc.STATUS_CN.get(st2, st2))
        # also ping comfy
        try:
            req = urllib.request.Request(comfy + "/system_stats")
            with urllib.request.urlopen(req, timeout=10, context=ctx) as r:
                print("COMFY_OK", r.status, r.read()[:120])
                print("READY")
                break
        except Exception as e:
            code = getattr(e, "code", None)
            print("COMFY_PING", code or type(e).__name__, str(e)[:120])
        if st2 in ("running", "idle"):
            # give comfy a bit more
            time.sleep(5)
            continue
        if st2 in ("error", "failed", "destroyed"):
            print("FATAL_STATUS", st2)
            break
    except Exception as e:
        print("POLL_ERR", e)
    time.sleep(8)
else:
    print("TIMEOUT last=", last)
