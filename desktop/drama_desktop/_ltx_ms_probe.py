# -*- coding: utf-8 -*-
from remote_exec import run_commands
base = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
tok = "fzis25xbnet1388rmkg4d1fax8e31kwx"
cmds = [
    r"""bash -lc 'set -x; rm -f /tmp/ms_probe.bin; timeout 25 curl -sS -L --max-time 20 -o /tmp/ms_probe.bin -w "code=%{http_code} size=%{size_download} type=%{content_type} url=%{url_effective}\n" "https://www.modelscope.cn/models/Lightricks/LTX-Video/resolve/master/ltxv-2b-0.9.8-distilled.safetensors"; ls -la /tmp/ms_probe.bin; xxd -l 32 /tmp/ms_probe.bin; file /tmp/ms_probe.bin'""",
    r"""bash -lc 'timeout 25 curl -sS -L --max-time 20 -o /tmp/ms_t5.bin -w "code=%{http_code} size=%{size_download}\n" "https://www.modelscope.cn/models/AI-ModelScope/flux_text_encoders/resolve/master/t5xxl_fp8_e4m3fn.safetensors"; ls -la /tmp/ms_t5.bin; xxd -l 16 /tmp/ms_t5.bin; file /tmp/ms_t5.bin'""",
    "echo ===MS_SDK===; source /root/miniconda3/etc/profile.d/conda.sh && conda activate comfyui && python -c 'import modelscope; print(modelscope.__version__)' 2>&1 | tail -3",
    "echo ===MARKER===",
]
print(run_commands(base, tok, cmds, wait=5.0, quiet_seconds=50.0))
