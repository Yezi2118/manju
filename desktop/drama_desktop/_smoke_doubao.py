# -*- coding: utf-8 -*-
"""Doubao channel smoke: key-missing + dry-run. No paid calls."""
import os, sys, json, traceback
from pathlib import Path

DESK = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
sys.path.insert(0, str(DESK))

import doubao

def main():
    ok = []
    for k in ("DOUBAO_DRY_RUN", "ARK_API_KEY", "DOUBAO_API_KEY", "VOLCENGINE_API_KEY"):
        os.environ.pop(k, None)
    try:
        doubao.require_key({"doubao_api_key": "", "doubao_dry_run": False, "mock": False})
        raise AssertionError("should have raised")
    except doubao.DoubaoError as e:
        assert "API Key" in str(e) or "Key" in str(e)
        ok.append("missing_key")

    os.environ["DOUBAO_DRY_RUN"] = "1"
    raw = doubao.generate_image({"doubao_dry_run": True}, "test prompt")
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    ok.append("dry_img")
    v = doubao.generate_video({"doubao_dry_run": True}, "test")
    assert b"ftyp" in v
    ok.append("dry_vid")
    t = doubao.chat({"doubao_dry_run": True}, [{"role": "user", "content": "hi"}])
    assert "dry-run" in t
    ok.append("dry_chat")

    import app as appmod
    assert "doubao" in appmod.IMG_CHANNELS
    ch, why = appmod.img_channel({"img_channel": "doubao", "doubao_dry_run": True})
    assert ch == "doubao", (ch, why)
    ok.append("img_channel_doubao")

    # no key, no dry_run -> fallback cloud
    for k in ("DOUBAO_DRY_RUN",):
        os.environ.pop(k, None)
    ch2, why2 = appmod.img_channel({"img_channel": "doubao", "doubao_api_key": "", "doubao_dry_run": False, "mock": False})
    assert ch2 == "cloud", (ch2, why2)
    ok.append("img_channel_fallback")

    os.environ["DOUBAO_DRY_RUN"] = "1"
    vch, _ = appmod.video_channel({"video_channel": "doubao", "doubao_dry_run": True})
    assert vch == "doubao"
    ok.append("video_channel_doubao")

    st = doubao.status_blob({"doubao_api_key": "abcd1234efgh5678", "doubao_dry_run": True})
    assert st["key_masked"] and "abcd" in st["key_masked"]
    ok.append("status_mask")
    print("SMOKE_OK", ",".join(ok))

if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
