# -*- coding: utf-8 -*-
from remote_exec import run_commands
base = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
tok = "fzis25xbnet1388rmkg4d1fax8e31kwx"
cmds = [
    "echo ===PS===; ps aux | grep -E 'install_ltx|curl.*ltxv|curl.*t5xxl|huggingface' | grep -v grep",
    "echo ===SIZES===; ls -la /root/ComfyUI/models/checkpoints/ltxv* 2>/dev/null; ls -la /root/ComfyUI/models/text_encoders/t5xxl* 2>/dev/null; echo ---; stat -c LTX=%s /root/ComfyUI/models/checkpoints/ltxv-2b-0.9.8-distilled.safetensors 2>/dev/null; stat -c T5=%s /root/ComfyUI/models/text_encoders/t5xxl_fp8_e4m3fn.safetensors 2>/dev/null",
    "echo ===LOG===; tail -60 /tmp/install_ltx_reinstall.log 2>/dev/null; echo ===MARKER===",
]
print(run_commands(base, tok, cmds, wait=2.0, quiet_seconds=20.0))
