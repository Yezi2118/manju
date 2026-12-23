# -*- coding: utf-8 -*-
from remote_exec import run_commands

base = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
tok = "fzis25xbnet1388rmkg4d1fax8e31kwx"
cmds = [
    "echo ===DISK===; df -h / | tail -1",
    "echo ===LTX===; ls -la /root/ComfyUI/models/checkpoints/ltxv* 2>/dev/null; stat -c SIZE=%s /root/ComfyUI/models/checkpoints/ltxv-2b-0.9.8-distilled.safetensors 2>/dev/null; echo LTX_STAT_RC=$?",
    "echo ===T5===; ls -la /root/ComfyUI/models/text_encoders/t5xxl* 2>/dev/null; stat -c SIZE=%s /root/ComfyUI/models/text_encoders/t5xxl_fp8_e4m3fn.safetensors 2>/dev/null; echo T5_STAT_RC=$?",
    "echo ===COMFY===; curl -s -m 5 http://127.0.0.1:8188/system_stats | head -c 300; echo",
    "echo ===NET===; curl -s -m 12 -o /dev/null -w hf=%{http_code}/%{time_total}s\\n https://huggingface.co; curl -s -m 12 -o /dev/null -w mirror=%{http_code}/%{time_total}s\\n https://hf-mirror.com",
    "echo ===MARKER===DONE",
]
out = run_commands(base, tok, cmds, wait=2.5, quiet_seconds=25.0)
print(out)
