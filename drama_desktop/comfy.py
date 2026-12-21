# -*- coding: utf-8 -*-
"""漫剧桌面端 · ComfyUI 客户端（comfy）

纯标准库：HTTP + 一个极简 WebSocket 客户端（用于实时进度）。
不管理 ComfyUI 生命周期 —— 假定它常驻，这里只负责「连接 / 提交 / 追踪」。

设计要点
--------
· **502 容错**：本机 ComfyUI（aki 整合包）会周期性返回 502（服务重启/代理），
  所以每个请求都带指数退避重试；只有 4xx 才立刻失败。
· **WebSocket 手写**：stdlib 没有 WS 客户端。这里实现最小可用集：
  握手 + 文本帧 + ping/pong + 关闭。够 ComfyUI 的事件流用。
· **线程安全**：Job 用锁保护状态，UI 侧轮询 /api/job 即可。
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import ssl
import struct
import threading
import time
import urllib.error
import urllib.request
import uuid

__all__ = ["ComfyClient", "ComfyError", "WSListener", "JobRunner"]

DEFAULT_URL = "http://127.0.0.1:8188"


class ComfyError(Exception):
    """面向用户的错误。"""


# ══════════════════════════════════════════════════════════════════════
# HTTP 客户端
# ══════════════════════════════════════════════════════════════════════

# 本地 ComfyUI 绝不该走系统代理。
# 有些机器设了 HTTP_PROXY（本机就是：http://127.0.0.1:59963），而 Windows 上
# Python 是否绕过 127.0.0.1 取决于注册表的 ProxyOverride（通常含 `<local>`，
# 但不保证）—— 一旦不含，ComfyUI 请求会被丢给代理，表现为「连不上」或 502。
# 显式用空 ProxyHandler 建 opener，把这个环境依赖彻底去掉。
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class ComfyClient(object):
    def __init__(self, base_url=DEFAULT_URL, timeout=60, retries=4):
        self.base_url = (base_url or DEFAULT_URL).rstrip("/")
        self.timeout = timeout
        self.retries = retries

    # -- 低层 ----------------------------------------------------------
    def _request(self, method, path, body=None, timeout=None, retries=None,
                 raw=False):
        retries = self.retries if retries is None else retries
        timeout = timeout or self.timeout
        data = None
        headers = {}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        last = None
        for i in range(max(1, retries)):
            try:
                r = urllib.request.Request(self.base_url + path, data=data,
                                           method=method, headers=headers)
                with _NO_PROXY_OPENER.open(r, timeout=timeout) as resp:
                    payload = resp.read()
                    if raw:
                        return resp.status, payload
                    txt = payload.decode("utf-8", "replace")
                    return resp.status, (json.loads(txt) if txt.strip() else {})
            except urllib.error.HTTPError as e:
                payload = e.read()
                txt = payload.decode("utf-8", "replace")
                # 4xx（除 429）是确定性错误，不重试
                if e.code < 500 and e.code != 429:
                    try:
                        return e.code, json.loads(txt) if txt.strip() else {}
                    except ValueError:
                        return e.code, txt
                last = ComfyError("HTTP %s %s" % (e.code, txt[:300]))
            except Exception as e:                      # 连接被拒 / 超时 / 502
                last = e
            if i < retries - 1:
                time.sleep(min(1.0 * (2 ** i), 8.0))
        raise ComfyError("连不上 ComfyUI（%s）：%s" % (self.base_url, last))

    # -- 高层 ----------------------------------------------------------
    def ping(self):
        """返回 (ok, 描述)。用于界面顶部的连接状态灯。"""
        try:
            st, d = self._request("GET", "/system_stats", retries=1, timeout=6)
            if st == 200 and isinstance(d, dict):
                sysinfo = d.get("system") or {}
                return True, "ComfyUI %s" % sysinfo.get("comfyui_version", "?")
            return False, "HTTP %s" % st
        except ComfyError as e:
            return False, str(e)

    def object_info(self, retries=None, timeout=None):
        """拉取 /object_info。

        ⚠️ `timeout` 必须显式暴露：`_request()` 里 `timeout = timeout or
           self.timeout` 会**忽略**实例的 timeout，所以只构造一个短超时的
           client 是没用的，必须把 timeout 一路传下来。
        """
        st, d = self._request("GET", "/object_info", retries=retries,
                              timeout=timeout or 90)
        if st != 200 or not isinstance(d, dict):
            raise ComfyError("读取 /object_info 失败（HTTP %s）" % st)
        return d

    def system_stats(self, retries=None, timeout=None):
        """拉取 /system_stats：这台 ComfyUI 跑在什么设备上。

        ⭐ 体检用它判断「本机有没有 NVIDIA 显卡」。模型/插件都齐、机器却没卡，
           是换电脑时最隐蔽的一类问题：界面一切正常，出图慢到没法用。
           失败就抛 —— 调用方自己决定降级，不要在这里静默返回空。
        """
        st, d = self._request("GET", "/system_stats", retries=retries or 1,
                              timeout=timeout or 6)
        if st != 200 or not isinstance(d, dict):
            raise ComfyError("读取 /system_stats 失败（HTTP %s）" % st)
        return d

    def queue_prompt(self, prompt, client_id, extra_data=None):
        """提交。返回 (prompt_id, node_errors)。

        ⚠️ ComfyUI 在**部分节点校验失败**时仍返回 200，把失败节点从执行图里
        静默剔除（node_errors 非空）。所以必须检查 node_errors。

        ⭐ `extra_data` —— 云端 API 节点（partner/*）的鉴权入口。
        ComfyUI 的 `execution.py:202-205` 从**提交请求**的 extra_data 里取：
            extra_data["api_key_comfy_org"]    → 请求头 X-API-KEY
            extra_data["auth_token_comfy_org"] → 请求头 Authorization: Bearer
        这两个是 partner/* 节点的 Hidden 输入，**不来自工作流文件**，
        所以只能在这里注入。一处注入，全部云端节点（出图/生图/生视频）自动生效。
        """
        body = {"prompt": prompt, "client_id": client_id}
        if extra_data:
            body["extra_data"] = extra_data
        st, d = self._request("POST", "/prompt", body, timeout=180)
        if st != 200:
            detail = d if isinstance(d, str) else json.dumps(d, ensure_ascii=False)
            raise ComfyError("ComfyUI 拒绝了这个工作流（HTTP %s）：%s"
                             % (st, str(detail)[:1200]))
        if not isinstance(d, dict):
            raise ComfyError("提交返回异常：%r" % (d,))
        return d.get("prompt_id"), (d.get("node_errors") or {})

    def interrupt(self):
        try:
            self._request("POST", "/interrupt", {}, retries=1, timeout=10)
            return True
        except ComfyError:
            return False

    def delete_from_queue(self, prompt_id):
        try:
            self._request("POST", "/queue", {"delete": [prompt_id]},
                          retries=1, timeout=10)
            return True
        except ComfyError:
            return False

    def queue_state(self):
        try:
            st, d = self._request("GET", "/queue", retries=1, timeout=10)
            return d if isinstance(d, dict) else {}
        except ComfyError:
            return {}

    def history(self, prompt_id):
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

    def free(self, unload_models=False, free_memory=True):
        try:
            self._request("POST", "/free",
                          {"unload_models": bool(unload_models),
                           "free_memory": bool(free_memory)}, retries=1, timeout=15)
            return True
        except ComfyError:
            return False


# ══════════════════════════════════════════════════════════════════════
# 极简 WebSocket 客户端（只做 ComfyUI 需要的那部分）
# ══════════════════════════════════════════════════════════════════════

class WSListener(threading.Thread):
    """连 ComfyUI 的 /ws，把事件回调出去。断线自动重连，直到 stop()。"""

    def __init__(self, base_url, client_id, on_event, on_state=None,
                 ping_interval=20):
        threading.Thread.__init__(self, daemon=True)
        self.base_url = base_url.rstrip("/")
        self.client_id = client_id
        self.on_event = on_event
        self.on_state = on_state or (lambda s: None)
        self.ping_interval = ping_interval
        self._stop = threading.Event()
        self._sock = None

    def stop(self):
        self._stop.set()
        try:
            if self._sock:
                self._sock.close()
        except Exception:
            pass

    # -- 帧编解码 ------------------------------------------------------
    @staticmethod
    def _recv_exact(sock, n):
        buf = b""
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("连接已关闭")
            buf += chunk
        return buf

    def _recv_frame(self, sock):
        b0, b1 = self._recv_exact(sock, 2)
        opcode = b0 & 0x0F
        masked = b1 & 0x80
        ln = b1 & 0x7F
        if ln == 126:
            ln = struct.unpack(">H", self._recv_exact(sock, 2))[0]
        elif ln == 127:
            ln = struct.unpack(">Q", self._recv_exact(sock, 8))[0]
        mask = self._recv_exact(sock, 4) if masked else None
        payload = self._recv_exact(sock, ln) if ln else b""
        if mask:
            payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
        return opcode, payload

    @staticmethod
    def _send_frame(sock, opcode, payload=b""):
        mask = os.urandom(4)
        header = bytes([0x80 | opcode])
        ln = len(payload)
        if ln < 126:
            header += bytes([0x80 | ln])
        elif ln < 65536:
            header += bytes([0x80 | 126]) + struct.pack(">H", ln)
        else:
            header += bytes([0x80 | 127]) + struct.pack(">Q", ln)
        masked = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
        sock.sendall(header + mask + masked)

    def _connect(self):
        u = self.base_url
        secure = u.startswith("https")
        hostport = u.split("://", 1)[-1].split("/", 1)[0]
        host, _, port = hostport.partition(":")
        port = int(port or (443 if secure else 80))
        sock = socket.create_connection((host, port), timeout=15)
        if secure:
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
        key = base64.b64encode(os.urandom(16)).decode()
        req = ("GET /ws?clientId=%s HTTP/1.1\r\n"
               "Host: %s:%d\r\n"
               "Upgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n"
               % (self.client_id, host, port, key))
        sock.sendall(req.encode())
        # 读掉握手响应
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                raise ConnectionError("握手期间连接关闭")
            buf += chunk
        if b" 101 " not in buf.split(b"\r\n")[0]:
            raise ConnectionError("WebSocket 握手失败：%s"
                                  % buf.split(b"\r\n")[0].decode("utf-8", "replace"))
        sock.settimeout(self.ping_interval + 15)
        return sock

    def run(self):
        backoff = 1.0
        while not self._stop.is_set():
            try:
                self._sock = self._connect()
                self.on_state(True)
                backoff = 1.0
                while not self._stop.is_set():
                    try:
                        opcode, payload = self._recv_frame(self._sock)
                    except socket.timeout:
                        # 长时间没消息 → 主动 ping 一下，别让对端或中间层掐掉
                        self._send_frame(self._sock, 0x9, b"keepalive")
                        continue
                    if opcode == 0x1:                       # text
                        try:
                            self.on_event(json.loads(payload.decode("utf-8")))
                        except ValueError:
                            pass
                    elif opcode == 0x8:                     # close
                        break
                    elif opcode == 0x9:                     # ping
                        self._send_frame(self._sock, 0xA, payload)
            except Exception:
                pass
            finally:
                try:
                    if self._sock:
                        self._sock.close()
                except Exception:
                    pass
                self._sock = None
                if not self._stop.is_set():
                    self.on_state(False)
            if self._stop.is_set():
                break
            time.sleep(backoff)
            backoff = min(backoff * 1.7, 8.0)


# ══════════════════════════════════════════════════════════════════════
# 任务执行器
# ══════════════════════════════════════════════════════════════════════

# ComfyUI 的节点名 → 给用户看的中文阶段名（找不到就用节点标题）
def _relabel_remote(text):
    """把工作流里写死的「本地 / CPU」字样改成「云端 GPU」。

    ⭐ 为什么需要：工作流 JSON 里的节点标题是作者手写的，
       例如「本地·采样器（CPU 上很慢）」「本地·正向」「本地出图（采样）」。
       remote 通道下这些节点**跑在远端 4090 上**，但界面照抄标题，
       于是用户看到「CPU 上很慢」以为配错了 —— 实际 GPU 满载。

    ⚠️ 只替换明确的本地措辞，不要动「本地」以外的词，
       避免把「本地时间」之类无关文本也改掉（当前标题里没有，但以防万一）。
    """
    if not text:
        return text
    return (str(text)
            .replace("本地·", "云端·")
            .replace("本地出图", "云端 GPU 出图")
            .replace("本地静转动", "云端 GPU 静转动")
            .replace("（CPU 上很慢）", "")
            .replace("CPU 上很慢", ""))


def _is_local_host(url):
    """url 是否指向本机。用于区分「本机 ComfyUI」与「云服务器 ComfyUI」。

    ⚠️ 解析失败按「非本机」处理：宁可少改一个标签，
       也不要因为地址写歪就把远端误标成本地。
    """
    try:
        raw = str(url or "").strip()
        if not raw:
            return True
        if "://" not in raw:
            raw = "http://" + raw
        host = (urllib.parse.urlparse(raw).hostname or "").lower().strip("[]")
        return host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") \
            or host.endswith(".localhost")
    except Exception:
        return False


NODE_LABEL_HINTS = {    "DramaScriptToStoryboard": "剧本 → 分镜表",
    "DramaStoryboardLoad": "取镜（生成提示词）",
    "GeminiNanoBanana2V2": "云端出图",
    "KSampler": "本地出图（采样）",
    "SaveImage": "保存图片",
    "KlingImage2VideoNode": "云端静转动（Kling）",
    "LTXVImgToVideo": "本地静转动（LTX）",
    "VHS_VideoCombine": "视频落盘",
    "DramaVoiceAll": "整集配音",
    "DramaBuildSRT": "生成字幕",
    "DramaComposeEpisode": "合成成片",
    "DramaCharacterSheet": "定妆照提示词",
    "DramaMultiView": "多视图提示词",
    "DramaCameraSelect": "运镜选择",
    "DramaCameraLoRA": "运镜 LoRA",
    "DramaShowText": "文本输出",
}


class JobRunner(object):
    """一次「跑工作流」的执行体。UI 通过 snapshot() 轮询进度。"""

    def __init__(self, client, prompt, doc, stage_name, comfy_url,
                 extra_data=None):
        self.client = client
        self.prompt = prompt
        self.doc = doc
        self.stage_name = stage_name
        self.comfy_url = comfy_url
        # ⭐ 这次跑的是远端 ComfyUI 吗？用于把「本地出图」这类写死标签改口。
        #    只按 host 判断：127.0.0.1 / localhost 算本机，其余都算远端。
        self._is_remote = not _is_local_host(comfy_url)
        # ⭐ 云端 API 鉴权（partner/* 节点的 Hidden 输入）。
        #    {"api_key_comfy_org": "...", "auth_token_comfy_org": "..."}
        #    ComfyUI 从提交请求的 extra_data 读，工作流文件里没有 —— 只能这里注入。
        self.extra_data = extra_data or {}
        # ⚠️ 必须是 RLock：_on_ws_event 持锁时会调用 _log，而 _log 也要拿锁。
        # 用普通 Lock 会自锁死，把整个 /api/job（乃至界面）卡住。
        self.lock = threading.RLock()
        self.client_id = str(uuid.uuid4())
        self.prompt_id = None
        self.state = "starting"      # starting|running|done|error|stopped
        self.started = time.time()
        self.finished = None
        self.log = []
        self.current_node = None
        self.progress = None         # (value, max)
        self.outputs = []            # [{node, type, files:[...]}]
        self.error = None
        self.ws = None
        self.thread = None
        self.node_types = {}         # node_id(str) -> class_type
        for n in doc.nodes:
            self.node_types[str(n.get("id"))] = n.get("type")
        self.node_titles = {}
        for n in doc.nodes:
            self.node_titles[str(n.get("id"))] = n.get("title") or n.get("type")

    # -- 日志 ----------------------------------------------------------
    def _log(self, text, level="info"):
        with self.lock:
            self.log.append({"t": round(time.time() - self.started, 2),
                             "level": level, "text": text})
            if len(self.log) > 800:
                del self.log[:200]

    def _label(self, node_id):
        nid = str(node_id)
        t = self.node_types.get(nid, "?")
        title = self.node_titles.get(nid) or ""
        base = NODE_LABEL_HINTS.get(t, t)
        # ⭐⭐ 节点名里的「本地 / 云端」要按**实际地址**改口。
        #    ── 为什么必须改（真实踩到）────────────────────────────────
        #    remote 通道下节点链路和 local 完全一样（都是 KSampler / LTX），
        #    但 NODE_LABEL_HINTS 里写死了「本地出图（采样）」。
        #    于是用户在云服务器上跑，进度条却显示「本地出图（CPU 上很慢）」
        #    —— 他会以为配错了、或者云服务器没用上，白白怀疑半天。
        #    实际 GPU 正在跑，只是标签没说对。
        #
        # ⚠️⚠️ `title` 也要一起改：工作流里的节点标题是**作者手写死的**
        #    「本地·采样器（CPU 上很慢）」「本地·正向」……
        #    而界面显示的是 `「<title>」<base>`，title 在前。
        #    只改 base 的话，用户看到的仍然是「本地·采样器（CPU 上很慢）」——
        #    实测就是这样：日志里明明白白写着 CPU，实际跑在 4090 上。
        if self._is_remote:
            base = _relabel_remote(base)
            title = _relabel_remote(title)
        return "「%s」%s" % (title, base) if title else base

    # -- 事件 ----------------------------------------------------------
    def _on_ws_event(self, msg):
        if not isinstance(msg, dict):
            return
        typ = msg.get("type")
        data = msg.get("data") or {}
        pid = data.get("prompt_id")
        # 只关心自己这次提交
        if pid and self.prompt_id and pid != self.prompt_id:
            return
        with self.lock:
            if typ == "execution_start":
                self.state = "running"
            elif typ == "executing":
                node = data.get("node")
                if node is None:
                    return
                self.current_node = str(node)
                self.progress = None
                self._log("执行 %s" % self._label(node))
            elif typ == "progress":
                self.progress = (data.get("value"), data.get("max"))
            elif typ == "progress_state":
                # 新版 ComfyUI 用 progress_state 代替 progress：
                # {"nodes": {"3": {"value": 5, "max": 25, "state": "running", ...}}}
                nodes = data.get("nodes") or {}
                best = None
                for nid, st in nodes.items():
                    if not isinstance(st, dict):
                        continue
                    if st.get("state") in ("running", "finished") and st.get("max"):
                        best = (st.get("value"), st.get("max"))
                        self.current_node = str(nid)
                if best:
                    self.progress = best
            elif typ == "executed":
                node = data.get("node")
                out = data.get("output") or {}
                self._collect_output(node, out)
            elif typ == "execution_cached":
                self._log("命中缓存：%d 个节点" % len(data.get("nodes") or []))
            elif typ == "execution_error":
                node = data.get("node_id")
                self.error = "%s：%s" % (self._label(node),
                                         data.get("exception_message") or "未知错误")
                self.state = "error"
                self._log(self.error, "error")
            elif typ == "execution_interrupted":
                self.state = "stopped"
                self._log("已中断", "warn")
            elif typ == "execution_success":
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
            elif typ == "status":
                pass

    def _collect_output(self, node_id, out):
        """把 ComfyUI 的输出结构拍平成「可点开的文件」+「可读的文本」。

        ComfyUI 的 output 形状很杂：
          SaveImage       → {"images":   [{"filename":…, "subfolder":…, "type":…}]}
          VHS_VideoCombine→ {"gifs":     [{"filename":…, …}]}
          DramaShowText   → {"string":   ["文本…"]}
          DramaComposeEpisode → {"string": ["路径…"]} 之类
        所以这里不假设键名，按值的形状判断。
        """
        files, texts = [], []
        for _key, val in (out or {}).items():
            if not isinstance(val, list):
                continue
            for item in val:
                if isinstance(item, dict):
                    if "filename" in item:
                        files.append({"filename": item.get("filename"),
                                      "subfolder": item.get("subfolder") or "",
                                      "type": item.get("type") or "output"})
                    elif isinstance(item.get("filenames"), list):
                        for fn in item["filenames"]:
                            if isinstance(fn, str):
                                files.append({"filename": fn, "subfolder": "",
                                              "type": "output"})
                elif isinstance(item, str) and item.strip():
                    texts.append(item)

        # 文本输出：DramaComposeEpisode 之类的 "string" 里可能是路径，
        # 顺手识别出来，好让界面能直接「打开」
        for t in texts:
            s = t.strip()
            if (s and len(s) < 400 and ("\\" in s or "/" in s)
                    and os.path.splitext(s)[1].lower() in
                    (".mp4", ".png", ".jpg", ".jpeg", ".webp", ".srt", ".csv", ".txt", ".wav", ".mp3")):
                files.append({"filename": s, "subfolder": "", "type": "abs"})

        if files or texts:
            self.outputs.append({"node": str(node_id),
                                 "label": self._label(node_id),
                                 "files": files,
                                 "texts": texts})

    # -- 主流程 --------------------------------------------------------
    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return self

    def _run(self):
        try:
            self.ws = WSListener(self.comfy_url, self.client_id,
                                 self._on_ws_event)
            self.ws.start()
            time.sleep(0.35)                       # 等 WS 连上，避免漏事件

            self._log("提交工作流（%d 个节点）…" % len(self.prompt))
            pid, node_errors = self.client.queue_prompt(
                self.prompt, self.client_id, extra_data=self.extra_data or None)
            self.prompt_id = pid
            self._log("已入队：%s" % pid)

            if node_errors:
                parts = []
                for nid, info in node_errors.items():
                    for e in (info.get("errors") or []):
                        parts.append("#%s %s：%s"
                                     % (nid, info.get("class_type"),
                                        e.get("message") or e.get("type")))
                self.error = "部分节点未通过校验（这些分支不会执行）：\n" + "\n".join(parts)
                self.state = "error"
                self._log(self.error, "error")
                return

            # 轮询兜底：WS 事件偶发丢失，用 /history 与 /queue 收尾
            deadline = time.time() + 3600 * 6
            while time.time() < deadline:
                with self.lock:
                    if self.state in ("done", "error", "stopped"):
                        break
                h = self.client.history(self.prompt_id)
                if h:
                    status = (h.get("status") or {})
                    if status.get("status_str") == "error" or status.get("completed") is False:
                        msgs = []
                        for m in (status.get("messages") or []):
                            if isinstance(m, list) and len(m) > 1 and \
                                    isinstance(m[1], dict):
                                if m[1].get("exception_message"):
                                    msgs.append(str(m[1]["exception_message"]))
                        with self.lock:
                            if self.state not in ("error", "stopped"):
                                self.error = "执行失败：%s" % ("；".join(msgs) or "见 ComfyUI 日志")
                                self.state = "error"
                        break
                    # 收集最终输出
                    for nid, node_out in (h.get("outputs") or {}).items():
                        self._collect_output(nid, node_out)
                    with self.lock:
                        if self.state == "running":
                            self.state = "done"
                    break
                time.sleep(0.8)

            # ⭐⭐ WS 先到 vs 轮询先到：两条路都可能把 state 设成 done。
            #    ── 实测踩到（remote 通道，必须保留）──────────────────────
            #    WS 的 `executed` / `execution_success` 事件会**先**把 state
            #    置成 done，于是上面这轮循环第一次进来就 `break`，
            #    `_collect_output()` **一次都没执行** ⇒ `outputs` 恒为空。
            #    后果：远端确实出图成功、history 里 status=success 且有图，
            #    但本机 `_pull_remote_artifacts()` 拿不到产物清单，
            #    直接走「没有可回传的产物记录」分支 ⇒ 画面永远不更新。
            #    这类「跑完了但什么都没回来」极难自查。
            #    所以这里**无条件再补收一次**（幂等：重复 append 无副作用，
            #    因为 outputs 为空时才收）。
            with self.lock:
                need = not self.outputs
            if need:
                try:
                    h2 = self.client.history(self.prompt_id)
                    if h2:
                        for nid, node_out in (h2.get("outputs") or {}).items():
                            self._collect_output(nid, node_out)
                except Exception:
                    pass

            with self.lock:
                if self.state in ("starting", "running"):
                    self.error = self.error or "执行超时或状态未知，请查看 ComfyUI 窗口"
                    self.state = "error"
        except ComfyError as e:
            with self.lock:
                self.error = str(e)
                self.state = "error"
            self._log(str(e), "error")
        except Exception as e:                       # 兜底，别让线程静默死掉
            with self.lock:
                self.error = "内部错误：%r" % (e,)
                self.state = "error"
            self._log(self.error, "error")
        finally:
            self.finished = time.time()
            if self.ws:
                self.ws.stop()

    # -- 外部接口 ------------------------------------------------------
    def stop(self):
        if self.prompt_id:
            self.client.delete_from_queue(self.prompt_id)
        self.client.interrupt()
        with self.lock:
            if self.state in ("starting", "running"):
                self.state = "stopped"
        self._log("已请求中断", "warn")

    def snapshot(self):
        """给界面看的快照。

        拿不到锁时**不阻塞**，返回一个降级快照 —— 宁可界面少显示一点，
        也不能因为后台线程出问题把整个页面卡死。
        """
        got = self.lock.acquire(timeout=5)
        try:
            if not got:
                return {"state": "unknown", "prompt_id": self.prompt_id,
                        "stage": self.stage_name,
                        "elapsed": round(time.time() - self.started, 1),
                        "current_node": None, "current_label": "（状态读取超时）",
                        "progress": None, "done_nodes": 0,
                        "total_nodes": len(self.prompt),
                        "log": [{"t": 0, "level": "warn",
                                 "text": "后台线程繁忙，状态暂时读不到"}],
                        "outputs": [], "error": None}
            cur = self.current_node
            return {
                "state": self.state,
                "prompt_id": self.prompt_id,
                "stage": self.stage_name,
                "elapsed": round((self.finished or time.time()) - self.started, 1),
                "current_node": cur,
                "current_label": self._label(cur) if cur else "",
                "progress": ({"value": self.progress[0], "max": self.progress[1]}
                             if self.progress else None),
                "done_nodes": len([l for l in self.log if l["text"].startswith("执行 ")]),
                "total_nodes": len(self.prompt),
                "log": list(self.log[-260:]),
                "outputs": list(self.outputs),
                "error": self.error,
            }
        finally:
            if got:
                self.lock.release()
