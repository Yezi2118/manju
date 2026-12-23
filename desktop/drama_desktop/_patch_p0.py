# -*- coding: utf-8 -*-
"""Apply P0 patches to app.py and nodes.py."""
from __future__ import annotations
import os

APP = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\app.py"
NODES = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\custom_nodes\comfyui_drama_pipeline\nodes.py"

app = open(APP, encoding="utf-8").read()
nodes = open(NODES, encoding="utf-8").read()

# 1) import
if "import refbind" not in app:
    app = app.replace("import scenesheet\n", "import scenesheet\nimport refbind\n", 1)
    print("OK import refbind")
else:
    print("SKIP import")

# 2) methods before _run_stage
MARKER = "    def _run_stage(self, stage, shot, title):"
if "def sync_refs_to_remote" not in app:
    insert = r'''
    def auto_bind_shot_refs(self, params=None, overwrite=False):
        """出场角色/场景 → 自动写入 shots_meta.ref_image / ref_scene（P0-1）。"""
        params = params or self.settings
        try:
            local = self._load_settings()
        except Exception:
            local = dict(self.settings or {})
        lp = dict(params or {})
        lp["root"] = local.get("root") or self.settings.get("root") or DEFAULT_OUT_ROOT
        lp["drama_name"] = (lp.get("drama_name") or local.get("drama_name")
                            or self.settings.get("drama_name"))
        csvp = self.csv_path(lp)
        ep = self.episode_dir(lp)
        stats = refbind.auto_bind_refs(
            csvp, ep,
            characters_text=lp.get("characters") or local.get("characters") or "",
            scenes_text=lp.get("scenes") or local.get("scenes") or "",
            overwrite=bool(overwrite),
        )
        self._log(
            "自动绑定参考：定妆 %d/%d｜场景 %d/%d｜资产 character=%s scene=%s%s"
            % (stats.get("bound_char") or 0, stats.get("shots") or 0,
               stats.get("bound_scene") or 0, stats.get("shots") or 0,
               "、".join(stats.get("char_files") or []) or "无",
               "、".join(stats.get("scene_files") or []) or "无",
               "（已写 meta）" if stats.get("changed") else "（无变更）"),
            "ok" if (stats.get("bound_char") or stats.get("bound_scene")) else "info")
        return stats

    def assert_zone2_refs(self, params=None, shot=None):
        """有资产时禁止空参考槽跑 zone2（P0-2）。"""
        params = params or self.settings
        try:
            local = self._load_settings()
        except Exception:
            local = dict(self.settings or {})
        lp = dict(params or {})
        lp["root"] = local.get("root") or self.settings.get("root") or DEFAULT_OUT_ROOT
        lp["drama_name"] = (lp.get("drama_name") or local.get("drama_name")
                            or self.settings.get("drama_name"))
        try:
            return refbind.zone2_ref_gate(self.csv_path(lp), self.episode_dir(lp), shot=shot)
        except refbind.RefGateError as e:
            raise WorkflowError(str(e))

    def sync_refs_to_remote(self, params, shot=None, timeout=180):
        """把本镜/本集参考图推到远端 output/.../refs/... 并 /view 校验（P0-3）。"""
        try:
            local = self._load_settings()
        except Exception:
            local = dict(self.settings or {})
        lp = dict(params or {})
        lp["root"] = local.get("root") or self.settings.get("root") or DEFAULT_OUT_ROOT
        lp["drama_name"] = (lp.get("drama_name") or local.get("drama_name")
                            or self.settings.get("drama_name"))
        csvp = self.csv_path(lp)
        ep = self.episode_dir(lp)
        paths = refbind.collect_ref_local_paths(csvp, ep, shot=shot)
        if not paths:
            self._log("[remote] 本镜无需同步参考图", "info")
            return {"ok": True, "uploaded": 0, "paths": []}
        base = str(lp.get("comfy_url") or local.get("comfy_url")
                   or self.settings.get("comfy_url") or "").rstrip("/")
        if not base.startswith("http"):
            raise WorkflowError("remote 参考同步失败：comfy_url 无效")
        uploaded = []
        for local_path in paths:
            rel = os.path.relpath(local_path, lp["root"]).replace("\\", "/")
            parts = rel.split("/")
            if len(parts) < 2:
                self._log("[remote] 跳过无法映射的参考：%s" % local_path, "warn")
                continue
            name = parts[-1]
            sub = "/".join(parts[:-1])
            remote_root = self.remote_output_root(lp)
            marker = "/output/"
            i = remote_root.find(marker)
            out_tail = remote_root[i + len(marker):].rstrip("/") if i >= 0 else "漫剧"
            subfolder = ("%s/%s" % (out_tail, sub)).replace("//", "/")
            try:
                with open(local_path, "rb") as f:
                    data = f.read()
                if not data or len(data) < 32:
                    raise RuntimeError("本地参考图过小/空")
                boundary = "----drama" + uuid.uuid4().hex
                body = []
                for k, v in (("type", "output"), ("subfolder", subfolder),
                             ("overwrite", "true")):
                    body.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                                 % (boundary, k, v)).encode("utf-8"))
                ctype = "image/png"
                low = name.lower()
                if low.endswith((".jpg", ".jpeg")):
                    ctype = "image/jpeg"
                elif low.endswith(".webp"):
                    ctype = "image/webp"
                body.append(("--%s\r\nContent-Disposition: form-data; name=\"image\"; "
                             "filename=\"%s\"\r\nContent-Type: %s\r\n\r\n"
                             % (boundary, name, ctype)).encode("utf-8"))
                body.append(data)
                body.append(("\r\n--%s--\r\n" % boundary).encode("utf-8"))
                url = "%s/upload/image" % base
                req = urllib.request.Request(url, data=b"".join(body), headers={
                    "Content-Type": "multipart/form-data; boundary=%s" % boundary,
                    "User-Agent": "drama/1.0",
                }, method="POST")
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(req, timeout=timeout) as r:
                    r.read()
                q = urllib.parse.urlencode({
                    "filename": name, "subfolder": subfolder, "type": "output",
                })
                vurl = "%s/view?%s" % (base, q)
                with opener.open(vurl, timeout=60) as vr:
                    head = vr.read(64)
                if not head or len(head) < 16:
                    raise RuntimeError("上传后 /view 校验失败（空）")
                uploaded.append("%s/%s" % (subfolder, name))
                self._log("[remote] 参考已同步 output/%s/%s" % (subfolder, name), "ok")
            except Exception as e:
                raise WorkflowError(
                    "remote 参考图同步失败：%s → output/%s/%s（%s）。"
                    "禁止带着空/本机路径参考假成功跑 zone2。"
                    % (os.path.basename(local_path), subfolder, name, str(e)[:160]))
        return {"ok": True, "uploaded": len(uploaded), "paths": uploaded}

'''
    if MARKER not in app:
        raise SystemExit("marker _run_stage missing")
    app = app.replace(MARKER, insert + MARKER, 1)
    print("OK methods inserted")
else:
    print("SKIP methods")

# 3) zone2 hook before REF_KINDS loop
needle = "        for meta_key, _sub, role_key in self.REF_KINDS:"
idx = app.find(needle)
if idx < 0:
    raise SystemExit("REF_KINDS loop missing")
if "auto_bind_shot_refs" in app[max(0, idx - 400):idx]:
    print("SKIP zone2 hook")
else:
    # rewind to start of preceding comment line(s)
    block_start = app.rfind("\n        #", 0, idx)
    if block_start < 0:
        block_start = idx
    else:
        block_start += 1
    # find end: next sibling at same indent that's not the for-loop body
    end = -1
    for cand in (
        '\n        # ? 配音阶段',
        '\n        # 配音阶段',
        '\n        if stage.get("key") == "voice":',
        "\n        if stage.get(\"key\") == \"voice\":",
    ):
        j = app.find(cand, idx)
        if j > 0:
            end = j
            break
    if end < 0:
        # fallback: after the for-loop's if spec block
        j = app.find("\n        if shot is not None:", idx)
        # look for voice_fingerprint earlier
        j2 = app.find("voice_fingerprint", idx)
        if j2 > 0:
            end = app.rfind("\n", 0, j2)
        elif j > 0:
            end = j
    if end < 0:
        raise SystemExit("cannot find end of REF_KINDS block")
    new_block = (
        "# P0：zone2 前自动绑参考 + 双槽硬约束；remote 再同步参考图到仙宫云\n"
        "        if stage.get(\"key\") == \"zone2\":\n"
        "            self.auto_bind_shot_refs(params, overwrite=False)\n"
        "            self.assert_zone2_refs(params, shot=shot)\n"
        "            if use_remote:\n"
        "                self.sync_refs_to_remote(params, shot=shot)\n"
        "        # 逐镜参考图：整段都在用同一份映射（取镜节点按 index 自己挑），\n"
        "        #    所以无论单镜还是整集循环，都在这里统一注入一次。\n"
        "        #    两路都注入：定妆照 → ref_pick，场景图 → ref_pick_scene。\n"
        "        for meta_key, _sub, role_key in self.REF_KINDS:\n"
        "            spec = self.ref_pick_spec(params, kind=meta_key)\n"
        "            if spec:\n"
        "                params[role_key] = spec\n"
    )
    app = app[:block_start] + new_block + app[end:]
    print("OK zone2 hook")

# 4) i2v remote also sync refs (best-effort)
needle2 = (
    "            if use_remote:\n"
    "                self.sync_csv_to_remote(params)\n"
    "            self.detach_zone1_dependency(prompt, params)"
)
if app.count("sync_refs_to_remote(params, shot=shot)") >= 2:
    print("SKIP i2v sync (already dual)")
elif needle2 in app:
    app = app.replace(
        needle2,
        "            if use_remote:\n"
        "                self.sync_csv_to_remote(params)\n"
        "                if stage.get(\"key\") == \"i2v\":\n"
        "                    try:\n"
        "                        self.sync_refs_to_remote(params, shot=shot)\n"
        "                    except WorkflowError as _e:\n"
        "                        self._log(str(_e)[:200], \"warn\")\n"
        "            self.detach_zone1_dependency(prompt, params)",
        1,
    )
    print("OK i2v ref sync")
else:
    print("WARN i2v sync needle missing")

# 5) API route
route_old = (
    '            if p == "/api/ref/list":\n'
    "                return self._json(self.app.handle_ref_list())"
)
route_new = (
    '            if p == "/api/ref/list":\n'
    "                return self._json(self.app.handle_ref_list())\n"
    '            if p == "/api/refs/autobind":\n'
    "                body = self._read_json() if self.command == \"POST\" else {}\n"
    "                return self._json(self.app.handle_refs_autobind(body or {}))"
)
if "/api/refs/autobind" in app:
    print("SKIP route")
elif route_old in app:
    app = app.replace(route_old, route_new, 1)
    print("OK route")
else:
    print("WARN route old missing")

# 6) handler
if "def _handle_refs_autobind" not in app:
    handler = '''

def _handle_refs_autobind(self, body):
    """P0-1：出场角色/场景自动写入 shots_meta.ref_image / ref_scene。"""
    overwrite = bool((body or {}).get("overwrite"))
    params = dict(self.settings)
    params.update((body or {}).get("params") or {})
    for k in ("characters", "scenes", "drama_name", "root"):
        if (body or {}).get(k) not in (None, ""):
            params[k] = body[k]
    stats = self.auto_bind_shot_refs(params, overwrite=overwrite)
    gate = {"ok": True}
    try:
        gate = self.assert_zone2_refs(params, shot=(body or {}).get("shot"))
    except WorkflowError as e:
        gate = {"ok": False, "error": str(e)}
    return {"ok": True, "bind": stats, "gate": gate}

'''
    app = app.replace("def _handle_ref_list(self):", handler + "def _handle_ref_list(self):", 1)
    app = app.replace(
        "App.handle_ref_list = _handle_ref_list",
        "App.handle_ref_list = _handle_ref_list\nApp.handle_refs_autobind = _handle_refs_autobind",
        1,
    )
    print("OK handler")
else:
    print("SKIP handler")

# 7) i2v clips magic strengthen
old_got = (
    "        if got:\n"
    '            self._log("已从云服务器回传 %d 个产物到本机" % got, "ok")\n'
    "        elif outs:"
)
new_got = (
    "        if got:\n"
    '            self._log("已从云服务器回传 %d 个产物到本机" % got, "ok")\n'
    "            # P0-5 i2v 真校验：必须有 clips/ 有效视频\n"
    "            if stage_key == \"i2v\" and shot is not None:\n"
    "                ok_clip = False\n"
    "                for pth in got_paths:\n"
    "                    if not (os.path.dirname(pth).replace(\"\\\\\", \"/\").endswith(\"/clips\")\n"
    "                            or os.path.basename(os.path.dirname(pth)) == \"clips\"):\n"
    "                        continue\n"
    "                    try:\n"
    "                        if os.path.getsize(pth) < 1024:\n"
    "                            continue\n"
    "                        with open(pth, \"rb\") as fh:\n"
    "                            head = fh.read(64)\n"
    "                        if b\"ftyp\" in head:\n"
    "                            ok_clip = True\n"
    "                            break\n"
    "                    except OSError:\n"
    "                        pass\n"
    "                if not ok_clip:\n"
    "                    raise WorkflowError(\n"
    "                        \"remote i2v 回传假成功已拦截：本机 clips/ 无有效视频（镜%s）\"\n"
    "                        % shot)\n"
    "        elif outs:"
)
if "P0-5 i2v 真校验" in app:
    print("SKIP p0-5")
elif old_got in app:
    app = app.replace(old_got, new_got, 1)
    print("OK p0-5")
else:
    print("WARN p0-5 needle missing")

open(APP, "w", encoding="utf-8").write(app)
print("app.py bytes", len(app.encode("utf-8")))

# ===== nodes.py =====
if "def shot_video_for" not in nodes:
    if 'IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")\n' not in nodes:
        raise SystemExit("IMAGE_EXT missing")
    nodes = nodes.replace(
        'IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")\n',
        'IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")\n'
        'VIDEO_EXT = (".mp4", ".webm", ".mov", ".mkv")\n',
        1,
    )
    helper = '''

def shot_video_for(clips_dir, index, _files=None):
    """找第 index 镜的 clips 视频；没有则返回空串。"""
    files = index_media(clips_dir, VIDEO_EXT, recursive=False) if _files is None else _files
    if not files:
        return ""
    for pat in (f"镜{int(index):03d}.*", f"*{int(index):03d}*.*", f"*{int(index)}.*"):
        for f in files:
            if fnmatch.fnmatch(os.path.basename(f), pat):
                return f
    return ""

'''
    nodes = nodes.replace(
        "def shot_image_for(shots_dir, index, _files=None):",
        helper + "def shot_image_for(shots_dir, index, _files=None):",
        1,
    )
    print("OK shot_video_for")
else:
    print("SKIP shot_video_for")

old_sig = (
    "    def load(self, csv_path, index, style_preset, style, negative, shots_dir, lora, index_offset=0,\n"
    '             ref_image=None, ref_scene=None, consistency_anchor="", camera_override="",\n'
    '             cache_bust="", pos_en="", ref_pick="", ref_pick_scene="", ref_pick_video="",\n'
    "             ref_video=None):"
)
new_sig = (
    "    def load(self, csv_path, index, style_preset, style, negative, shots_dir, lora, index_offset=0,\n"
    '             ref_image=None, ref_scene=None, consistency_anchor="", camera_override="",\n'
    '             cache_bust="", pos_en="", ref_pick="", ref_pick_scene="", ref_pick_video="",\n'
    '             ref_video=None, characters=""):'
)
# locate DramaStoryboardLoad.load only
load_pos = nodes.find("class DramaStoryboardLoad:")
if load_pos < 0:
    raise SystemExit("DramaStoryboardLoad missing")
sub = nodes[load_pos:load_pos + 20000]
if 'characters="")' in sub.split("def load")[1][:400] if "def load" in sub else "":
    print("SKIP load sig")
elif old_sig in nodes:
    # replace only first occurrence after class
    pre, post = nodes[:load_pos], nodes[load_pos:]
    if old_sig not in post:
        print("WARN load sig not in class body")
    else:
        post = post.replace(old_sig, new_sig, 1)
        nodes = pre + post
        print("OK load sig")
else:
    print("WARN load sig exact miss")

inject_anchor = (
    '        bits = [b for b in (style.strip(), pos_use, anchor, lora.strip()) if b]\n'
    '        positive = ", ".join(bits)'
)
inject_new = (
    "        # P0-4：激活角色外观注入 positive（原 _who_appearance 接到取镜 load）\n"
    '        who = ""\n'
    "        try:\n"
    "            cast = DramaScriptToStoryboard._parse_characters(characters)\n"
    "            if cast:\n"
    '                names = DramaScriptToStoryboard._split_people(row.get("关键人物", ""))\n'
    "                if not names:\n"
    "                    names = DramaScriptToStoryboard._split_people(\n"
    '                        "、".join(row.get("people") or []))\n'
    "                if not names:\n"
    "                    names = [n for n in cast if n and n in pos]\n"
    "                bits_who = []\n"
    "                for n in names:\n"
    "                    desc = cast.get(n)\n"
    "                    if desc:\n"
    '                        bits_who.append("%s（%s）" % (n, desc))\n'
    '                who = "；".join(bits_who)\n'
    "        except Exception:\n"
    '            who = ""\n'
    '        bits = [b for b in (style.strip(), pos_use, who, anchor, lora.strip()) if b]\n'
    '        positive = ", ".join(bits)'
)
if "P0-4：激活角色外观注入" in nodes:
    print("SKIP appearance")
elif inject_anchor in nodes:
    # only in DramaStoryboardLoad.load — first occurrence after class is fine (load is first)
    pre, post = nodes[:load_pos], nodes[load_pos:]
    if inject_anchor not in post:
        print("WARN inject anchor not in class")
    else:
        post = post.replace(inject_anchor, inject_new, 1)
        nodes = pre + post
        print("OK appearance")
else:
    print("WARN inject anchor missing")

old_plan = (
    "        voice_files = index_media(voices_dir, VOICE_EXT, recursive=False)\n"
    "        img_files = index_media(shots_dir, IMAGE_EXT, recursive=True)\n"
    "\n"
    "        plan, segs, auds, total, missing = [], [], [], 0.0, []\n"
    "        for i, row in enumerate(rows, 1):\n"
    "            dur, audio = shot_seconds(row, voices_dir, i, pad, DEFAULT_CPS, ff, voice_files)\n"
    "            img = shot_image_for(shots_dir, i, img_files)\n"
    "            total += dur\n"
    "            if not img:\n"
    "                missing.append(i)\n"
    "            seg = str(work / f\"v{i:03d}.mp4\")\n"
    "            cmd = [ff, \"-y\"]\n"
    "            if img:\n"
    "                cmd += [\"-loop\", \"1\", \"-i\", img, \"-t\", f\"{dur:.3f}\",\n"
    "                        \"-vf\", DramaComposeEpisode._vf(camera, i, w, h, int(fps)),\n"
    "                        \"-r\", str(int(fps)), *COMPOSE_VCODEC, seg]\n"
    "            else:\n"
    "                cmd += [\"-f\", \"lavfi\", \"-i\", f\"color=c=black:s={w}x{h}:r={int(fps)}\",\n"
    "                        \"-t\", f\"{dur:.3f}\", *COMPOSE_VCODEC, seg]\n"
    "            plan.append(cmd)\n"
    "            segs.append(seg)"
)
new_plan = (
    "        voice_files = index_media(voices_dir, VOICE_EXT, recursive=False)\n"
    "        img_files = index_media(shots_dir, IMAGE_EXT, recursive=True)\n"
    "        # P0-6：优先吃 clips/ 真视频，无则 Ken Burns 回退静图\n"
    "        clips_dir = str(Path(shots_dir).parent / \"clips\") if shots_dir else \"\"\n"
    "        clip_files = index_media(clips_dir, VIDEO_EXT, recursive=False) if clips_dir else []\n"
    "\n"
    "        plan, segs, auds, total, missing = [], [], [], 0.0, []\n"
    "        for i, row in enumerate(rows, 1):\n"
    "            dur, audio = shot_seconds(row, voices_dir, i, pad, DEFAULT_CPS, ff, voice_files)\n"
    "            clip = shot_video_for(clips_dir, i, clip_files) if clip_files else \"\"\n"
    "            img = shot_image_for(shots_dir, i, img_files)\n"
    "            total += dur\n"
    "            if not clip and not img:\n"
    "                missing.append(i)\n"
    "            seg = str(work / f\"v{i:03d}.mp4\")\n"
    "            cmd = [ff, \"-y\"]\n"
    "            if clip:\n"
    "                cmd += [\"-i\", clip, \"-t\", f\"{dur:.3f}\",\n"
    "                        \"-vf\", f\"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={int(fps)}\",\n"
    "                        \"-r\", str(int(fps)), *COMPOSE_VCODEC, seg]\n"
    "            elif img:\n"
    "                cmd += [\"-loop\", \"1\", \"-i\", img, \"-t\", f\"{dur:.3f}\",\n"
    "                        \"-vf\", DramaComposeEpisode._vf(camera, i, w, h, int(fps)),\n"
    "                        \"-r\", str(int(fps)), *COMPOSE_VCODEC, seg]\n"
    "            else:\n"
    "                cmd += [\"-f\", \"lavfi\", \"-i\", f\"color=c=black:s={w}x{h}:r={int(fps)}\",\n"
    "                        \"-t\", f\"{dur:.3f}\", *COMPOSE_VCODEC, seg]\n"
    "            plan.append(cmd)\n"
    "            segs.append(seg)"
)
if "P0-6：优先吃 clips" in nodes:
    print("SKIP compose")
elif old_plan in nodes:
    nodes = nodes.replace(old_plan, new_plan, 1)
    print("OK compose clips")
else:
    print("WARN compose needle missing")

open(NODES, "w", encoding="utf-8").write(nodes)
print("nodes.py bytes", len(nodes.encode("utf-8")))
print("ALL DONE")
