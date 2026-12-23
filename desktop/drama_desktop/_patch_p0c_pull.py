# -*- coding: utf-8 -*-
"""P0-C: fix i2v multi-shot remote pull false-success + never overwrite shots/."""
from pathlib import Path
import re

APP = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\app.py")
text = APP.read_text(encoding="utf-8")

# ---------------------------------------------------------------------------
# 1) Helper: resolve local episode dir + assert not remote-leaked
# Insert just before _pull_remote_artifacts
# ---------------------------------------------------------------------------
helper = r'''
    def _local_episode_context(self, params):
        """本机剧集目录（强制本机 root，拒绝远端 Linux 路径泄漏）。

        remote 通道会把 params["root"] 改成 /root/ComfyUI/...；若误用，
        Windows 会落到 E:\\root\\...，日志「已回传」但界面扫的剧集目录仍空，
        且 i2v 顺带 PNG 可能写进错误位置。P0-C 一律走这里。
        """
        try:
            local_settings = self._load_settings()
        except Exception:
            local_settings = dict(self.settings or {})
        local_root = (local_settings.get("root") or self.settings.get("root")
                      or DEFAULT_OUT_ROOT)
        drama = ((params or {}).get("drama_name")
                 or local_settings.get("drama_name")
                 or self.settings.get("drama_name"))
        local_params = {"root": local_root, "drama_name": drama}
        ep = os.path.normpath(self.episode_dir(local_params))
        root_n = os.path.normpath(str(local_root))
        ep_slash = ep.replace("\\", "/").lower()
        # 远端 root 泄漏到本机时的典型落点
        if (ep_slash.startswith("/root/")
                or "/root/comfyui/" in ep_slash
                or ep_slash.startswith("e:/root/")
                or "\\root\\comfyui\\" in ep.lower()):
            raise WorkflowError(
                "remote 回传路径异常（疑似远端 root 泄漏到本机）：%s —— 已拒绝写入，避免假成功/掏空错目录"
                % ep)
        try:
            if os.path.commonpath([ep, root_n]) != root_n:
                raise WorkflowError(
                    "remote 回传拒绝：剧集目录不在本机 root 下（ep=%s root=%s）"
                    % (ep, root_n))
        except ValueError:
            raise WorkflowError(
                "remote 回传拒绝：剧集目录与本机 root 不在同一盘（ep=%s root=%s）"
                % (ep, root_n))
        return local_params, ep, root_n

'''

marker = "    def _pull_remote_artifacts(self, stage, params, shot, runner):"
if helper.strip() in text:
    print("helper already present")
elif marker not in text:
    raise SystemExit("missing _pull_remote_artifacts marker")
else:
    text = text.replace(marker, helper + marker, 1)
    print("OK inserted _local_episode_context")

# ---------------------------------------------------------------------------
# 2) Replace body of _pull_remote_artifacts (from def through _local_artifact_name)
# ---------------------------------------------------------------------------
# Find start/end by markers
start = text.find("    def _pull_remote_artifacts(self, stage, params, shot, runner):")
end = text.find("    def _local_artifact_name(self, remote_name, ext, shot):")
if start < 0 or end < 0 or end <= start:
    raise SystemExit("cannot locate pull block start=%s end=%s" % (start, end))

new_pull = r'''    def _pull_remote_artifacts(self, stage, params, shot, runner):
        """把云服务器 ComfyUI 刚生成的产物下载回本机 output 目录。

        P0-C remote 假成功 / 错路径 / 误伤 shots 修复：
        - 强制本机 root（`_local_episode_context`），拒绝 /root 泄漏落盘。
        - WS 先于 history 时主动补拉 outputs。
        - 图片→shots、视频→clips；**i2v 阶段绝不把远端 PNG 写入 shots/**
          （避免顺带重出图覆盖本机高清首帧，表现为「shots 被掏空」）。
        - 每条下载必须本机 isfile+字节+魔数；i2v/zone2 在 outs 空、
          下载 0、或 clips 无有效视频时 **raise**，禁止日志假成功。
        """
        stage_key = (stage.get("key") if isinstance(stage, dict) else None) or ""
        outs = []
        snap = {}
        try:
            th = getattr(runner, "thread", None)
            if th is not None and th.is_alive():
                th.join(timeout=3.0)
            for _ in range(12):
                snap = runner.snapshot()
                outs = snap.get("outputs") or []
                if outs:
                    break
                time.sleep(0.25)
            if not outs:
                pid = getattr(runner, "prompt_id", None) or (
                    snap.get("prompt_id") if isinstance(snap, dict) else None)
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
            if stage_key == "zone0":
                self._log("区零只产出提示词文本，无图片需要回传", "info")
                return
            msg = "云服务器任务完成，但没有可回传的产物记录"
            self._log(msg, "warn")
            if stage_key in ("i2v", "zone2"):
                raise WorkflowError(
                    "remote 回传假成功已拦截：%s（镜%s）" % (msg, shot))
            return

        base = str(params.get("comfy_url") or self.settings.get("comfy_url") or "")
        if not base:
            if stage_key in ("i2v", "zone2"):
                raise WorkflowError(
                    "remote 回传假成功已拦截：缺少 comfy_url，无法 /view（镜%s）" % shot)
            return

        local_params, ep, _root_n = self._local_episode_context(params)
        default_sub = {"zone2": "shots", "i2v": "clips", "zone0": "characters"}.get(
            stage_key, "shots")
        got = 0
        got_paths = []
        skipped_shot_imgs = 0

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
                # P0-C：i2v 顺带出的图不得覆盖本机 shots/
                if stage_key == "i2v" and ext in (".png", ".jpg", ".jpeg", ".webp"):
                    skipped_shot_imgs += 1
                    self._log(
                        "i2v 回传跳过图片（保护本机 shots/）：%s" % os.path.basename(fn),
                        "info")
                    continue
                if ext in (".mp4", ".webm", ".mov"):
                    subdir = "clips"
                elif stage_key == "zone0":
                    subdir = "characters"
                else:
                    subdir = "shots" if ext in (".png", ".jpg", ".jpeg", ".webp") else default_sub
                dest_dir = os.path.join(ep, subdir)
                os.makedirs(dest_dir, exist_ok=True)
                target = os.path.normpath(
                    os.path.join(dest_dir, self._local_artifact_name(fn, ext, shot)))
                # 二次护栏：目标必须仍在本机剧集目录下
                try:
                    if os.path.commonpath([target, ep]) != ep:
                        self._log("回传拒绝越界路径：%s" % target, "warn")
                        continue
                except ValueError:
                    self._log("回传拒绝跨盘路径：%s" % target, "warn")
                    continue
                if self._download_from_comfy(base, f, target):
                    if os.path.isfile(target) and os.path.getsize(target) >= 64:
                        got += 1
                        got_paths.append(target)
                        self._log("已落盘 %s (%d bytes)" % (target, os.path.getsize(target)), "ok")
                    else:
                        self._log("回传假成功已拦截：%s 不在本机" % target, "warn")

        if skipped_shot_imgs:
            self._log(
                "i2v 已跳过 %d 张远端图片，本机 shots/ 未改动" % skipped_shot_imgs,
                "info")

        if got:
            self._log("已从云服务器回传 %d 个产物到本机 %s" % (got, ep), "ok")
        elif outs:
            self._log(
                "云服务器已出图，但回传 0 个文件 —— 请检查远端 output / 代理 /view",
                "warn")
            if stage_key in ("i2v", "zone2"):
                raise WorkflowError(
                    "remote 回传假成功已拦截：远端有产物但本机 %s 未落盘（镜%s）"
                    % (default_sub, shot))

        # P0-C / P0-5：i2v 必须以本机剧集 clips/镜NNN.* 有效视频为准
        if stage_key == "i2v" and shot is not None:
            ok_clip = False
            clip_hit = ""
            try:
                si = int(shot)
            except (TypeError, ValueError):
                si = None
            candidates = []
            if si is not None:
                for ext in (".mp4", ".webm", ".mov"):
                    candidates.append(
                        os.path.normpath(os.path.join(ep, "clips", "镜%03d%s" % (si, ext))))
            for pth in list(got_paths) + candidates:
                if not pth:
                    continue
                parent = os.path.basename(os.path.dirname(pth))
                if parent != "clips":
                    continue
                try:
                    if not (os.path.isfile(pth) and os.path.getsize(pth) >= 1024):
                        continue
                    with open(pth, "rb") as fh:
                        head = fh.read(64)
                    ext = os.path.splitext(pth)[1].lower()
                    if ext == ".mp4" and b"ftyp" not in head:
                        continue
                    ok_clip = True
                    clip_hit = pth
                    break
                except OSError:
                    pass
            if not ok_clip:
                raise WorkflowError(
                    "remote i2v 回传假成功已拦截：本机 clips/ 无有效视频（镜%s，ep=%s）"
                    % (shot, ep))
            self._log("i2v 真校验通过：%s" % clip_hit, "ok")

'''

text = text[:start] + new_pull + text[end:]
print("OK replaced _pull_remote_artifacts")

# ---------------------------------------------------------------------------
# 3) sync_csv_to_remote: read CSV from local root (params.root may be remote)
# ---------------------------------------------------------------------------
old_sync_src = '''        try:
            src = self.csv_path(params)
            if not os.path.isfile(src):
                return False
            dst = self.remote_csv_path(params)'''

new_sync_src = '''        try:
            # P0-C：params.root 在 remote 下已是 Linux 路径，必须用本机 root 读 CSV
            try:
                _ls = self._load_settings()
            except Exception:
                _ls = dict(self.settings or {})
            _lp = {
                "root": _ls.get("root") or self.settings.get("root") or DEFAULT_OUT_ROOT,
                "drama_name": (params or {}).get("drama_name")
                              or _ls.get("drama_name")
                              or self.settings.get("drama_name"),
            }
            src = self.csv_path(_lp)
            if not os.path.isfile(src):
                return False
            dst = self.remote_csv_path(params)'''

if old_sync_src not in text:
    # maybe already patched
    if "P0-C：params.root 在 remote 下已是 Linux 路径" in text:
        print("sync_csv already patched")
    else:
        raise SystemExit("sync_csv pattern missing")
else:
    text = text.replace(old_sync_src, new_sync_src, 1)
    print("OK patched sync_csv_to_remote local src")

APP.write_text(text, encoding="utf-8")
print("wrote", APP, "bytes", APP.stat().st_size)

# sanity: compile
import py_compile
py_compile.compile(str(APP), doraise=True)
print("OK py_compile")
