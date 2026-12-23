# -*- coding: utf-8 -*-
from remote_exec import run_commands
base = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
tok = "fzis25xbnet1388rmkg4d1fax8e31kwx"
cmds = [
    "echo ===PS===; ps -ef | grep -E 'curl|install_ltx' | grep -v grep || echo none",
    "echo ===SIZE===; stat -c LTX=%s /root/ComfyUI/models/checkpoints/ltxv-2b-0.9.8-distilled.safetensors 2>/dev/null; stat -c T5=%s /root/ComfyUI/models/text_encoders/t5xxl_fp8_e4m3fn.safetensors 2>/dev/null; ls -lh /root/ComfyUI/models/checkpoints/ltxv-2b-0.9.8-distilled.safetensors /root/ComfyUI/models/text_encoders/t5xxl_fp8_e4m3fn.safetensors 2>/dev/null",
    "echo ===GREP===; grep -E 'SIZE_|SHA_|DONE|SIZE_OK|SIZE_BAD|SHA_OK|SHA_BAD|curl_fail|try=' /tmp/install_ltx_ms.log | tail -40; echo MARKER",
]
print(run_commands(base, tok, cmds, wait=2.0, quiet_seconds=20.0))
