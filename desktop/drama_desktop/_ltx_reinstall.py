# -*- coding: utf-8 -*-
"""Delete truncated LTX/T5, start full reinstall from HuggingFace."""
from remote_exec import run_commands
import time

base = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
tok = "fzis25xbnet1388rmkg4d1fax8e31kwx"

# Expected (HuggingFace): LTX ~6.34GB, SHA256 76aa8c4786af752fa6f951947129d5290c3c6c0b2fadcadea6b5e114ae2cad8f
# T5 t5xxl_fp8_e4m3fn ~4.89GB
EXPECT_LTX = 6000000000  # min bytes
EXPECT_T5 = 4000000000

script = r'''#!/bin/bash
set -u
CKPT=/root/ComfyUI/models/checkpoints
TE=/root/ComfyUI/models/text_encoders
LTX="$CKPT/ltxv-2b-0.9.8-distilled.safetensors"
T5="$TE/t5xxl_fp8_e4m3fn.safetensors"
LTX_URL="https://huggingface.co/Lightricks/LTX-Video/resolve/main/ltxv-2b-0.9.8-distilled.safetensors"
T5_URL="https://huggingface.co/comfyanonymous/flux_text_encoders/resolve/main/t5xxl_fp8_e4m3fn.safetensors"
LOG=/tmp/install_ltx_reinstall.log
exec >"$LOG" 2>&1
echo "START $(date -Iseconds)"
echo "=== remove broken ==="
# remove symlink or truncated file so curl writes a real file
rm -f "$LTX" "$T5"
ls -la "$CKPT"/ltxv* 2>/dev/null || echo no_ltx
ls -la "$TE"/t5xxl* 2>/dev/null || echo no_t5
# probe Content-Length
echo "=== HEAD LTX ==="
curl -sI -L --max-time 30 "$LTX_URL" | tr -d '\r' | grep -iE 'HTTP/|content-length|location' | head -20
echo "=== HEAD T5 ==="
curl -sI -L --max-time 30 "$T5_URL" | tr -d '\r' | grep -iE 'HTTP/|content-length|location' | head -20
echo "=== download LTX ==="
curl -L --fail --retry 5 --retry-delay 8 -C - -o "$LTX" "$LTX_URL"
echo "LTX_EXIT=$?"
echo "LTX_SIZE=$(stat -c %s "$LTX" 2>/dev/null || echo 0)"
echo "=== download T5 ==="
curl -L --fail --retry 5 --retry-delay 8 -C - -o "$T5" "$T5_URL"
echo "T5_EXIT=$?"
echo "T5_SIZE=$(stat -c %s "$T5" 2>/dev/null || echo 0)"
echo "=== sha256 LTX (may take a bit) ==="
sha256sum "$LTX" || true
echo "DONE $(date -Iseconds)"
'''

cmds = [
    "cat > /tmp/install_ltx_reinstall.sh <<'EOS'\n" + script + "\nEOS",
    "chmod +x /tmp/install_ltx_reinstall.sh",
    "pkill -f 'curl.*ltxv-2b' 2>/dev/null; pkill -f install_ltx_reinstall 2>/dev/null; true",
    "setsid nohup bash /tmp/install_ltx_reinstall.sh </dev/null >/dev/null 2>&1 & echo STARTED_PID=$!; sleep 3; head -40 /tmp/install_ltx_reinstall.log; echo ===MARKER===",
]
print(run_commands(base, tok, cmds, wait=2.0, quiet_seconds=35.0))
