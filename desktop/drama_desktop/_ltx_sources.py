# -*- coding: utf-8 -*-
from remote_exec import run_commands
base = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
tok = "fzis25xbnet1388rmkg4d1fax8e31kwx"
cmds = [
    # Probe alternate sources
    r"""python3 - <<'PY'
import urllib.request, ssl
ctx=ssl.create_default_context(); ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE
urls=[
 ('ms_ltx','https://www.modelscope.cn/models/Lightricks/LTX-Video/resolve/master/ltxv-2b-0.9.8-distilled.safetensors'),
 ('ms_t5','https://www.modelscope.cn/models/AI-ModelScope/flux_text_encoders/resolve/master/t5xxl_fp8_e4m3fn.safetensors'),
 ('hf_noxet','https://huggingface.co/Lightricks/LTX-Video/resolve/main/ltxv-2b-0.9.8-distilled.safetensors'),
 ('mirror_ltx','https://hf-mirror.com/Lightricks/LTX-Video/resolve/main/ltxv-2b-0.9.8-distilled.safetensors'),
]
for name,u in urls:
  try:
    req=urllib.request.Request(u, method='HEAD', headers={'User-Agent':'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
      print(name, r.status, r.headers.get('Content-Length'), r.headers.get('Content-Type'), r.geturl()[:120])
  except Exception as e:
    print(name, 'ERR', type(e).__name__, str(e)[:160])
PY""",
    "echo ===HF_HUB===; source /root/miniconda3/etc/profile.d/conda.sh && conda activate comfyui && python -c 'import huggingface_hub; print(huggingface_hub.__version__)'",
    "echo ===MARKER===",
]
print(run_commands(base, tok, cmds, wait=4.0, quiet_seconds=45.0))
