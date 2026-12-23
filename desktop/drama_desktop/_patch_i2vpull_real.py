# -*- coding: utf-8 -*-
"""Fix i2v remote auto-pull fake success against LIVE drama_desktop app.py/comfy.py."""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DESK = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
APP = DESK / "app.py"
COMFY = DESK / "comfy.py"

app = APP.read_text(encoding="utf-8")
comfy = COMFY.read_text(encoding="utf-8")


def once(t, old, new, lab):
    if old not in t:
        raise SystemExit("MISS " + lab + " :: " + repr(old[:120]))
    n = t.count(old)
    if n != 1:
        raise SystemExit("MULTI " + lab + " count=" + str(n))
    print("OK", lab)
    return t.replace(old, new, 1)


# ---------------------------------------------------------------------------
# 1) _download_from_comfy: always bypass proxy; verify on-disk bytes + magic
# ---------------------------------------------------------------------------
old_dl = '''    def _download_from_comfy(self, base, f, target):
        """按 ComfyUI `/view` 约定下载单个产物。成功返回 True。"""
        try:
            q = urllib.parse.urlencode({
                "filename": f.get("filename") or "",
                "subfolder": f.get("subfolder") or "",
                "type": f.get("type") or "output",
            })
            url = "%s/view?%s" % (base.rstrip("/"), q)
            opener = _build_opener(url)
            with opener.open(url, timeout=180) as r:
                data = r.read()
            if not data:
                return False
            # 先写临时文件再替换，避免半截文件被下游读到
            tmp = target + ".part"
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, target)
            return True
        except Exception as e:
            self._log("回传失败 %s：%s" % (f.get("filename"), str(e)[:120]), "warn")
            return False
'''

new_dl = '''    def _download_from_comfy(self, base, f, target):
        """按 ComfyUI `/view` 约定下载单个产物。成功返回 True。

        ⚠️ remote 假成功修复：
        1) 永远绕过系统代理（Clash 等）直接打 Comfy `/view`；
           走代理时偶发拿到非媒体正文还写盘，日志却报「已回传」。
        2) 写盘后必须 `isfile + 最小字节 + 媒体魔数` 校验，失败返回 False。
        3) `f` 兼容 dict 与 [filename, subfolder]（job API 展平形）。
        """
        try:
            if isinstance(f, (list, tuple)):
                filename = str(f[0] if len(f) > 0 else "") or ""
                subfolder = str(f[1] if len(f) > 1 else "") or ""
                ftype = str(f[2] if len(f) > 2 else "output") or "output"
            elif isinstance(f, dict):
                filename = str(f.get("filename") or "")
                subfolder = str(f.get("subfolder") or "")
                ftype = str(f.get("type") or "output")
            else:
                self._log("回传跳过：无法识别的文件描述 %r" % (type(f),), "warn")
                return False
            # abs 路径不能直接塞 /view；只取 basename，subfolder 另传
            if ftype == "abs" or ("/" in filename.replace("\\\\", "/").lstrip("./") and not subfolder):
                norm = filename.replace("\\\\", "/")
                filename = os.path.basename(norm)
                # 尝试从绝对路径里抽出 output/ 之后作为 subfolder
                low = norm.lower()
                marker = "/output/"
                i = low.rfind(marker)
                if i >= 0:
                    rel = norm[i + len(marker):]
                    parts = rel.split("/")
                    if len(parts) >= 2:
                        subfolder = "/".join(parts[:-1])
                        filename = parts[-1]
                ftype = "output"
            if not filename:
                return False
            q = urllib.parse.urlencode({
                "filename": filename,
                "subfolder": subfolder,
                "type": ftype or "output",
            })
            url = "%s/view?%s" % (base.rstrip("/"), q)
            # 强制直连，不走 Clash/系统代理
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url, timeout=180) as r:
                data = r.read()
            if not data or len(data) < 64:
                self._log("回传失败 %s：空/过短 (%s bytes)" % (filename, len(data or b"")), "warn")
                return False
            ext = os.path.splitext(filename)[1].lower()
            head = data[:64]
            if ext in (".mp4", ".webm", ".mov"):
                if b"ftyp" not in head and b"matroska" not in head and head[:4] != b"\\x1a\\x45\\xdf\\xa3":
                    # webm/mkv EBML; mp4 ftyp — 若都不像，仍若体积较大可能是裸流，放行但打日志
                    if len(data) < 1024:
                        self._log("回传失败 %s：不像视频 (magic=%r)" % (filename, head[:12]), "warn")
                        return False
            elif ext in (".png",):
                if not head.startswith(b"\\x89PNG"):
                    self._log("回传失败 %s：不像 PNG" % filename, "warn")
                    return False
            elif ext in (".jpg", ".jpeg"):
                if not head.startswith(b"\\xff\\xd8"):
                    self._log("回传失败 %s：不像 JPEG" % filename, "warn")
                    return False
            parent = os.path.dirname(target)
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp = target + ".part"
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, target)
            if not (os.path.isfile(target) and os.path.getsize(target) >= 64):
                self._log("回传假成功已拦截：落盘后文件无效 %s" % target, "warn")
                return False
            return True
        except Exception as e:
            name = ""
            try:
                if isinstance(f, dict):
                    name = f.get("filename")
                elif isinstance(f, (list, tuple)) and f:
                    name = f[0]
            except Exception:
                name = ""
            self._log("回传失败 %s：%s" % (name, str(e)[:160]), "warn")
            return False
'''

# Fix escaping: in the new_dl string above I used \\x89 etc which in the write
# through this script's triple quotes... This file is written via heredoc 'ENDPATCH'
# so \\x89PNG in the file is \x89PNG - good for the patch script's new_dl string.
# When once() inserts new_dl into app.py, app.py will contain \x89PNG which Python
# reads as the byte in a normal source string... wait, in app.py it's inside a
# method body as b"\x89PNG" - need the source to have backslash-x89.
# In this heredoc-quoted file, `b"\\x89PNG"` becomes `b"\x89PNG"` in the patch .py file.
# When patch runs, new_dl value contains actual bytes for that sequence... 
# Actually in patch file source: b"\x89PNG" as characters: b " \ x 8 9 P N G "
# In a normal Python string "... b\"\\x89PNG\" ..." 
# Looking at my new_dl - it's a ''' string in the patch file containing:
#   if not head.startswith(b"\\x89PNG"):
# Heredoc 'ENDPATCH' means \\ → \, so patch file has: b"\x89PNG"
# When patch executes, '''... b"\x89PNG" ...''' interprets \x89 as one char YES -
# so new_dl would contain a literal UTF-8/weird character inside quotes for app.py
# which would be SYNTAX ERROR / wrong in app.py.

# I'll fix magic checks to use bytes literals constructed without hex escapes in the inserted code.
new_dl = '''    def _download_from_comfy(self, base, f, target):
        """按 ComfyUI `/view` 约定下载单个产物。成功返回 True。

        ⚠️ remote 假成功修复：
        1) 永远绕过系统代理直接打 Comfy `/view`；
        2) 写盘后必须 isfile + 最小字节 + 粗魔数校验；
        3) `f` 兼容 dict 与 [filename, subfolder]。
        """
        try:
            if isinstance(f, (list, tuple)):
                filename = str(f[0] if len(f) > 0 else "") or ""
                subfolder = str(f[1] if len(f) > 1 else "") or ""
                ftype = str(f[2] if len(f) > 2 else "output") or "output"
            elif isinstance(f, dict):
                filename = str(f.get("filename") or "")
                subfolder = str(f.get("subfolder") or "")
                ftype = str(f.get("type") or "output")
            else:
                self._log("回传跳过：无法识别的文件描述 %r" % (type(f),), "warn")
                return False
            if ftype == "abs" or ("/" in filename.replace("\\\\", "/") and not subfolder):
                norm = filename.replace("\\\\", "/")
                filename = os.path.basename(norm)
                low = norm.lower()
                marker = "/output/"
                i = low.rfind(marker)
                if i >= 0:
                    rel = norm[i + len(marker):]
                    parts = rel.split("/")
                    if len(parts) >= 2:
                        subfolder = "/".join(parts[:-1])
                        filename = parts[-1]
                ftype = "output"
            if not filename:
                return False
            q = urllib.parse.urlencode({
                "filename": filename,
                "subfolder": subfolder,
                "type": ftype or "output",
            })
            url = "%s/view?%s" % (base.rstrip("/"), q)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url, timeout=180) as r:
                data = r.read()
            if not data or len(data) < 64:
                self._log("回传失败 %s：空/过短 (%s bytes)" % (filename, len(data or b"")), "warn")
                return False
            ext = os.path.splitext(filename)[1].lower()
            head = data[:64]
            if ext in (".mp4", ".webm", ".mov"):
                if b"ftyp" not in head and len(data) < 1024:
                    self._log("回传失败 %s：不像视频 (magic=%r)" % (filename, head[:12]), "warn")
                    return False
            elif ext == ".png" and data[:4] != bytes([0x89, 0x50, 0x4E, 0x47]):
                self._log("回传失败 %s：不像 PNG" % filename, "warn")
                return False
            elif ext in (".jpg", ".jpeg") and data[:2] != bytes([0xFF, 0xD8]):
                self._log("回传失败 %s：不像 JPEG" % filename, "warn")
                return False
            parent = os.path.dirname(target)
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp = target + ".part"
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, target)
            if not (os.path.isfile(target) and os.path.getsize(target) >= 64):
                self._log("回传假成功已拦截：落盘后文件无效 %s" % target, "warn")
                return False
            return True
        except Exception as e:
            name = ""
            try:
                if isinstance(f, dict):
                    name = f.get("filename")
                elif isinstance(f, (list, tuple)) and f:
                    name = f[0]
            except Exception:
                name = ""
            self._log("回传失败 %s：%s" % (name, str(e)[:160]), "warn")
            return False
'''

app = once(app, old_dl, new_dl, "download harden")


# ---------------------------------------------------------------------------
# 2) _pull_remote_artifacts: history settle; by-ext routing; verify; no fake ok
# ---------------------------------------------------------------------------
old_pull_head = '''    def _pull_remote_artifacts(self, stage, params, shot, runner):
        """把云服务器 ComfyUI 刚生成的产物下载回本机 output 目录。

        ⚠️ 为什么必须有：remote 通道下 ComfyUI 在另一台机器，
           产物写在**远端磁盘**。而本机读分镜产物是扫
           `output/<剧名>/shots/镜NNN.*` —— 不拉回来就永远看不到，
           表现为「任务显示全部完成、远端也确实出图了，但画面不更新」。

        只处理图片与视频（音频/字幕都是本机节点产出，不需要拉）。
        失败不抛异常：拉取失败不该把「已经成功出图」的任务判成失败，
        但要在日志里明确说出来，否则又变成静默问题。
        """
        try:
            snap = runner.snapshot()
            outs = snap.get("outputs") or []
        except Exception:
            outs = []
        if not outs:
'''

new_pull_head = '''    def _pull_remote_artifacts(self, stage, params, shot, runner):
        """把云服务器 ComfyUI 刚生成的产物下载回本机 output 目录。

        ⚠️ 为什么必须有：remote 通道下 ComfyUI 在另一台机器，
           产物写在**远端磁盘**。而本机读分镜产物是扫
           `output/<剧名>/shots/镜NNN.*` —— 不拉回来就永远看不到。

        ⚠️ remote 假成功修复：
        - WS `execution_success` 可能先于 history，snapshot.outputs 短暂为空；
          这里主动多等几拍并补拉 `/history`。
        - 图片进 shots、视频进 clips（按扩展名），避免 i2v 顺带出图写错目录。
        - 每条下载必须本机 isfile 才计数；计为 0 时对 i2v/zone2 抛错，禁止假成功。
        """
        outs = []
        try:
            # 等 runner 线程把 history 补收集完（最多 ~3s）
            th = getattr(runner, "thread", None)
            if th is not None and th.is_alive():
                th.join(timeout=3.0)
            for _ in range(12):
                snap = runner.snapshot()
                outs = snap.get("outputs") or []
                if outs:
                    break
                time.sleep(0.25)
            # 仍空：直接打 history
            if not outs:
                pid = getattr(runner, "prompt_id", None) or (snap.get("prompt_id") if isinstance(snap, dict) else None)
                if pid:
                    try:
                        client = getattr(runner, "client", None)
                        h = client.history(pid) if client is not None else None
                        if h and hasattr(runner, "_collect_output"):
                            for nid, node_out in (h.get("outputs") or {}).items():
                                runner._collect_output(nid, node_out)
                            outs = (runner.snapshot().get("outputs") or [])
                            if outs:
                                self._log("[remote] history 补全 outputs=%d" % len(outs), "info")
                    except Exception as e:
                        self._log("[remote] history 补拉失败：%s" % str(e)[:120], "warn")
        except Exception:
            outs = []
        if not outs:
'''

app = once(app, old_pull_head, new_pull_head, "pull settle head")

old_loop = '''        ep = self.episode_dir(None)
        sub_map = {"zone2": "shots", "i2v": "clips", "zone0": "characters"}
        subdir = sub_map.get(stage.get("key") or "", "shots")
        dest_dir = os.path.join(ep, subdir)
        os.makedirs(dest_dir, exist_ok=True)

        got = 0
        for o in outs:
            for f in (o.get("files") or []):
                fn = str(f.get("filename") or "")
                if not fn:
                    continue
                ext = os.path.splitext(fn)[1].lower()
                if ext not in (".png", ".jpg", ".jpeg", ".webp", ".mp4", ".webm", ".mov"):
                    continue
                # ⭐ 统一改成本机约定名：镜NNN.<ext>（远端常见 shot_001_00001_.png）
                target = os.path.join(dest_dir, self._local_artifact_name(fn, ext, shot))
                if self._download_from_comfy(base, f, target):
                    got += 1
        if got:
            self._log("已从云服务器回传 %d 个产物到本机" % got, "ok")
        elif outs:
            # 有 outputs 记录却一个都没下下来 —— 这才是真的回传失败。
            self._log("云服务器已出图，但回传 0 个文件 —— 请检查远端 output 目录权限", "warn")
'''

new_loop = '''        # 强制本机 root（重新读盘，防止内存里 settings 被污染）
        try:
            local_settings = self._load_settings()
        except Exception:
            local_settings = dict(self.settings or {})
        local_params = dict(params or {})
        local_params["root"] = (local_settings.get("root") or self.settings.get("root")
                                or DEFAULT_OUT_ROOT)
        local_params["drama_name"] = (local_params.get("drama_name")
                                      or local_settings.get("drama_name")
                                      or self.settings.get("drama_name"))
        ep = self.episode_dir(local_params)
        stage_key = (stage.get("key") if isinstance(stage, dict) else None) or ""
        default_sub = {"zone2": "shots", "i2v": "clips", "zone0": "characters"}.get(stage_key, "shots")
        got = 0
        got_paths = []
        for o in outs:
            files = o.get("files") if isinstance(o, dict) else None
            if not files:
                continue
            for f in files:
                if isinstance(f, (list, tuple)):
                    fn = str(f[0] if len(f) > 0 else "") or ""
                elif isinstance(f, dict):
                    fn = str(f.get("filename") or "")
                else:
                    continue
                if not fn:
                    continue
                ext = os.path.splitext(fn)[1].lower()
                if ext not in (".png", ".jpg", ".jpeg", ".webp", ".mp4", ".webm", ".mov"):
                    continue
                # 按扩展名分流：视频→clips，图片→shots（i2v 顺带重出图时不污染 clips）
                if ext in (".mp4", ".webm", ".mov"):
                    subdir = "clips"
                elif stage_key == "zone0":
                    subdir = "characters"
                else:
                    subdir = "shots" if ext in (".png", ".jpg", ".jpeg", ".webp") else default_sub
                dest_dir = os.path.join(ep, subdir)
                os.makedirs(dest_dir, exist_ok=True)
                target = os.path.join(dest_dir, self._local_artifact_name(fn, ext, shot))
                # 归一成 Windows 路径，避免混用斜杠导致后续 isfile 误判
                target = os.path.normpath(target)
                if self._download_from_comfy(base, f, target):
                    if os.path.isfile(target) and os.path.getsize(target) >= 64:
                        got += 1
                        got_paths.append(target)
                        self._log("已落盘 %s (%d bytes)" % (target, os.path.getsize(target)), "ok")
                    else:
                        self._log("回传假成功已拦截：%s 不在本机" % target, "warn")
        if got:
            self._log("已从云服务器回传 %d 个产物到本机" % got, "ok")
        elif outs:
            self._log("云服务器已出图，但回传 0 个文件 —— 请检查远端 output / 代理 /view", "warn")
            if stage_key in ("i2v", "zone2"):
                raise WorkflowError(
                    "remote 回传假成功已拦截：远端有产物但本机 %s 未落盘（镜%s）"
                    % (default_sub, shot))
'''

app = once(app, old_loop, new_loop, "pull loop verify")


# ---------------------------------------------------------------------------
# 3) _use_existing_shot_for_i2v: local episode + upload to remote when needed
# ---------------------------------------------------------------------------
old_use = '''        if not shot:
            return False
        ep = self.episode_dir(params)
        sd = os.path.join(ep, "shots")
        src = ""
        try:
            names = sorted(os.listdir(sd))
        except OSError:
            return False
        for f in names:
            base, ext = os.path.splitext(f)
            if ext.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                continue
            # 与 nodes.py:shot_image_for 的匹配规则一致：*NNN*
            if ("%03d" % int(shot)) in base:
                src = os.path.join(sd, f)
                break
        if not src or not os.path.isfile(src):
            return False

        # 复制进 ComfyUI 的 input 目录，用唯一名字避免与用户自己的图撞名
        try:
            import folder_paths
            indir = folder_paths.get_input_directory()
        except Exception:
            indir = os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "ComfyUI", "input")
        os.makedirs(indir, exist_ok=True)
        dst_name = "_drama_i2v_%03d%s" % (int(shot), os.path.splitext(src)[1].lower())
        dst = os.path.join(indir, dst_name)
        try:
            import shutil
            if not (os.path.isfile(dst) and os.path.getsize(dst) == os.path.getsize(src)):
                shutil.copy2(src, dst)
        except OSError:
            return False

        # 找到 Kling 节点（图生视频），把 start_frame 换成 LoadImage
        changed = 0
        for nid, node in (prompt or {}).items():
            ct = str(node.get("class_type") or "")
            if "KlingImage2Video" not in ct and "Kling" not in ct:
                continue
            ins = node.get("inputs")
            if not isinstance(ins, dict) or "start_frame" not in ins:
                continue
            lid = "_i2v_src_%s" % nid
            prompt[lid] = {"class_type": "LoadImage",
                           "inputs": {"image": dst_name}}
            ins["start_frame"] = [lid, 0]
            changed += 1
        return changed > 0
'''

new_use = '''        if not shot:
            return False
        # ⚠️ 必须用本机剧集目录：remote 下 params.root 已是 /root/ComfyUI/...，
        #    本机 listdir 会失败 ⇒ 误判无首帧 ⇒ 远端重新出图。
        try:
            local_settings = self._load_settings()
        except Exception:
            local_settings = dict(self.settings or {})
        local_params = {
            "root": local_settings.get("root") or self.settings.get("root") or DEFAULT_OUT_ROOT,
            "drama_name": (params or {}).get("drama_name")
                          or local_settings.get("drama_name")
                          or self.settings.get("drama_name"),
        }
        ep = self.episode_dir(local_params)
        sd = os.path.join(ep, "shots")
        src = ""
        try:
            names = sorted(os.listdir(sd))
        except OSError:
            return False
        for f in names:
            base, ext = os.path.splitext(f)
            if ext.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                continue
            if ("%03d" % int(shot)) in base:
                src = os.path.join(sd, f)
                break
        if not src or not os.path.isfile(src):
            return False

        dst_name = "_drama_i2v_%03d%s" % (int(shot), os.path.splitext(src)[1].lower())
        use_remote = str((params or {}).get("img_channel")
                         or local_settings.get("img_channel")
                         or "").lower() == "remote"
        if use_remote:
            # 上传到远端 Comfy input，LoadImage 才能读到
            try:
                dst_name = self._upload_input_to_remote(src, dst_name)
            except Exception as e:
                self._log("i2v 首帧上传远端失败：%s" % str(e)[:140], "warn")
                return False
        else:
            try:
                import folder_paths
                indir = folder_paths.get_input_directory()
            except Exception:
                indir = os.path.join(os.path.dirname(os.path.dirname(
                    os.path.abspath(__file__))), "ComfyUI", "input")
            os.makedirs(indir, exist_ok=True)
            dst = os.path.join(indir, dst_name)
            try:
                import shutil
                if not (os.path.isfile(dst) and os.path.getsize(dst) == os.path.getsize(src)):
                    shutil.copy2(src, dst)
            except OSError:
                return False

        # 接线：Kling start_frame 以及常见 LTX/LoadImage 首帧入口
        changed = 0
        for nid, node in (prompt or {}).items():
            ct = str(node.get("class_type") or "")
            ins = node.get("inputs")
            if not isinstance(ins, dict):
                continue
            lid = "_i2v_src_%s" % nid
            if ("KlingImage2Video" in ct or "Kling" in ct) and "start_frame" in ins:
                prompt[lid] = {"class_type": "LoadImage",
                               "inputs": {"image": dst_name}}
                ins["start_frame"] = [lid, 0]
                changed += 1
                continue
            # LTX 链路常见：某个 LoadImage 已被标成 i2v 首帧，或节点名含首帧
            if ct == "LoadImage":
                # 不盲目改所有 LoadImage；只改空/example/占位
                cur = str(ins.get("image") or "")
                if (not cur) or cur.lower() in ("example.png", "example.jpg") or cur.startswith("_drama_i2v_"):
                    ins["image"] = dst_name
                    changed += 1
        return changed > 0
'''

app = once(app, old_use, new_use, "i2v local+upload")


# ---------------------------------------------------------------------------
# 4) upload helper before _download_from_comfy
# ---------------------------------------------------------------------------
if "def _upload_input_to_remote" not in app:
    marker = "    def _download_from_comfy(self, base, f, target):"
    upload = '''    def _upload_input_to_remote(self, local_path, remote_name=None):
        """上传本机图片到远端 ComfyUI input/，返回远端文件名。"""
        p = local_path
        if not os.path.isfile(p):
            raise FileNotFoundError("upload missing: %s" % p)
        name = remote_name or os.path.basename(p)
        base = str((self._load_settings().get("comfy_url")
                    or self.settings.get("comfy_url") or "")).rstrip("/")
        if not base:
            raise RuntimeError("comfy_url empty")
        url = "%s/upload/image" % base
        bound = "DramaDesktopBoundary7MA4YWxkTrZu0gW"
        body = []
        body.append(("--%s\\r\\n" % bound).encode())
        body.append(('Content-Disposition: form-data; name="image"; filename="%s"\\r\\n' % name).encode())
        body.append(b"Content-Type: application/octet-stream\\r\\n\\r\\n")
        with open(p, "rb") as fh:
            body.append(fh.read())
        body.append(b"\\r\\n")
        body.append(("--%s\\r\\n" % bound).encode())
        body.append(b'Content-Disposition: form-data; name="overwrite"\\r\\n\\r\\ntrue\\r\\n')
        body.append(("--%s--\\r\\n" % bound).encode())
        data = b"".join(body)
        req = urllib.request.Request(
            url, data=data,
            headers={"Content-Type": "multipart/form-data; boundary=%s" % bound},
            method="POST")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=180) as resp:
            raw = resp.read()
        try:
            info = json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            info = {}
        out_name = (info.get("name") if isinstance(info, dict) else None) or name
        self._log("[remote] 已上传首帧 %s -> input/%s" % (os.path.basename(p), out_name), "info")
        return str(out_name)

'''
    # Fix \\r\\n in upload: with heredoc ', \\r\\n → \r\n in this file.
    # We need app.py to contain the two-char sequence \r\n in source strings.
    # Construct upload with explicit chr to avoid escape hell.
    upload = (
        "    def _upload_input_to_remote(self, local_path, remote_name=None):\n"
        "        \"\"\"上传本机图片到远端 ComfyUI input/，返回远端文件名。\"\"\"\n"
        "        p = local_path\n"
        "        if not os.path.isfile(p):\n"
        "            raise FileNotFoundError(\"upload missing: %s\" % p)\n"
        "        name = remote_name or os.path.basename(p)\n"
        "        base = str((self._load_settings().get(\"comfy_url\")\n"
        "                    or self.settings.get(\"comfy_url\") or \"\")).rstrip(\"/\")\n"
        "        if not base:\n"
        "            raise RuntimeError(\"comfy_url empty\")\n"
        "        url = \"%s/upload/image\" % base\n"
        "        bound = \"DramaDesktopBoundary7MA4YWxkTrZu0gW\"\n"
        "        crlf = \"\\r\\n\"\n"
        "        body = []\n"
        "        body.append((\"--%s\" + crlf) % bound)\n"
        "        body.append((\"Content-Disposition: form-data; name=\\\"image\\\"; filename=\\\"%s\\\"\" + crlf) % name)\n"
        "        body.append(\"Content-Type: application/octet-stream\" + crlf + crlf)\n"
        "        body_b = [x.encode() if isinstance(x, str) else x for x in body]\n"
        "        with open(p, \"rb\") as fh:\n"
        "            body_b.append(fh.read())\n"
        "        body_b.append(crlf.encode())\n"
        "        body_b.append((\"--%s\" + crlf).encode() % bound)\n"
        "        body_b.append((\"Content-Disposition: form-data; name=\\\"overwrite\\\"\" + crlf + crlf + \"true\" + crlf).encode())\n"
        "        body_b.append((\"--%s--\" + crlf).encode() % bound)\n"
        "        data = b\"\".join(body_b)\n"
        "        req = urllib.request.Request(\n"
        "            url, data=data,\n"
        "            headers={\"Content-Type\": \"multipart/form-data; boundary=%s\" % bound},\n"
        "            method=\"POST\")\n"
        "        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))\n"
        "        with opener.open(req, timeout=180) as resp:\n"
        "            raw = resp.read()\n"
        "        try:\n"
        "            info = json.loads(raw.decode(\"utf-8\", errors=\"replace\"))\n"
        "        except Exception:\n"
        "            info = {}\n"
        "        out_name = (info.get(\"name\") if isinstance(info, dict) else None) or name\n"
        "        self._log(\"[remote] 已上传首帧 %s -> input/%s\" % (os.path.basename(p), out_name), \"info\")\n"
        "        return str(out_name)\n\n"
    )
    if app.count(marker) != 1:
        raise SystemExit("MULTI/MISS download marker for upload insert")
    app = app.replace(marker, upload + marker, 1)
    print("OK upload helper")
else:
    print("SKIP upload helper")


# ---------------------------------------------------------------------------
# 5) comfy.py: on execution_success, collect history BEFORE marking done
# ---------------------------------------------------------------------------
old_succ = '''            elif typ == "execution_success":
                self.state = "done"
                self._log("执行完成", "ok")
'''
new_succ = '''            elif typ == "execution_success":
                # 先补 history 再标 done，避免主线程 pull 时 outputs 仍空
                try:
                    if self.prompt_id:
                        h = self.client.history(self.prompt_id)
                        if h:
                            for nid, node_out in (h.get("outputs") or {}).items():
                                self._collect_output(nid, node_out)
                except Exception:
                    pass
                self.state = "done"
                self._log("执行完成", "ok")
'''
comfy = once(comfy, old_succ, new_succ, "execution_success collect")

# history retry
old_hist = '''    def history(self, prompt_id):
        try:
            st, d = self._request("GET", "/history/%s" % prompt_id,
                                  retries=1, timeout=15)
            return (d or {}).get(prompt_id) if isinstance(d, dict) else None
        except ComfyError:
            return None
'''
new_hist = '''    def history(self, prompt_id):
        last_err = None
        for attempt in range(5):
            try:
                st, d = self._request("GET", "/history/%s" % prompt_id,
                                      retries=1, timeout=20)
                if isinstance(d, dict):
                    entry = d.get(prompt_id) or (d if "outputs" in d else None)
                    if entry:
                        return entry
                last_err = None
            except ComfyError as e:
                last_err = e
            time.sleep(0.25 * (attempt + 1))
        return None
'''
if old_hist in comfy:
    comfy = once(comfy, old_hist, new_hist, "history retry")
else:
    print("SKIP history retry (pattern drifted)")
    i = comfy.find("def history(self, prompt_id)")
    print(comfy[i:i+350])

# ensure time imported
if "import time" not in comfy.split("import urllib")[0]:
    # time likely already imported
    if re_search := True:
        import re as _re
        if not _re.search(r"^import time\b", comfy, _re.M):
            comfy = "import time\n" + comfy
            print("OK add import time")
        else:
            print("time already imported")


APP.write_text(app, encoding="utf-8", newline="\n")
COMFY.write_text(comfy, encoding="utf-8", newline="\n")
print("WROTE", APP)
print("WROTE", COMFY)
