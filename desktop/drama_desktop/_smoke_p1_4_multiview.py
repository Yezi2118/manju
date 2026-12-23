# -*- coding: utf-8 -*-
"""P1-4 smoke: DramaMultiView product path wiring, no live Comfy / no XGC spend."""
from __future__ import print_function
import ast, os, sys, tempfile, shutil, types

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop"
NODES = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\custom_nodes\comfyui_drama_pipeline\nodes.py"
BUILD = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\_build_drama_v3.py"
UI_SRC = r"E:\漫剧工作流\desktop-ui\src"
sys.path.insert(0, ROOT)
os.chdir(ROOT)

fails = 0

def check(name, cond, detail=""):
    global fails
    if cond:
        print("PASS", name, detail if detail is not None else "")
    else:
        fails += 1
        print("FAIL", name, detail if detail is not None else "")

# --- charsheet helpers ---
import charsheet
check("default_view_mode", charsheet.DEFAULT_VIEW_MODE == "三视图（正/侧/背）")
check("view_modes_synced_keys",
      set(charsheet.VIEW_MODES.keys()) >= {"三视图（正/侧/背）", "六视图（含顶视）"})
check("normalize_unknown",
      charsheet.normalize_view_mode("nope") == charsheet.DEFAULT_VIEW_MODE)
check("empty_prompt", charsheet.multiview_prompt("") == "")

chars = charsheet.parse_characters("苏小满：红嫁衣古装新娘抱盖头\n媒婆：中年媒人")
check("parse_two", len(chars) == 2, chars)
sheet = charsheet.sheet_prompt(chars[0], style="anime", hint="ancient")
mv = charsheet.multiview_prompt(sheet, view_mode="三视图（正/侧/背）")
check("mv_contains_layout", "正面" in mv and "侧面" in mv and "背面" in mv, mv[:120])
check("mv_keeps_subject", "红嫁衣" in mv or "盖头" in mv, mv[:160])
rows = charsheet.multiview_rows(chars, view_mode="四视图（正/侧/背/四分之三）")
check("rows_len", len(rows) == 2)
check("rows_view_mode", rows[0]["_view_mode"].startswith("四视图"))
check("dir_name", charsheet.multiview_dir_name("苏小满") == "苏小满_mv")

# --- nodes.py still registers DramaMultiView ---
nodes_txt = open(NODES, "r", encoding="utf-8").read()
check("node_class", "class DramaMultiView" in nodes_txt)
check("node_mapping", '"DramaMultiView": DramaMultiView' in nodes_txt)

# --- builder still wires zone0 Multiview (no hand-edited WF needed) ---
build_txt = open(BUILD, "r", encoding="utf-8").read()
check("builder_has_mv_node", 'node("DramaMultiView"' in build_txt)
check("builder_links_cs_to_mv", "link(cs, 0, mv, 0" in build_txt)

# --- app.py source markers ---
app_txt = open(os.path.join(ROOT, "app.py"), "r", encoding="utf-8").read()
check("route_multiview", '/api/characters/multiview' in app_txt)
check("gen_fn", "def generate_character_multiview" in app_txt)
check("gen_impl", "def _gen_character_multiview" in app_txt)
check("bind", "App.generate_character_multiview = generate_character_multiview" in app_txt)
check("ref_pick_kw", "ref_pick=\"\"" in app_txt or 'ref_pick=""' in app_txt)
check("sheets_default_intact",
      "def generate_character_sheets(self, characters=\"\", names=None, overwrite=False)" in app_txt
      or "def generate_character_sheets(self, characters='', names=None, overwrite=False)" in app_txt
      or ("def generate_character_sheets" in app_txt and "/api/characters/sheets" in app_txt))
# regression markers
check("regress_p0c_pull", "_pull_remote_artifacts" in app_txt)
check("regress_p0f_people", "write_people" in app_txt)
check("regress_p1_1_gate", "assert_asset_approval" in app_txt and "asset_approval_gate" in app_txt)
check("regress_p1_2_retry", 'mode == "retry_failed"' in app_txt or "mode == 'retry_failed'" in app_txt)

# --- py_compile ---
import py_compile
try:
    py_compile.compile(os.path.join(ROOT, "charsheet.py"), doraise=True)
    py_compile.compile(os.path.join(ROOT, "app.py"), doraise=True)
    check("py_compile", True)
except Exception as e:
    check("py_compile", False, str(e))

# --- dry-run _gen_character_multiview with fake App (no Comfy) ---
import app as appmod

tmpdir = tempfile.mkdtemp(prefix="p1-4-mv-")
try:
    base = os.path.join(tmpdir, "refs", "character")
    os.makedirs(base, exist_ok=True)
    # fake existing sheet
    sheet_png = os.path.join(base, "苏小满.png")
    open(sheet_png, "wb").write(b"\x89PNG\r\n\x1a\n" + b"\0" * 32)

    class FakeApp(object):
        def __init__(self):
            self.settings = {
                "characters": "苏小满：红嫁衣古装新娘\n媒婆：中年媒人",
                "genre": "古言宫廷",
                "style": "anime",
                "drama_name": "测多视图",
                "img_channel": "local",
            }
            self._calls = []

        def episode_dir(self, params):
            return tmpdir

        def artifact_url(self, path):
            return "file://" + path.replace("\\", "/")

        def _gen_sheet_via_comfy(self, params, prompt, name, ch, ref_pick=""):
            self._calls.append({
                "prompt": prompt, "name": name, "ch": ch, "ref_pick": ref_pick,
            })
            # return tiny fake png bytes
            return b"\x89PNG\r\n\x1a\n" + b"FAKEIMAGEBYTES" + os.urandom(16)

    # patch module helpers used inside
    fake = FakeApp()
    # _save_image_bytes must write file
    def _save(raw, stem):
        path = stem + ".png"
        open(path, "wb").write(raw if isinstance(raw, (bytes, bytearray)) else b"x")
        return path

    # img_channel returns local
    appmod.img_channel = lambda params: ("local", "smoke")
    appmod._has_cjk = lambda s: True
    appmod._translate_for_sd = lambda s, p: s  # keep as-is for smoke
    appmod._save_image_bytes = _save
    appmod._characters_genre_hint = lambda g, c: ("古言宫廷", "ancient chinese")
    appmod._gen_one_image = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("direct should not run"))

    # skip existing → first call overwrite False should skip if we pre-create
    mv_dir = os.path.join(base, "苏小满_mv")
    os.makedirs(mv_dir, exist_ok=True)
    open(os.path.join(mv_dir, "turnaround.png"), "wb").write(b"old")
    r_skip = appmod._gen_character_multiview(
        fake, characters=fake.settings["characters"], names=["苏小满"],
        overwrite=False, view_mode="三视图（正/侧/背）")
    check("skip_existing",
          r_skip.get("ok") and any(it.get("skipped") for it in r_skip.get("items") or []),
          r_skip)

    # overwrite path → should call comfy with ref_pick to sheet
    r = appmod._gen_character_multiview(
        fake, characters=fake.settings["characters"], names=["苏小满"],
        overwrite=True, view_mode="三视图（正/侧/背）", use_sheet_ref=True)
    check("gen_ok", r.get("ok") is True, r)
    check("gen_view_mode", r.get("view_mode", "").startswith("三视图"), r.get("view_mode"))
    check("gen_item_path_in_mv_dir",
          bool(r.get("items")) and ("_mv" in (r["items"][0].get("path") or "").replace("\\", "/")),
          r.get("items"))
    check("comfy_called", len(fake._calls) >= 1, fake._calls)
    if fake._calls:
        call = fake._calls[-1]
        check("prompt_has_layout", "正面" in call["prompt"] or "三视图" in call["prompt"],
              call["prompt"][:100])
        check("ref_pick_points_sheet",
              "苏小满.png" in (call.get("ref_pick") or "").replace("\\", "/"),
              call.get("ref_pick"))
        check("flat_alias_exists",
              os.path.isfile(os.path.join(base, "苏小满_mv.png")),
              os.listdir(base))

    # empty characters + empty settings → refuse（与定妆 sheets 同款：body 空则回落 settings）
    fake.settings["characters"] = ""
    r_empty = appmod._gen_character_multiview(fake, characters="", names=None)
    check("refuse_empty_chars", r_empty.get("ok") is False and "角色" in (r_empty.get("error") or ""),
          r_empty)
    # body 空但 settings 有人设 → 仍可跑（产品：按钮可只靠已保存设定）
    fake.settings["characters"] = "苏小满：红嫁衣古装新娘"
    r_fallback = appmod._gen_character_multiview(fake, characters="", names=["苏小满"], overwrite=True)
    check("fallback_settings_chars", r_fallback.get("ok") is True, r_fallback)

    # wrapper normalize names string
    fake2 = FakeApp()
    fake2._gen_sheet_via_comfy = fake._gen_sheet_via_comfy
    # use generate wrapper
    # need App method binding style — call unbound
    r_wrap = appmod.generate_character_multiview(
        fake, characters="苏小满：红衣", names="苏小满", overwrite=True)
    check("wrapper_ok", r_wrap.get("ok") is True or bool(r_wrap.get("items")), r_wrap)

finally:
    shutil.rmtree(tmpdir, ignore_errors=True)

# --- UI source ---
api = open(os.path.join(UI_SRC, "api", "index.ts"), "r", encoding="utf-8").read()
page = open(os.path.join(UI_SRC, "pages", "ScriptSetupPage.tsx"), "r", encoding="utf-8").read()
check("ui_api", "generateCharacterMultiview" in api and "/api/characters/multiview" in api)
check("ui_button", "生成多视图" in page and "handleGenerateMultiview" in page)
check("ui_opt_in", "生成定妆照" in page)  # single-view still present

# --- synced ui bundle ---
ui_dst = os.path.join(ROOT, "ui", "assets")
bundled = False
if os.path.isdir(ui_dst):
    for fn in os.listdir(ui_dst):
        if fn.startswith("ScriptSetupPage") and fn.endswith(".js"):
            t = open(os.path.join(ui_dst, fn), "r", encoding="utf-8", errors="ignore").read()
            if "multiview" in t or "多视图" in t:
                bundled = True
                break
check("ui_synced_bundle", bundled)

print("----")
print("FAIL count", fails)
sys.exit(1 if fails else 0)