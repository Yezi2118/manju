# -*- coding: utf-8 -*-
"""全流程顺畅冒烟 — 小云雀对齐流水线（不启仙宫云 / 不实跑出图）。"""
import sys, os, json, urllib.request, inspect
from pathlib import Path

ROOT = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
UI = Path(r"E:\漫剧工作流\desktop-ui\src")
sys.path.insert(0, str(ROOT))
import stylepacks, scenesheet, charsheet, refbind

BASE = "http://127.0.0.1:8760"

def hit(method, path, body=None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))

def main():
    results = []
    def check(name, ok, detail=""):
        results.append((name, bool(ok), detail))
        print(("OK  " if ok else "FAIL"), name, "—", detail)

    hit("POST", "/api/settings", {"style_pack": "韩式条漫风"})
    s = hit("GET", "/api/settings")["settings"]
    check("style_pack", s.get("style_pack") == "韩式条漫风", s.get("style_pack"))
    check("style_synced", (s.get("style") or "").startswith("korean webtoon"), (s.get("style") or "")[:60])
    check("preset_synced", s.get("style_preset") == "韩漫唯美", str(s.get("style_preset")))
    sm = hit("POST", "/api/script/summary", {"text": "沈府后院\n苏小满：来了\n沈清言走进\n"})
    check("summary", sm.get("ok") and "粗估" in str(sm.get("summary") or ""), str(sm.get("summary") or "")[:60])
    check("chars_clothing", "服装" in (s.get("characters") or ""))
    check("scenes_five", all(x in (s.get("scenes") or "") for x in ["布局", "材质", "光照", "陈设", "氛围"]))
    check("polish_api", hit("POST", "/api/scenes/polish", {}).get("ok"))
    ready = hit("POST", "/api/assets/readiness", {})
    check("readiness", ready.get("ok"))
    check("packs24", len(stylepacks.pack_choices()) == 24)
    p = stylepacks.apply_pack_to_params({
        "style_pack": "日系赛璐璐",
        "style": "chinese comic style, thick paint rendering, bold color blocks, clean line art, soft rim light, cinematic lighting, masterpiece, best quality, ultra detailed",
        "style_preset": "国漫厚涂",
    })
    check("stale_style_cleared", "japanese anime cel" in (p.get("style") or ""))
    check("stale_preset_cleared", p.get("style_preset") == stylepacks.STYLE_PACKS["日系赛璐璐"].get("style_preset_ui"))
    p2 = stylepacks.apply_pack_to_params({
        "style_pack": "韩式条漫风",
        "style": "chinese comic style, thick paint, rich brushstrokes, saturated colors",
        "style_preset": "国漫厚涂",
        "genre": "古风权谋",
    })
    check("stale_style_short_cleared", "korean webtoon" in (p2.get("style") or "") and "thick paint" not in (p2.get("style") or ""))
    check("stale_genre_preserved", p2.get("genre") == "古风权谋")
    check("stale_preset_han", p2.get("style_preset") == stylepacks.STYLE_PACKS["韩式条漫风"].get("style_preset_ui"))
    check("shot_scenes_ep", "ep" in str(inspect.signature(refbind._shot_scenes)))
    co = (UI / "components" / "CreateOriginalModal.tsx").read_text(encoding="utf-8")
    check("create_cta", "drama-orig-footer" in co and "立即创建" in co)
    check("create_to_script", "tab: 'script'" in co or 'tab: "script"' in co)
    ss = (UI / "pages" / "ScriptSetupPage.tsx").read_text(encoding="utf-8")
    check("gallery", "AssetSheetGallery" in ss)
    sb = (UI / "pages" / "StoryboardPage.tsx").read_text(encoding="utf-8")
    check("ensure_refs", "ensureAssetRefs" in sb)
    fail = [n for n, o, _ in results if not o]
    print("PASS", sum(1 for _, o, _ in results if o), "/", len(results))
    if fail:
        print("FAILED", fail)
        return 1
    print("PIPELINE SMOOTH SMOKE ALL OK")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
