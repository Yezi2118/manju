# -*- coding: utf-8 -*-
"""P0 smoke: create stub refs, auto-bind, gate reject empty, appearance unit."""
import os, sys, json, struct, zlib
sys.path.insert(0, r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
import refbind, storyboard

EP = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧\旧花轿"
CSV = os.path.join(EP, "分镜表.csv")

def tiny_png(path, rgb=(200, 40, 40)):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # 1x1 PNG
    w = h = 1
    r, g, b = rgb
    raw = b"\x00" + bytes([r, g, b])
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(data)

# stub assets named after characters/scenes
chars = [("苏小满.png", (220, 60, 60)), ("媒婆.png", (180, 140, 80)), ("沈砚白.png", (80, 90, 140))]
scenes = [("沈府后巷小门.png", (40, 40, 60))]
for name, rgb in chars:
    tiny_png(os.path.join(EP, "refs", "character", name), rgb)
for name, rgb in scenes:
    tiny_png(os.path.join(EP, "refs", "scene", name), rgb)
print("stub refs ok", refbind.list_ref_files(EP, "character"), refbind.list_ref_files(EP, "scene"))

# clear existing refs in meta for clean bind test
meta = storyboard.read_meta(CSV)
for sid, slot in list(meta.items()):
    if isinstance(slot, dict):
        slot.pop("ref_image", None)
        slot.pop("ref_scene", None)
storyboard.write_meta(CSV, meta)

chars_text = "苏小满：没盖红盖头、攥在手里的新嫁娘\n媒婆：领苏小满到沈府后巷小门的媒婆\n沈砚白：二十六岁，沈府三房"
scenes_text = "沈府后巷小门：雨夜青石巷，一顶旧花轿停在掉了半扇漆的小门前"

stats = refbind.auto_bind_refs(CSV, EP, characters_text=chars_text, scenes_text=scenes_text, overwrite=True)
print("BIND", json.dumps({k: stats[k] for k in ("bound_char","bound_scene","shots","char_ratio","scene_ratio","changed","char_files","scene_files")}, ensure_ascii=False))

meta2 = storyboard.read_meta(CSV)
# show first 5
preview = {k: {"ref_image": meta2[k].get("ref_image"), "ref_scene": meta2[k].get("ref_scene")} for k in list(meta2)[:5]}
print("META_PREVIEW", json.dumps(preview, ensure_ascii=False, indent=2))
n_with_ref = sum(1 for s in meta2.values() if isinstance(s, dict) and s.get("ref_image"))
n_with_scene = sum(1 for s in meta2.values() if isinstance(s, dict) and s.get("ref_scene"))
print("COUNTS ref_image=%d ref_scene=%d / %d" % (n_with_ref, n_with_scene, len(meta2)))

# gate should pass now
g = refbind.zone2_ref_gate(CSV, EP, shot=2)
print("GATE_OK", g)

# gate reject: clear shot 2 refs
meta3 = storyboard.read_meta(CSV)
meta3["2"] = dict(meta3.get("2") or {})
meta3["2"]["ref_image"] = []
meta3["2"].pop("ref_scene", None)
# keep people-looking prompt; strip scene too
storyboard.write_meta(CSV, meta3)
try:
    refbind.zone2_ref_gate(CSV, EP, shot=2)
    print("GATE_FAIL_EXPECTED but passed?!")
except refbind.RefGateError as e:
    print("GATE_REJECT_OK", str(e)[:200].replace("\n", " | "))

# restore bind
stats2 = refbind.auto_bind_refs(CSV, EP, characters_text=chars_text, scenes_text=scenes_text, overwrite=True)
print("REBIND", stats2["bound_char"], stats2["bound_scene"], stats2["changed"])

# appearance unit via nodes helpers
sys.path.insert(0, r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\custom_nodes\comfyui_drama_pipeline")
# import may fail without torch/comfy — exec just the static methods by loading source lightly
import importlib.util
# Call parse via DramaScriptToStoryboard without full comfy
from nodes import DramaScriptToStoryboard
cast = DramaScriptToStoryboard._parse_characters(chars_text)
row = {"画面提示词": "轿帘掀开，苏小满自己走下轿，红盖头没盖", "关键人物": "苏小满"}
who = DramaScriptToStoryboard._who_appearance(DramaScriptToStoryboard, row, cast)
print("WHO", who)
assert "苏小满" in who and "新嫁娘" in who
print("APPEARANCE_OK")

# compose helper
from nodes import shot_video_for
clip = shot_video_for(os.path.join(EP, "clips"), 1)
print("CLIP1", clip, "exists", bool(clip and os.path.isfile(clip)))
print("SMOKE_DONE")
