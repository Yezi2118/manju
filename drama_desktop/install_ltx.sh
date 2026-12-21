#!/bin/bash
# Install LTX-Video 2B distilled + T5 for ComfyUI i2v.
# Dual-source (P1-7): ModelScope first, then hf-mirror, then HuggingFace.
# Empirically (2026-10-31 XGC): HF Xet CDN SSL EOF; ModelScope worked.
#
# Usage:
#   bash install_ltx.sh              # download if incomplete
#   bash install_ltx.sh --probe      # probe reachable URLs only (NO download)
#   bash install_ltx.sh --dry-run    # alias of --probe
#   LTX_SOURCE=modelscope|hf-mirror|huggingface|auto bash install_ltx.sh
set -u

PROBE=0
for arg in "$@"; do
  case "$arg" in
    --probe|--dry-run|-n) PROBE=1 ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
  esac
done

CKPT_DIR="${CKPT_DIR:-/root/ComfyUI/models/checkpoints}"
TE_DIR="${TE_DIR:-/root/ComfyUI/models/text_encoders}"
mkdir -p "$CKPT_DIR" "$TE_DIR"
LTX="$CKPT_DIR/ltxv-2b-0.9.8-distilled.safetensors"
T5="$TE_DIR/t5xxl_fp8_e4m3fn.safetensors"

EXPECT_LTX=6340744492
EXPECT_T5=4893934904
EXPECT_SHA=76aa8c4786af752fa6f951947129d5290c3c6c0b2fadcadea6b5e114ae2cad8f
MIN_LTX=$((1000*1000*1000))
MIN_T5=$((1000*1000*1000))
LTX_SOURCE="${LTX_SOURCE:-auto}"

LTX_URLS_MS=("ms_ltx|https://www.modelscope.cn/models/Lightricks/LTX-Video/resolve/master/ltxv-2b-0.9.8-distilled.safetensors")
LTX_URLS_MIRROR=("hf_mirror_ltx|https://hf-mirror.com/Lightricks/LTX-Video/resolve/main/ltxv-2b-0.9.8-distilled.safetensors")
LTX_URLS_HF=("hf_ltx|https://huggingface.co/Lightricks/LTX-Video/resolve/main/ltxv-2b-0.9.8-distilled.safetensors")
T5_URLS_MS=(
  "ms_t5|https://www.modelscope.cn/models/AI-ModelScope/flux_text_encoders/resolve/master/t5xxl_fp8_e4m3fn.safetensors"
  "ms_t5_sd35|https://www.modelscope.cn/models/AI-ModelScope/stable-diffusion-3.5-large/resolve/master/text_encoders/t5xxl_fp8_e4m3fn.safetensors"
)
T5_URLS_MIRROR=("hf_mirror_t5|https://hf-mirror.com/comfyanonymous/flux_text_encoders/resolve/main/t5xxl_fp8_e4m3fn.safetensors")
T5_URLS_HF=("hf_t5|https://huggingface.co/comfyanonymous/flux_text_encoders/resolve/main/t5xxl_fp8_e4m3fn.safetensors")

size_of() { stat -c %s "$1" 2>/dev/null || echo 0; }

pick_url_list() {
  local kind="$1"
  case "$LTX_SOURCE" in
    modelscope|ms)
      if [ "$kind" = ltx ]; then printf '%s\n' "${LTX_URLS_MS[@]}"; else printf '%s\n' "${T5_URLS_MS[@]}"; fi ;;
    hf-mirror|mirror)
      if [ "$kind" = ltx ]; then printf '%s\n' "${LTX_URLS_MIRROR[@]}"; else printf '%s\n' "${T5_URLS_MIRROR[@]}"; fi ;;
    huggingface|hf)
      if [ "$kind" = ltx ]; then printf '%s\n' "${LTX_URLS_HF[@]}"; else printf '%s\n' "${T5_URLS_HF[@]}"; fi ;;
    auto|*)
      if [ "$kind" = ltx ]; then printf '%s\n' "${LTX_URLS_MS[@]}" "${LTX_URLS_MIRROR[@]}" "${LTX_URLS_HF[@]}"
      else printf '%s\n' "${T5_URLS_MS[@]}" "${T5_URLS_MIRROR[@]}" "${T5_URLS_HF[@]}"; fi ;;
  esac
}

probe_one() {
  local name="$1" url="$2" code
  code=$(curl -sI -L --connect-timeout 8 --max-time 15 -o /dev/null -w "%{http_code}" "$url" 2>/dev/null || echo "000")
  echo "PROBE $name http=$code url=$url"
  case "$code" in 200|301|302|307|308) return 0 ;; *) return 1 ;; esac
}

first_reachable() {
  local kind="$1" line name url
  while IFS= read -r line; do
    [ -z "$line" ] && continue
    name="${line%%|*}"; url="${line#*|}"
    if probe_one "$name" "$url"; then echo "$line"; return 0; fi
  done < <(pick_url_list "$kind")
  return 1
}

echo "=== install_ltx.sh (P1-7 dual-source) ==="
echo "LTX_SOURCE=$LTX_SOURCE PROBE=$PROBE"
df -h / 2>/dev/null | tail -1 || true

if [ "$PROBE" -eq 1 ]; then
  echo "=== PROBE ONLY (no download) ==="
  first_reachable ltx || echo "PROBE_LTX_NONE_REACHABLE"
  first_reachable t5 || echo "PROBE_T5_NONE_REACHABLE"
  echo "PROBE_DONE"; exit 0
fi

download_with_fallback() {
  local kind="$1" out="$2" expect="$3" label="$4" line name url ok=0 sz
  while IFS= read -r line; do
    [ -z "$line" ] && continue
    name="${line%%|*}"; url="${line#*|}"
    echo "=== try $label via $name ==="
    rm -f "$out"
    if curl -L --fail --retry 3 --retry-delay 5 -C - --connect-timeout 30 -o "$out" "$url"; then
      sz=$(size_of "$out")
      echo "${label}_SIZE=$sz expect=$expect source=$name"
      if [ "$sz" -eq "$expect" ] || [ "$sz" -ge $((expect * 95 / 100)) ]; then
        echo "${label}_SIZE_OK source=$name"; ok=1; break
      fi
      echo "${label}_SIZE_BAD source=$name"
    else
      echo "curl_fail source=$name size=$(size_of "$out")"
    fi
  done < <(pick_url_list "$kind")
  [ "$ok" -eq 1 ] || { echo "${label}_ALL_SOURCES_FAILED"; return 1; }
  return 0
}

echo "=== LTX checkpoint ==="
cur=$(size_of "$LTX"); echo "current size: $cur (expect $EXPECT_LTX)"
if [ "$cur" -eq "$EXPECT_LTX" ]; then
  echo "LTX already complete — skip"
  if command -v sha256sum >/dev/null 2>&1; then
    got=$(sha256sum "$LTX" | awk '{print $1}')
    [ "$got" = "$EXPECT_SHA" ] && echo LTX_SHA_OK || echo "LTX_SHA_MISMATCH got=$got"
  fi
else
  download_with_fallback ltx "$LTX" "$EXPECT_LTX" LTX || true
  if command -v sha256sum >/dev/null 2>&1; then
    got=$(sha256sum "$LTX" 2>/dev/null | awk '{print $1}'); echo "SHA=$got"
    [ "$got" = "$EXPECT_SHA" ] && echo LTX_SHA_OK || echo LTX_SHA_BAD
  fi
fi

echo "=== T5 text encoder ==="
cur=$(size_of "$T5"); echo "current size: $cur (expect $EXPECT_T5)"
if [ "$cur" -eq "$EXPECT_T5" ]; then
  echo "T5 already complete — skip"
else
  download_with_fallback t5 "$T5" "$EXPECT_T5" T5 || true
fi

echo "=== result ==="
ls -lh "$LTX" "$T5" 2>/dev/null || true
echo "INSTALL_LTX_DONE"
echo "Prefer ModelScope; force HF with LTX_SOURCE=huggingface. See install_ltx.SOURCES.md"
