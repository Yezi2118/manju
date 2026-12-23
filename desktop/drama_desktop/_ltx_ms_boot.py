# -*- coding: utf-8 -*-
import json, ssl, urllib.request
from remote_exec import run_commands

base = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
tok = "fzis25xbnet1388rmkg4d1fax8e31kwx"
ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

u = base + "/api/contents?token=" + tok
req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
    d = json.loads(r.read().decode())
print("JUPYTER_PATH", d.get("path"), "name", d.get("name"))
for it in (d.get("content") or [])[:30]:
    print(" ", it.get("type"), it.get("name"))

b64 = open("_install_ltx_ms.b64", encoding="ascii").read().strip()
body = json.dumps({"type": "file", "format": "text", "content": b64}).encode()
req = urllib.request.Request(
    base + "/api/contents/install_ltx_ms.b64?token=" + tok,
    data=body, method="PUT",
    headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
)
with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
    print("PUT", r.status)

cmds = [
    "pwd; ls -la install_ltx_ms.b64 /root/install_ltx_ms.b64 2>/dev/null; find /root -maxdepth 3 -name 'install_ltx_ms.b64' 2>/dev/null",
    "B64F=$(find /root -maxdepth 3 -name install_ltx_ms.b64 2>/dev/null | head -1); echo FOUND=$B64F; base64 -d \"$B64F\" > /tmp/install_ltx_ms.sh; chmod +x /tmp/install_ltx_ms.sh; wc -c /tmp/install_ltx_ms.sh; head -3 /tmp/install_ltx_ms.sh",
    "pkill -f install_ltx_ms 2>/dev/null; true",
    "setsid nohup bash /tmp/install_ltx_ms.sh </dev/null >/dev/null 2>&1 & echo STARTED; sleep 12; tail -25 /tmp/install_ltx_ms.log; ls -la /root/ComfyUI/models/checkpoints/ltxv* 2>/dev/null; ps aux | grep -E 'curl|install_ltx' | grep -v grep; echo MARKER",
]
print(run_commands(base, tok, cmds, wait=3.0, quiet_seconds=40.0))
