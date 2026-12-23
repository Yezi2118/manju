# -*- coding: utf-8 -*-
"""Cheap live smoke: Seed Evolving chat ping. Never print full key."""
import json, sys, traceback
from pathlib import Path

DESK = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
sys.path.insert(0, str(DESK))

import doubao

def mask(k):
    k = str(k or "")
    if not k: return ""
    if len(k) <= 8: return "***"
    return k[:4] + "…" + k[-4:]

def scrub(s):
    """Remove anything that looks like an ark- key from error text."""
    import re
    return re.sub(r"ark-[A-Za-z0-9_\-]{8,}", "ark-***", str(s or ""))

settings = json.loads((DESK / "data" / "settings.json").read_text(encoding="utf-8"))
# strip env overrides that could confuse
import os
for k in ("DOUBAO_DRY_RUN",):
    os.environ.pop(k, None)

c = doubao.cfg(settings)
print("CFG base=", c["base_url"])
print("CFG llm_model=", c["llm_model"])
print("CFG key_masked=", mask(c["api_key"]), "len=", len(c["api_key"]))
print("CFG dry_run=", c["dry_run"])

result = {"ok": False, "phase": "init", "error": "", "reply_preview": "", "http_hint": ""}

# Prefer cheapest: models list GET if available, else tiny chat
try:
    result["phase"] = "models_list"
    url = c["base_url"] + "/models"
    try:
        models = doubao._http_json("GET", url, c["api_key"], timeout=30)
        # summarize without dumping everything
        data = models.get("data") or models.get("models") or models
        n = len(data) if isinstance(data, list) else "n/a"
        names = []
        if isinstance(data, list):
            for item in data[:8]:
                if isinstance(item, dict):
                    names.append(str(item.get("id") or item.get("name") or "")[:80])
        result["models_count"] = n
        result["models_sample"] = names
        result["models_ok"] = True
        print("MODELS_OK count=", n, "sample=", names[:5])
    except doubao.DoubaoError as e:
        result["models_ok"] = False
        result["models_error"] = scrub(e)
        print("MODELS_FAIL", scrub(e)[:300])
except Exception as e:
    result["models_ok"] = False
    result["models_error"] = scrub(e)
    print("MODELS_EXC", scrub(e)[:300])

# Chat ping (actual connectivity for Seed Evolving)
try:
    result["phase"] = "chat_ping"
    reply = doubao.chat(
        settings,
        [{"role": "user", "content": "只回复一个字：通"}],
        temperature=0,
        timeout=60,
    )
    result["ok"] = True
    result["reply_preview"] = scrub(reply)[:120]
    result["reply_len"] = len(reply or "")
    print("CHAT_OK preview=", result["reply_preview"])
except doubao.DoubaoError as e:
    result["ok"] = False
    result["error"] = scrub(e)
    print("CHAT_FAIL", scrub(e)[:500])
except Exception as e:
    result["ok"] = False
    result["error"] = scrub("%s: %s" % (type(e).__name__, e))
    traceback.print_exc()
    print("CHAT_EXC", result["error"][:500])

# Channel helpers
import app as appmod
img_ch, img_why = appmod.img_channel(settings)
vid_ch, vid_why = appmod.video_channel(settings)
result["img_channel"] = img_ch
result["img_why"] = scrub(img_why)[:200]
result["video_channel"] = vid_ch
result["video_why"] = scrub(vid_why)[:200]
print("IMG_CHANNEL", img_ch, img_why)
print("VIDEO_CHANNEL", vid_ch, vid_why)

out = DESK / "_doubao_live_smoke.json"
# ensure no secrets
safe = dict(result)
safe["key_masked"] = mask(c["api_key"])
safe["base_url"] = c["base_url"]
safe["llm_model"] = c["llm_model"]
out.write_text(json.dumps(safe, ensure_ascii=False, indent=2), encoding="utf-8")
print("WROTE", out)
print("FINAL", "PASS" if result["ok"] else "FAIL")
