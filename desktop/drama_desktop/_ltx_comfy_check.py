# -*- coding: utf-8 -*-
from remote_exec import run_commands
base = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
tok = "fzis25xbnet1388rmkg4d1fax8e31kwx"
cmds = [
    "echo ===SCREEN===; screen -ls; echo ===PING===; curl -s -m 8 http://127.0.0.1:8188/system_stats | head -c 300; echo; echo ===CKPT===; curl -s -m 8 http://127.0.0.1:8188/models/checkpoints; echo; echo ===TE===; curl -s -m 8 http://127.0.0.1:8188/models/text_encoders; echo; echo ===LOG===; grep -iE 'Starting server|Error|IMPORT FAILED|drama' /tmp/sd.log | tail -20; echo MARKER",
]
print(run_commands(base, tok, cmds, wait=2.5, quiet_seconds=25.0))
