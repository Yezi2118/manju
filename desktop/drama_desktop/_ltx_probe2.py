# -*- coding: utf-8 -*-
from remote_exec import run_commands
base = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
tok = "fzis25xbnet1388rmkg4d1fax8e31kwx"
cmds = [
    "echo ===REAL===; LTX=/root/ComfyUI/models/checkpoints/ltxv-2b-0.9.8-distilled.safetensors; T5=/root/ComfyUI/models/text_encoders/t5xxl_fp8_e4m3fn.safetensors; echo LTX_LINK=$(readlink -f $LTX); ls -laL $LTX; stat -L -c LTX_BYTES=%s $LTX; echo T5_LINK=$(readlink -f $T5); ls -laL $T5; stat -L -c T5_BYTES=%s $T5",
    "echo ===TARGET_EXISTS===; ls -la /.xgcos/.links/78f5b387-7201-5000-8919-aafa1aad2c19.safetensors; ls -la /.xgcos/.links/d29b6346-d6f3-5e14-955e-a26ef6b8214b.safetensors; file /.xgcos/.links/78f5b387-7201-5000-8919-aafa1aad2c19.safetensors 2>/dev/null | head -1",
    "echo ===HEADER===; python3 - <<'PY'\nimport os\np='/root/ComfyUI/models/checkpoints/ltxv-2b-0.9.8-distilled.safetensors'\nreal=os.path.realpath(p)\nprint('real', real)\nprint('exists', os.path.exists(real), 'isfile', os.path.isfile(real))\nprint('size', os.path.getsize(real) if os.path.exists(real) else None)\ntry:\n  with open(real,'rb') as f:\n    h=f.read(16)\n  print('header_hex', h.hex())\nexcept Exception as e:\n  print('READ_ERR', type(e).__name__, e)\nPY",
    "echo ===MARKER===DONE",
]
print(run_commands(base, tok, cmds, wait=3.0, quiet_seconds=30.0))
