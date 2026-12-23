# -*- coding: utf-8 -*-
from remote_exec import run_commands
base = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
tok = "fzis25xbnet1388rmkg4d1fax8e31kwx"
# upload restart helper if needed; run restart inline
cmds = [
    "screen -S sd -X quit 2>&1 || true; sleep 2; screen -ls || true",
    "screen -d -m -L -Logfile /tmp/sd.log -S sd bash -l -c 'source /root/miniconda3/etc/profile.d/conda.sh && cd /root/ComfyUI/ && conda activate comfyui; python main.py --enable-cors-header --enable-manager --listen 0.0.0.0 --mmap-torch-files --disable-pinned-memory'",
    "sleep 25; echo ===PING===; curl -s -m 8 http://127.0.0.1:8188/system_stats | head -c 250; echo; echo ===CKPT===; curl -s -m 8 http://127.0.0.1:8188/models/checkpoints | tr ',' '\\n' | grep -i ltx; echo ===TE===; curl -s -m 8 http://127.0.0.1:8188/models/text_encoders | tr ',' '\\n' | grep -i t5; echo MARKER",
]
print(run_commands(base, tok, cmds, wait=3.0, quiet_seconds=50.0))
