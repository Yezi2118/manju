# -*- coding: utf-8 -*-
from remote_exec import run_commands
base = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
tok = "fzis25xbnet1388rmkg4d1fax8e31kwx"
cmds = [
    "base64 -d /install_ltx_ms.b64 > /tmp/install_ltx_ms.sh && chmod +x /tmp/install_ltx_ms.sh && wc -c /tmp/install_ltx_ms.sh && head -5 /tmp/install_ltx_ms.sh",
    "pkill -f 'curl.*modelscope' 2>/dev/null; pkill -f install_ltx_ms 2>/dev/null; true",
    "setsid nohup bash /tmp/install_ltx_ms.sh </dev/null >/dev/null 2>&1 & sleep 15; echo ===LOG===; cat /tmp/install_ltx_ms.log; echo ===SIZE===; ls -la /root/ComfyUI/models/checkpoints/ltxv* 2>/dev/null; ps -ef | grep -E 'curl|install_ltx' | grep -v grep; echo MARKER",
]
print(run_commands(base, tok, cmds, wait=3.0, quiet_seconds=45.0))
