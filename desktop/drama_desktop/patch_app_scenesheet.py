# -*- coding: utf-8 -*-
"""把场景图一键生成接到 drama_desktop/app.py（对齐定妆照）。

幂等：已打过补丁则跳过对应块。不改工作流 JSON。
"""
from __future__ import annotations

import os
import re
import shutil
import time

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
# When copied into drama_desktop, __file__ dir IS drama_desktop
if not os.path.isfile(APP):
    APP = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\app.py"

MARKER = "SCENESHEET_SUBDIR"


def backup(path: str) -> str:
    ts = time.strftime("%Y%m%d-%H%M%S")
    bak = path + ".bak-before-scenesheet-%s" % ts
    shutil.copy2(path, bak)
    return bak


def ensure_import(src: str) -> str:
    if re.search(r"(?m)^import scenesheet\s*$", src):
        return src
    # after `import charsheet`
    if "import charsheet" in src:
        return src.replace("import charsheet", "import charsheet\nimport scenesheet", 1)
    raise SystemExit("找不到 import charsheet，无法插入 import scenesheet")


def ensure_default_settings(src: str) -> str:
    if '"scenes":' in src.split("DEFAULT_SETTINGS", 1)[1][:800]:
        return src
    # Insert after characters line inside DEFAULT_SETTINGS
    pat = r'("characters": "",\n)'
    repl = r'\1    "scenes": "",\n'
    out, n = re.subn(pat, repl, src, count=1)
    if n != 1:
        raise SystemExit("DEFAULT_SETTINGS 插入 scenes 失败")
    return out


def ensure_allow_empty(src: str) -> str:
    if '"scenes"' in src[src.find("ALLOW_EMPTY"):src.find("ALLOW_EMPTY") + 400]:
        return src
    out, n = re.subn(
        r'ALLOW_EMPTY = \{"characters",',
        'ALLOW_EMPTY = {"characters", "scenes",',
        src,
        count=1,
    )
    if n != 1:
        raise SystemExit("ALLOW_EMPTY 插入 scenes 失败")
    return out


def ensure_params_map(src: str) -> str:
    # optional: map scenes like characters (not a workflow role, but keep collect happy)
    chunk = src[src.find("mp = {"):src.find("mp = {") + 600]
    if '"scenes": "scenes"' in chunk:
        return src
    out, n = re.subn(
        r'("characters": "characters",\n)',
        r'\1            "scenes": "scenes",\n',
        src,
        count=1,
    )
    if n != 1:
        raise SystemExit("params_to_values 插入 scenes 失败")
    return out


API_ROUTE = '''\
            if p == "/api/scenes/sheets":
                # 按「场景设定」生成场景图（对齐 /api/characters/sheets）。
                return self._json(self.app.generate_scene_sheets(
                    scenes=body.get("scenes") or "",
                    names=body.get("names") or None,
                    overwrite=bool(body.get("overwrite"))))
'''


def ensure_api_route(src: str) -> str:
    if "/api/scenes/sheets" in src:
        return src
    anchor = '            if p == "/api/characters/sheets":'
    i = src.find(anchor)
    if i < 0:
        raise SystemExit("找不到 characters/sheets 路由")
    # insert AFTER the whole characters/sheets block (ends before next if p ==)
    j = src.find('            if p == "/api/ref/upload":', i)
    if j < 0:
        raise SystemExit("找不到 /api/ref/upload 锚点")
    return src[:j] + API_ROUTE + src[j:]


IMPL = r'''
#: 场景图落盘子目录 —— 必须与上传/素材库/取镜一致：refs/scene/
SCENESHEET_SUBDIR = os.path.join("refs", "scene")


def _gen_scene_sheets(self, scenes="", names=None, overwrite=False):
    """按「场景设定」生成场景图，落盘到 refs/scene/。

    复用定妆照的 `_gen_sheet_via_comfy`（临时 1 行分镜表 + detach + 强制 csv +
    prune zone2），不改工作流 JSON。
    """
    params = dict(self.settings or {})
    items_src = scenesheet.parse_scenes(scenes or params.get("scenes"))
    if not items_src:
        return {"ok": False,
                "error": "没有解析出场景。场景设定要写成「场景名：环境描述」，每行一个。"}
    if names:
        want = {str(x).strip() for x in names if str(x).strip()}
        items_src = [c for c in items_src if c["name"] in want]
        if not items_src:
            return {"ok": False, "error": "指定的场景名在场景设定里找不到：%s"
                                           % "、".join(sorted(want))}

    genre, hint = _characters_genre_hint(
        params.get("genre"), params.get("custom_genre"))
    style = str(params.get("style") or "").strip()
    ep = self.episode_dir(params)
    out_dir = os.path.join(ep, SCENESHEET_SUBDIR)
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as e:
        return {"ok": False, "error": "场景图目录建不出来：%s" % e}

    rows = scenesheet.sheet_rows(items_src, style=style, hint=hint)
    items, errors = [], []
    for row in rows:
        name = row["_name"]
        dst = os.path.join(out_dir, scenesheet.safe_filename(name) + ".png")
        if os.path.isfile(dst) and not overwrite:
            items.append({"name": name, "path": dst, "skipped": True,
                          "url": self.artifact_url(dst)})
            continue
        pos = row["画面提示词"]
        try:
            ch, _why = img_channel(params)
            pos_use = pos
            if ch in ("local", "remote") and _has_cjk(pos):
                pos_use = _translate_for_sd(pos, params) or pos
            if ch == "direct":
                raw = _gen_one_image(params, pos_use,
                                     params.get("img_aspect"))
            else:
                raw = self._gen_sheet_via_comfy(params, pos_use, name, ch)
            dst = _save_image_bytes(raw, os.path.splitext(dst)[0])
            items.append({"name": name, "path": dst, "skipped": False,
                          "url": self.artifact_url(dst)})
        except Exception as e:
            errors.append({"name": name, "error": str(e)[:400]})

    return {"ok": bool(items), "items": items, "errors": errors,
            "dir": out_dir, "genre": genre}


def generate_scene_sheets(self, scenes="", names=None, overwrite=False):
    """`/api/scenes/sheets` 入口 —— names 归一化同定妆照。"""
    nm = names
    if isinstance(nm, str):
        nm = [x.strip() for x in re.split(r"[,，、;；\n]+", nm) if x.strip()]
    elif isinstance(nm, (list, tuple)):
        nm = [str(x).strip() for x in nm if str(x).strip()]
    else:
        nm = None
    try:
        return _gen_scene_sheets(self, scenes=scenes or "",
                                 names=nm or None,
                                 overwrite=bool(overwrite))
    except Exception as e:
        return {"ok": False, "error": "场景图生成失败：%s" % str(e)[:300],
                "items": [], "errors": [{"name": "", "error": str(e)[:300]}]}

'''


def ensure_impl(src: str) -> str:
    if MARKER in src and "def generate_scene_sheets" in src:
        return src
    # Insert before generate_character_sheets function definition at module level
    anchor = "\ndef generate_character_sheets(self, characters=\"\", names=None, overwrite=False):"
    i = src.find(anchor)
    if i < 0:
        # try already-bound style
        raise SystemExit("找不到 generate_character_sheets 定义锚点")
    return src[:i] + "\n" + IMPL + src[i:]


def ensure_binding(src: str) -> str:
    if "App.generate_scene_sheets" in src:
        return src
    out, n = re.subn(
        r"(App\.generate_character_sheets = generate_character_sheets\n)",
        r"\1App.generate_scene_sheets = generate_scene_sheets\n",
        src,
        count=1,
    )
    if n != 1:
        raise SystemExit("App.generate_scene_sheets 绑定失败")
    return out


def main():
    if not os.path.isfile(APP):
        raise SystemExit("app.py 不存在: %s" % APP)
    src = open(APP, "r", encoding="utf-8").read()
    if MARKER in src and "/api/scenes/sheets" in src and "App.generate_scene_sheets" in src:
        print("ALREADY_PATCHED", APP)
        return
    bak = backup(APP)
    print("BACKUP", bak)
    src = ensure_import(src)
    src = ensure_default_settings(src)
    src = ensure_allow_empty(src)
    src = ensure_params_map(src)
    src = ensure_api_route(src)
    src = ensure_impl(src)
    src = ensure_binding(src)
    open(APP, "w", encoding="utf-8", newline="\n").write(src)
    print("OK patched", APP)
    # sanity
    for needle in ("import scenesheet", '"scenes": ""', "/api/scenes/sheets",
                   "SCENESHEET_SUBDIR", "generate_scene_sheets",
                   "App.generate_scene_sheets"):
        if needle not in open(APP, encoding="utf-8").read():
            raise SystemExit("sanity fail missing: " + needle)
    print("SANITY_OK")


if __name__ == "__main__":
    main()
