# -*- coding: utf-8 -*-
from remote_exec import run_commands
base = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
tok = "fzis25xbnet1388rmkg4d1fax8e31kwx"
cmds = [
    "echo ===PS===; ps -ef | grep -E 'curl|install_ltx' | grep -v grep",
    "echo ===SIZE===; ls -la /root/ComfyUI/models/checkpoints/ltxv-2b-0.9.8-distilled.safetensors /root/ComfyUI/models/text_encoders/t5xxl_fp8_e4m3fn.safetensors 2>/dev/null; stat -c LTX=%s /root/ComfyUI/models/checkpoints/ltxv-2b-0.9.8-distilled.safetensors 2>/dev/null; stat -c T5=%s /root/ComfyUI/models/text_encoders/t5xxl_fp8_e4m3fn.safetensors 2>/dev/null",
    "echo ===LOGTAIL===; tail -30 /tmp/install_ltx_ms.log; echo MARKER",
]
print(run_commands(base, tok, cmds, wait=2.0, quiet_seconds=20.0))
