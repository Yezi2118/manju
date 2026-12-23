# -*- coding: utf-8 -*-
import json, urllib.request, sys
from pathlib import Path

def mask(k):
    k = str(k or "")
    if not k: return ""
    if len(k) <= 8: return "***"
    return k[:4] + "…" + k[-4:]

# 1) bootstrap
with urllib.request.urlopen("http://127.0.0.1:8760/api/bootstrap", timeout=10) as r:
    boot = json.loads(r.read().decode("utf-8", "replace"))
s = boot.get("settings") or {}
db = boot.get("doubao") or {}
print("=== BOOTSTRAP ===")
print("doubao.status:", json.dumps(db, ensure_ascii=False))
for k in ("img_channel","video_channel","llm_provider","llm_base_url","llm_model",
          "doubao_base_url","doubao_llm_model","doubao_img_model","doubao_vid_model","doubao_dry_run"):
    print(f"settings.{k} =", s.get(k, "<missing>"))
print("settings.doubao_api_key present=", bool(str(s.get("doubao_api_key") or "").strip()),
      "len=", len(str(s.get("doubao_api_key") or "")),
      "masked_hint=", mask(s.get("doubao_api_key")) if len(str(s.get("doubao_api_key") or ""))>1 else "(redacted-or-empty)")
print("cloud.doubao =", (boot.get("cloud") or {}).get("doubao"))
print("video_channel resolved =", boot.get("video_channel"))
print("video_channel_requested =", boot.get("video_channel_requested"))

# 2) disk settings confirmation
disk = json.loads(Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\data\settings.json").read_text(encoding="utf-8"))
print("=== DISK ===")
print("key present=", bool(str(disk.get("doubao_api_key") or "").strip()),
      "masked=", mask(disk.get("doubao_api_key")),
      "len=", len(str(disk.get("doubao_api_key") or "")))
print("img_channel=", disk.get("img_channel"), "video_channel=", disk.get("video_channel"), "llm_provider=", disk.get("llm_provider"))
