# -*- coding: utf-8 -*-
import json, time, urllib.request, ssl, re, sys
sys.path.insert(0, r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
import xgc, remote_exec

settings = json.load(open(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\data\settings.json", encoding="utf-8"))
token = (settings.get("xgc_token") or "").strip()
inst = (settings.get("xgc_instance_id") or "1o28zwtvwg1i88ct").strip()
print("token_present", bool(token), "inst", inst)

info = xgc.instance(token, inst)
data = info.get("data") if isinstance(info, dict) and isinstance(info.get("data"), dict) else info
st = str((data or {}).get("status") or "")
web = str((data or {}).get("web_url") or "")
jurl = str((data or {}).get("jupyter_url") or "")
jtok = str((data or {}).get("jupyter_token") or "").strip()
# parse jupyter base + token from url if needed
base = ""
m = re.match(r"(https?://[^/?#]+)", jurl)
if m:
    base = m.group(1)
if not jtok and "token=" in jurl:
    jtok = jurl.split("token=",1)[1].split("&",1)[0]
print("status", st, "web", web, "jupyter_base", base, "jtok_len", len(jtok))

comfy8188 = "https://%s-8188.container.x-gpu.com" % inst
comfy80 = web.rstrip("/") if web else ("https://%s-80.container.x-gpu.com" % inst)

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

def ping(url):
    try:
        req = urllib.request.Request(url.rstrip("/") + "/system_stats", headers={"User-Agent":"drama-desktop/1.0"})
        with urllib.request.urlopen(req, timeout=12, context=ctx) as r:
            body = r.read()[:120]
            return r.status, body
    except Exception as e:
        code = getattr(e, "code", None)
        return code or type(e).__name__, str(e)[:120]

print("pre_ping_8188", ping(comfy8188))
print("pre_ping_80", ping(comfy80))

# diagnose + restart via jupyter terminal
cmds = [
    "echo ===DIAG===",
    "hostname; date",
    "ss -lntp 2>/dev/null | head -40 || netstat -lntp 2>/dev/null | head -40",
    "ps aux | grep -E '[Mm]ain.py|[Cc]omfy' | grep -v grep | head -20",
    "screen -ls || true",
    "echo ===RESTART===",
    "screen -S sd -X quit 2>/dev/null || true",
    "pkill -f 'python main.py' 2>/dev/null || true",
    "sleep 2",
    "screen -d -m -L -Logfile /tmp/sd.log -S sd bash -lc 'source /root/miniconda3/etc/profile.d/conda.sh && cd /root/ComfyUI && conda activate comfyui && python main.py --enable-cors-header --listen 0.0.0.0 --port 8188'",
    "sleep 8",
    "screen -ls || true",
    "tail -n 40 /tmp/sd.log 2>/dev/null || true",
    "ss -lntp 2>/dev/null | grep 8188 || true",
]
out = remote_exec.run_commands(base, jtok, cmds, wait=2.0, quiet_seconds=35.0)
# redact possible tokens in output
out_safe = re.sub(r"token=[A-Za-z0-9_-]+", "token=<redacted>", out)
out_safe = re.sub(r"(?i)(password|passwd|secret|api[_-]?key)\s*[:=]\s*\S+", r"\1=<redacted>", out_safe)
print("REMOTE_OUT_BEGIN")
print(out_safe[-4000:])
print("REMOTE_OUT_END")

ready = False
ready_url = ""
deadline = time.time() + 180
while time.time() < deadline:
    for u in (comfy8188, comfy80):
        code, body = ping(u)
        print("poll", u, code)
        if code == 200:
            ready = True
            ready_url = u
            break
    if ready:
        break
    time.sleep(8)

print("READY" if ready else "NOT_READY", ready_url)

# update settings without printing secrets
settings["img_channel"] = "remote"
settings["image_local"] = True
settings["comfy_url"] = ready_url or comfy8188
settings["comfy_url_local"] = "http://127.0.0.1:8188"
settings["xgc_instance_id"] = inst
path = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\data\settings.json"
tmp = path + ".tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(settings, f, ensure_ascii=False, indent=2)
import os
os.replace(tmp, path)
print("settings_comfy_url", settings["comfy_url"])
print("settings_img_channel", settings["img_channel"])
