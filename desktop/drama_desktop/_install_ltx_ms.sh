#!/bin/bash
set -u
CKPT=/root/ComfyUI/models/checkpoints
TE=/root/ComfyUI/models/text_encoders
mkdir -p "$CKPT" "$TE"
LTX="$CKPT/ltxv-2b-0.9.8-distilled.safetensors"
T5="$TE/t5xxl_fp8_e4m3fn.safetensors"
LTX_URL="https://www.modelscope.cn/models/Lightricks/LTX-Video/resolve/master/ltxv-2b-0.9.8-distilled.safetensors"
T5_URL="https://www.modelscope.cn/models/AI-ModelScope/flux_text_encoders/resolve/master/t5xxl_fp8_e4m3fn.safetensors"
T5_URL2="https://www.modelscope.cn/models/AI-ModelScope/stable-diffusion-3.5-large/resolve/master/text_encoders/t5xxl_fp8_e4m3fn.safetensors"
EXPECT_LTX=6340744492
EXPECT_T5=4893934904
EXPECT_SHA=76aa8c4786af752fa6f951947129d5290c3c6c0b2fadcadea6b5e114ae2cad8f
LOG=/tmp/install_ltx_ms.log
exec >"$LOG" 2>&1
echo "START $(date -Iseconds)"
rm -f "$LTX" "$T5"
dl() {
  local url="$1" out="$2" expect="$3" name="$4"
  echo "=== DL $name ==="
  local tries=0
  while [ $tries -lt 8 ]; do
    tries=$((tries+1))
    echo "try=$tries $(date -Iseconds)"
    if curl -L --fail --retry 3 --retry-delay 5 -C - --connect-timeout 30 -o "$out" "$url"; then
      break
    fi
    echo "curl_fail exit=$? size=$(stat -c %s "$out" 2>/dev/null || echo 0)"
    sleep 5
  done
  local sz
  sz=$(stat -c %s "$out" 2>/dev/null || echo 0)
  echo "${name}_SIZE=$sz expect=$expect"
  if [ "$sz" -eq "$expect" ]; then echo "${name}_SIZE_OK"; else echo "${name}_SIZE_BAD"; fi
}
dl "$LTX_URL" "$LTX" "$EXPECT_LTX" LTX
echo "=== SHA LTX ==="
got=$(sha256sum "$LTX" | awk '{print $1}')
echo "SHA=$got"
if [ "$got" = "$EXPECT_SHA" ]; then echo LTX_SHA_OK; else echo LTX_SHA_BAD; fi
echo "=== DL T5 ==="
dl "$T5_URL" "$T5" "$EXPECT_T5" T5
sz=$(stat -c %s "$T5" 2>/dev/null || echo 0)
if [ "$sz" -lt 1000000000 ]; then
  echo "T5 too small, try fallback"
  rm -f "$T5"
  dl "$T5_URL2" "$T5" "$EXPECT_T5" T5
fi
echo "DONE $(date -Iseconds)"
ls -lh "$LTX" "$T5" 2>/dev/null