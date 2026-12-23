#!/bin/bash
set +e
LOG=/tmp/bootstrap_hanfu_wan.log
exec >"$LOG" 2>&1
echo BOOTSTRAP_START $(date -Iseconds)
PACK=/root/xg-data/comfy_packs
mkdir -p "$PACK/loras" /root/ComfyUI/models/loras
DEST=/tmp/hanfu_illustrious_V1.0.safetensors
NEED=1
if [ -f "$DEST" ]; then
  SZ=$(stat -c%s "$DEST" 2>/dev/null || echo 0)
  echo EXISTING_TMP $SZ
  if [ "$SZ" -ge 60000000 ]; then NEED=0; fi
fi
if [ "$NEED" = 1 ]; then
  echo REDOWNLOAD_HANFU
  rm -f "$DEST"
  curl -L --fail --connect-timeout 30 --max-time 600 -A Mozilla/5.0 -o "$DEST" "https://hf-mirror.com/75dhsx/bolero537/resolve/main/hanfu_illustrious_V1.0.safetensors"
  echo CURL_EXIT=$?
fi
ls -lah "$DEST" || true
SZ=$(stat -c%s "$DEST" 2>/dev/null || echo 0)
if [ "$SZ" -ge 60000000 ]; then
  cp -f "$DEST" "$PACK/loras/hanfu_illustrious_V1.0.safetensors"
  ln -sfn "$PACK/loras/hanfu_illustrious_V1.0.safetensors" /root/ComfyUI/models/loras/hanfu_illustrious_V1.0.safetensors
  echo HANFU_LINKED
  ls -lah "$PACK/loras/hanfu_illustrious_V1.0.safetensors" /root/ComfyUI/models/loras/hanfu_illustrious_V1.0.safetensors
else
  echo HANFU_TOO_SMALL $SZ
fi
base64 -d /install_hanfu_wan.b64 > /tmp/install_hanfu_wan.sh
chmod +x /tmp/install_hanfu_wan.sh
# kill only prior install PIDs via pgrep exact script path, avoid matching this bootstrap text awkwardly
for p in $(pgrep -f '^bash /tmp/install_hanfu_wan.sh' || true); do kill "$p" 2>/dev/null || true; done
sleep 1
setsid nohup bash /tmp/install_hanfu_wan.sh </dev/null >/dev/null 2>&1 &
echo STARTED_PID=$!
sleep 25
wc -l /tmp/install_hanfu_wan.log || true
tail -50 /tmp/install_hanfu_wan.log || true
echo BOOTSTRAP_DONE $(date -Iseconds)
