# -*- coding: utf-8 -*-
"""P0-F smoke: fill people from roster + prompt, no live LLM."""
from __future__ import print_function
import os, sys, json, shutil, tempfile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop"
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import storyboard
import refbind

EP = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧\旧花轿"
CSV = os.path.join(EP, "分镜表.csv")
META = os.path.join(EP, "shots_meta.json")
CHARS = (
    "苏小满：古装新嫁娘，传统中式红嫁衣\n"
    "媒婆：古装媒婆中年妇人\n"
    "沈砚白：二十六岁古装书生沈府三房\n"
)

fails = 0

def check(name, cond, detail=""):
    global fails
    if cond:
        print("PASS", name, detail)
    else:
        fails += 1
        print("FAIL", name, detail)

# --- unit: declared names ---
names = storyboard.declared_character_names(CHARS)
check("declared_names", names == ["苏小满", "媒婆", "沈砚白"], names)

# --- unit: infer ---
hits = storyboard.infer_people_from_text(
    "轿帘被掀开，苏小满自己跨下轿，媒婆撑伞立在旁边", names)
check("infer_shot2", hits == ["苏小满", "媒婆"], hits)
hits_empty = storyboard.infer_people_from_text(
    "雨夜沈府后巷空镜，禁止人物禁止人脸，只拍花轿与巷门", names)
check("infer_empty_alley", hits_empty == [], hits_empty)

# --- integration on a temp copy of episode meta (do not clobber live refs) ---
tmpdir = tempfile.mkdtemp(prefix="p0f-people-")
try:
    csv_t = os.path.join(tmpdir, "分镜表.csv")
    shutil.copy2(CSV, csv_t)
    # copy meta so write_people merges into realistic slots
    if os.path.isfile(META):
        shutil.copy2(META, os.path.join(tmpdir, "shots_meta.json"))
    # strip people from temp meta to simulate post-zone1 emptiness
    meta = storyboard.read_meta(csv_t) or {}
    for k, slot in list(meta.items()):
        if isinstance(slot, dict) and "people" in slot:
            slot.pop("people", None)
            meta[k] = slot
    storyboard.write_meta(csv_t, meta)

    before = storyboard.read_shots(csv_t)
    empty_before = sum(1 for r in before if not (r.get("people") or []))
    check("before_mostly_empty", empty_before >= 10, "empty=%d/%d" % (empty_before, len(before)))

    stats = storyboard.write_people(csv_t, characters_text=CHARS, overwrite=False)
    print("write_people stats:", json.dumps(stats, ensure_ascii=False))
    check("filled_some", (stats.get("filled") or 0) >= 5, stats)
    check("written_some", (stats.get("written") or 0) >= 5, stats)

    after = storyboard.read_shots(csv_t)
    meta2 = storyboard.read_meta(csv_t) or {}
    # shot 2 should have 苏小满+媒婆
    s2 = None
    for i, r in enumerate(after, 1):
        if i == 2:
            s2 = r
            break
    check("shot2_people", set(s2.get("people") or []) >= {"苏小满", "媒婆"}, s2.get("people") if s2 else None)
    slot2 = meta2.get("2") or {}
    check("meta_shot2_people", set(storyboard.parse_people(slot2.get("people"))) >= {"苏小满", "媒婆"}, slot2.get("people"))

    # empty alley shot 1 should stay empty
    s1 = after[0]
    check("shot1_no_people", not (s1.get("people") or []), s1.get("people"))

    # idempotent second call
    stats2 = storyboard.write_people(csv_t, characters_text=CHARS, overwrite=False)
    check("idempotent_kept", (stats2.get("kept") or 0) >= (stats.get("written") or 0) - 1, stats2)

    # autobind should report people stats (on temp ep with no real refs dir — ok)
    # create minimal refs so bind can try
    refs_c = os.path.join(tmpdir, "refs", "character")
    os.makedirs(refs_c, exist_ok=True)
    # tiny non-stub-ish? stub filter may skip small files — just test people key in return
    bind = refbind.auto_bind_refs(csv_t, tmpdir, characters_text=CHARS, scenes_text="", overwrite=False)
    check("autobind_has_people_key", "people" in bind, list(bind.keys()))
    print("autobind people:", json.dumps(bind.get("people") or {}, ensure_ascii=False))

finally:
    shutil.rmtree(tmpdir, ignore_errors=True)

print("==== TOTAL %d FAIL %d ====" % (8 + 0, fails))  # printed individually
sys.exit(1 if fails else 0)