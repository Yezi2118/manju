# -*- coding: utf-8 -*-
import json
from pathlib import Path

root = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
settings_path = root / "data" / "settings.json"
s = json.loads(settings_path.read_text(encoding="utf-8"))
prev = {
    "llm_model": s.get("llm_model"),
    "doubao_llm_model": s.get("doubao_llm_model"),
    "doubao_img_model": s.get("doubao_img_model"),
    "doubao_vid_model": s.get("doubao_vid_model"),
}
print("BEFORE", json.dumps(prev, ensure_ascii=False))
s["llm_model"] = "ep-20261101120953-2l55z"
s["doubao_llm_model"] = "ep-20261101120953-2l55z"
s["doubao_img_model"] = "ep-20261101121113-244n7"
# leave doubao_vid_model unchanged (Seedance not created yet)
settings_path.write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
s2 = json.loads(settings_path.read_text(encoding="utf-8"))
after = {
    "llm_model": s2.get("llm_model"),
    "doubao_llm_model": s2.get("doubao_llm_model"),
    "doubao_img_model": s2.get("doubao_img_model"),
    "doubao_vid_model": s2.get("doubao_vid_model"),
}
print("AFTER", json.dumps(after, ensure_ascii=False))
(root / "_ark_ep_prev.json").write_text(
    json.dumps({"before": prev, "after": after}, ensure_ascii=False, indent=2),
    encoding="utf-8",
)

# doubao.py defaults
p = root / "doubao.py"
t = p.read_text(encoding="utf-8")
repls = [
    ('DEFAULT_LLM_MODEL = "doubao-seed-evolving"', 'DEFAULT_LLM_MODEL = "ep-20261101120953-2l55z"'),
    ('DEFAULT_IMG_MODEL = "doubao-seedream-5-0-pro-260628"', 'DEFAULT_IMG_MODEL = "ep-20261101121113-244n7"'),
]
for a, b in repls:
    if a not in t:
        # already updated?
        if b.split(" = ")[1].strip('"') in t:
            print("skip already", b)
            continue
        raise SystemExit("missing in doubao.py: " + a)
    t = t.replace(a, b, 1)
p.write_text(t, encoding="utf-8")
print("doubao.py defaults ok")

# app.py DEFAULTS dict only (first occurrence of each)
p2 = root / "app.py"
t2 = p2.read_text(encoding="utf-8")
repls2 = [
    ('"doubao_llm_model": "doubao-seed-evolving"', '"doubao_llm_model": "ep-20261101120953-2l55z"'),
    ('"doubao_img_model": "doubao-seedream-5-0-pro-260628"', '"doubao_img_model": "ep-20261101121113-244n7"'),
]
for a, b in repls2:
    if a not in t2:
        if '"doubao_llm_model": "ep-20261101120953-2l55z"' in t2 and "llm" in a:
            print("skip already app llm")
            continue
        if '"doubao_img_model": "ep-20261101121113-244n7"' in t2 and "img" in a:
            print("skip already app img")
            continue
        raise SystemExit("missing in app.py: " + a)
    t2 = t2.replace(a, b, 1)
p2.write_text(t2, encoding="utf-8")
print("app.py defaults ok")
