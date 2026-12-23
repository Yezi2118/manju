# -*- coding: utf-8 -*-
import sys, re, py_compile, os
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DESK = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
APP, COMFY = DESK/"app.py", DESK/"comfy.py"
app, comfy = APP.read_text(encoding="utf-8"), COMFY.read_text(encoding="utf-8")

def once(t, a, b, lab):
    if a not in t:
        raise SystemExit("MISS "+lab)
    return t.replace(a, b, 1)

# 1 local_episode_dir
if "def local_episode_dir(" not in app:
    h = (
        "\n    def local_episode_dir(self, params=None):\n"
        "        \"\"\"本机剧集目录：永远用 settings/DEFAULT 的 Windows root。\"\"\"\n"
        "        p = dict(params or {})\n"
        "        root = (self.settings.get(\"root\") or DEFAULT_OUT_ROOT)\n"
        "        root = os.path.abspath(os.path.normpath(str(root)))\n"
        "        name = _safe_dir_name((p.get(\"drama_name\")\n"
        "                               or self.settings.get(\"drama_name\")\n"
        "                               or \"我的漫剧\"))\n"
        "        return os.path.join(root, name)\n\n"
    )
    app = once(app, "\n    def shot_count(self, params):", h+"    def shot_count(self, params):", "lep")
    print("OK local_episode_dir")

# 2 change episode_dir(None) in pull to local_episode_dir + verify
app = once(app,
           "        ep = self.episode_dir(None)\n"
           "        sub_map = {\"zone2\": \"shots\", \"i2v\": \"clips\", \"zone0\": \"characters\"}\n",
           "        ep = self.local_episode_dir(params)\n"
           "        sub_map = {\"zone2\": \"shots\", \"i2v\": \"clips\", \"zone0\": \"characters\"}\n",
           "ep_pull")
print("OK pull uses local_episode_dir")

# 3 download: direct + verify size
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

        直连不走系统代理（与 comfy.py / 手工 /view 一致）。
        写完后必须本机文件存在且非空，否则不算成功（防假成功）。
        """
        try:
            meta = f if isinstance(f, dict) else {"filename": str(f or "")}
            fn = str(meta.get("filename") or "")
            # 远端绝对路径 /view 会 400：改成 basename
            if fn.startswith("/") or ":\\\\" in fn or fn.startswith("\\\\\\\\"):
                full = str(meta.get("fullpath") or fn).replace("\\\\", "/")
                sub = str(meta.get("subfolder") or "")
                if not sub and "/output/" in full:
                    tail = full.split("/output/", 1)[1]
                    sub = tail.rsplit("/", 1)[0] if "/" in tail else ""
                meta = {"filename": os.path.basename(full), "subfolder": sub, "type": "output"}
            typ = str(meta.get("type") or "output")
            if typ == "abs":
                meta["type"] = "output"
            q = urllib.parse.urlencode({
                "filename": meta.get("filename") or "",
                "subfolder": meta.get("subfolder") or "",
                "type": meta.get("type") or "output",
            })
            url = "%s/view?%s" % (base.rstrip("/"), q)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url, timeout=180) as r:
                data = r.read()
            if not data or len(data) < 32:
                self._log("回传空数据 %s" % (meta.get("filename"),), "warn")
                return False
            os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
            tmp = target + ".part"
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, target)
            if not (os.path.isfile(target) and os.path.getsize(target) > 0):
                self._log("回传后本机文件无效：%s" % target, "warn")
                return False
            return True
        except Exception as e:
            name = (f.get("filename") if isinstance(f, dict) else f)
            self._log("回传失败 %s：%s" % (name, str(e)[:120]), "warn")
            return False
'''
# Fix the over-escaped backslashes in new_dl - write carefully without double escapes for path checks
new_dl = r'''    def _download_from_comfy(self, base, f, target):
        """按 ComfyUI `/view` 约定下载单个产物。成功返回 True。

        直连不走系统代理（与 comfy.py / 手工 /view 一致）。
        写完后必须本机文件存在且非空，否则不算成功（防假成功）。
        """
        try:
            meta = dict(f) if isinstance(f, dict) else {"filename": str(f or "")}
            fn = str(meta.get("filename") or "")
            if fn.startswith("/") or (len(fn) > 2 and fn[1] == ":") or fn.startswith("\\"):
                full = str(meta.get("fullpath") or fn).replace("\\", "/")
                sub = str(meta.get("subfolder") or "")
                if not sub and "/output/" in full:
                    tail = full.split("/output/", 1)[1]
                    sub = tail.rsplit("/", 1)[0] if "/" in tail else ""
                meta = {"filename": os.path.basename(full), "subfolder": sub, "type": "output"}
            if str(meta.get("type") or "") == "abs":
                meta["type"] = "output"
            q = urllib.parse.urlencode({
                "filename": meta.get("filename") or "",
                "subfolder": meta.get("subfolder") or "",
                "type": meta.get("type") or "output",
            })
            url = "%s/view?%s" % (base.rstrip("/"), q)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url, timeout=180) as r:
                data = r.read()
            if not data or len(data) < 32:
                self._log("回传空数据 %s" % (meta.get("filename"),), "warn")
                return False
            os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
            tmp = target + ".part"
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, target)
            if not (os.path.isfile(target) and os.path.getsize(target) > 0):
                self._log("回传后本机文件无效：%s" % target, "warn")
                return False
            return True
        except Exception as e:
            name = (f.get("filename") if isinstance(f, dict) else f)
            self._log("回传失败 %s：%s" % (name, str(e)[:120]), "warn")
            return False
'''
app = once(app, old_dl, new_dl, "download")
print("OK download")

# 4 success log include path + verify
app = once(app,
'''        if got:
            self._log("已从云服务器回传 %d 个产物到本机" % got, "ok")
        elif outs:
            # 有 outputs 记录却一个都没下下来 —— 这才是真的回传失败。
            self._log("云服务器已出图，但回传 0 个文件 —— 请检查远端 output 目录权限", "warn")
''',
'''        if got:
            # 二次确认：至少一个文件真在本机目标目录
            alive = []
            try:
                for name in os.listdir(dest_dir):
                    p = os.path.join(dest_dir, name)
                    if os.path.isfile(p) and os.path.getsize(p) > 0:
                        # 只认本轮约定名镜NNN.*
                        if shot is not None and ("镜%03d" % int(shot)) in name:
                            alive.append(p)
                        elif shot is None:
                            alive.append(p)
            except OSError:
                alive = []
            if alive:
                self._log("已从云服务器回传 %d 个产物到本机：%s" % (got, alive[0]), "ok")
            else:
                self._log("回传假成功已拦截：计 %d 个但本机 %s 无有效镜文件" % (got, dest_dir), "error")
        elif outs:
            self._log("云服务器已出图，但回传 0 个文件 —— 请检查 %s" % dest_dir, "warn")
''',
"got_log")
print("OK got verify")

# 5 history fallback before pull if empty + settle
app = once(app,
'''        if snap["state"] != "done":
            raise WorkflowError(snap.get("error") or "执行失败")

        # ?? 云服务器通道：把远端产物拉回本机。
''',
'''        if snap["state"] != "done":
            raise WorkflowError(snap.get("error") or "执行失败")

        # WS 抢跑时 outputs 可能还空：多等几拍再 pull
        if use_remote and not (snap.get("outputs") or []):
            for _ in range(8):
                time.sleep(0.25)
                snap = runner.snapshot()
                if snap.get("outputs"):
                    break

        # ?? 云服务器通道：把远端产物拉回本机。
''',
"settle")
print("OK settle")

# Also enhance _pull to history-fill when outs empty — inject after outs=[]
app = once(app,
'''        if not outs:
            # ?? 区零是**纯文本**阶段（DramaCharacterSheet 等只产出提示词字符串），
            #    本来就不该有图片/视频产物。以前这里无条件警告
            #    「云服务器已出图，但回传 0 个文件」—— 区零每次跑都误报，
            #    用户以为出图失败，实际什么都没跑错。
            if stage.get("key") == "zone0":
                self._log("区零只产出提示词文本，无图片需要回传", "info")
            else:
                self._log("云服务器任务完成，但没有可回传的产物记录", "warn")
            return
''',
'''        if not outs:
            # WS 抢跑：outputs 空时主动补拉 history
            pid = None
            try:
                pid = (runner.snapshot() or {}).get("prompt_id")
            except Exception:
                pid = None
            if pid and stage.get("key") != "zone0":
                try:
                    hist = self.client(params).history(pid)
                    if isinstance(hist, dict) and pid in hist:
                        hist = hist[pid]
                    for nid, node_out in ((hist or {}).get("outputs") or {}).items():
                        files = []
                        for _k, val in (node_out or {}).items():
                            if not isinstance(val, list):
                                continue
                            for item in val:
                                if isinstance(item, dict) and item.get("filename"):
                                    files.append({
                                        "filename": item.get("filename"),
                                        "subfolder": item.get("subfolder") or "",
                                        "type": item.get("type") or "output",
                                    })
                        if files:
                            outs.append({"node": str(nid), "files": files, "texts": []})
                    if outs:
                        self._log("回传前已从 history 补收 %d 条产物记录" % len(outs), "info")
                except Exception as e:
                    self._log("补拉 history 失败：%s" % str(e)[:120], "warn")
            if not outs:
                if stage.get("key") == "zone0":
                    self._log("区零只产出提示词文本，无图片需要回传", "info")
                else:
                    self._log("云服务器任务完成，但没有可回传的产物记录", "warn")
                return
''',
"hist_fill")
print("OK hist fill")

# 6 sync_csv local src
app = once(app,
'''            src = self.csv_path(params)
            if not os.path.isfile(src):
                return False''',
'''            local_params = dict(params or {})
            local_params["root"] = self.settings.get("root") or DEFAULT_OUT_ROOT
            src = self.csv_path(local_params)
            if not os.path.isfile(src):
                return False''',
"sync")
print("OK sync")

# 7 i2v local episode
app = once(app,
'''        if not shot:
            return False
        ep = self.episode_dir(params)
        sd = os.path.join(ep, "shots")
''',
'''        if not shot:
            return False
        ep = self.local_episode_dir(params)
        sd = os.path.join(ep, "shots")
''',
"i2vep")
print("OK i2v ep")

# 8 upload hook + broaden LTX
app = once(app,
'''        except OSError:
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
''',
'''        except OSError:
            return False

        ch, _why = img_channel(params)
        if ch == "remote":
            try:
                self._upload_input_to_remote(params, dst, dst_name)
            except Exception as e:
                self._log("首帧上传远端失败：%s" % str(e)[:120], "warn")
                return False

        changed = 0
        for nid, node in (prompt or {}).items():
            ct = str(node.get("class_type") or "")
            ins = node.get("inputs")
            if not isinstance(ins, dict):
                continue
            slot = None
            if "start_frame" in ins and ("Kling" in ct or "Image2Video" in ct):
                slot = "start_frame"
            elif "image" in ins and ("LTXVImgToVideo" in ct or "ImgToVideo" in ct):
                slot = "image"
            if not slot:
                continue
            lid = "_i2v_src_%s" % nid
            prompt[lid] = {"class_type": "LoadImage",
                           "inputs": {"image": dst_name}}
            ins[slot] = [lid, 0]
            changed += 1
        return changed > 0
''',
"i2vwire")
print("OK i2v wire")

# 9 upload method
if "def _upload_input_to_remote(" not in app:
    um = r'''
    def _upload_input_to_remote(self, params, local_path, remote_name, timeout=120):
        """把本机图片上传到远端 ComfyUI input/，供 LoadImage 读取。"""
        if not local_path or not os.path.isfile(local_path):
            raise WorkflowError("本地首帧不存在：%s" % local_path)
        with open(local_path, "rb") as fh:
            data = fh.read()
        boundary = "----drama" + uuid.uuid4().hex
        body = []
        for k, v in (("type", "input"), ("subfolder", ""), ("overwrite", "true")):
            body.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                         % (boundary, k, v)).encode("utf-8"))
        body.append(("--%s\r\nContent-Disposition: form-data; name=\"image\"; "
                     "filename=\"%s\"\r\nContent-Type: application/octet-stream\r\n\r\n"
                     % (boundary, remote_name)).encode("utf-8"))
        body.append(data)
        body.append(("\r\n--%s--\r\n" % boundary).encode("utf-8"))
        payload = b"".join(body)
        url = "%s/upload/image" % str(params.get("comfy_url") or "").rstrip("/")
        req = urllib.request.Request(url, data=payload, headers={
            "Content-Type": "multipart/form-data; boundary=%s" % boundary,
            "User-Agent": "drama/1.0",
        }, method="POST")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as r:
            if not (200 <= getattr(r, "status", 200) < 300):
                raise WorkflowError("上传首帧 HTTP %s" % getattr(r, "status", "?"))
        return True

'''
    app = once(app, "    def sync_csv_to_remote(self, params, timeout=120):",
               um + "    def sync_csv_to_remote(self, params, timeout=120):", "upload")
    print("OK upload method")

# 10 comfy retry history
comfy = once(comfy,
'''            with self.lock:
                need = not self.outputs
            if need:
                try:
                    h2 = self.client.history(self.prompt_id)
                    if h2:
                        for nid, node_out in (h2.get("outputs") or {}).items():
                            self._collect_output(nid, node_out)
                except Exception:
                    pass
''',
'''            for _try in range(5):
                with self.lock:
                    need = not self.outputs
                if not need:
                    break
                try:
                    time.sleep(0.35)
                    h2 = self.client.history(self.prompt_id)
                    if h2:
                        if isinstance(h2, dict) and self.prompt_id in h2:
                            h2 = h2[self.prompt_id]
                        for nid, node_out in (h2.get("outputs") or {}).items():
                            self._collect_output(nid, node_out)
                except Exception:
                    pass
''',
"comfy")
print("OK comfy")

bad = re.findall(r'(?m)^[ \t]*#.*\bdef [a-zA-Z_]', app)
if bad:
    raise SystemExit("swallowed "+repr(bad[:3]))
APP.write_text(app, encoding="utf-8", newline="\n")
COMFY.write_text(comfy, encoding="utf-8", newline="\n")
py_compile.compile(str(APP), doraise=True)
py_compile.compile(str(COMFY), doraise=True)
print("COMPILE_OK", APP.stat().st_size)