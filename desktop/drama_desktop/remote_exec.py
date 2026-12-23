# -*- coding: utf-8 -*-
"""通过 Jupyter 的 terminals WebSocket 在云服务器上执行 shell 命令。

⭐ 为什么需要：云服务器上要装模型（LTX 等），而 ComfyUI 没有 Manager、
   也没有任何「下载模型」节点可用。Jupyter 的 terminals API 只开了
   WebSocket（HTTP POST 一律 405），所以必须自己拼 WS 帧。

只依赖标准库 —— 本机 python 环境里不保证有 websocket-client。
"""
import base64
import json
import os
import socket
import ssl
import struct
import time
import urllib.parse


class WSError(Exception):
    pass


class _WS(object):
    """极简 WebSocket 客户端（只实现本项目用到的部分）。"""

    def __init__(self, url, token=None, timeout=30):
        u = urllib.parse.urlparse(url)
        secure = (u.scheme == "wss")
        host = u.hostname
        port = u.port or (443 if secure else 80)
        path = u.path + (("?" + u.query) if u.query else "")
        self.sock = socket.create_connection((host, port), timeout=timeout)
        if secure:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            self.sock = ctx.wrap_socket(self.sock, server_hostname=host)
        key = base64.b64encode(os.urandom(16)).decode()
        origin = "%s://%s" % ("https" if secure else "http", u.netloc)
        req = ("GET %s HTTP/1.1\r\n"
               "Host: %s\r\n"
               "Upgrade: websocket\r\n"
               "Connection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\n"
               "Sec-WebSocket-Version: 13\r\n"
               "Origin: %s\r\n"
               "\r\n" % (path, u.netloc, key, origin))
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise WSError("握手期间连接关闭")
            buf += chunk
        head = buf.split(b"\r\n\r\n")[0].decode("utf-8", "replace")
        if " 101 " not in head.split("\r\n")[0]:
            raise WSError("WebSocket 握手失败：%s" % head.split("\r\n")[0])
        self.buf = buf.split(b"\r\n\r\n", 1)[1]
        self.sock.settimeout(timeout)

    def send_text(self, text):
        data = text.encode("utf-8")
        n = len(data)
        header = bytearray([0x81])
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        mask = os.urandom(4)
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(header) + masked)

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise WSError("连接已关闭")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self):
        b1, b2 = self._read(2)
        opcode = b1 & 0x0F
        masked = b2 & 0x80
        ln = b2 & 0x7F
        if ln == 126:
            ln = struct.unpack(">H", self._read(2))[0]
        elif ln == 127:
            ln = struct.unpack(">Q", self._read(8))[0]
        mask = self._read(4) if masked else None
        payload = self._read(ln) if ln else b""
        if mask:
            payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
        return opcode, payload

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def _new_terminal(base, token):
    """新建一个终端，返回它的编号。

    ⭐ 必须每次新建：Jupyter 的终端是**持久**的，复用会先回放上一轮的
       全部输出（几十行历史），把新命令的结果淹掉 —— 实测很难读。
    """
    import urllib.request as _ur
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    u = "%s/api/terminals?token=%s" % (base.rstrip("/"), token)
    req = _ur.Request(u, data=b"{}", method="POST",
                      headers={"Content-Type": "application/json",
                               "User-Agent": "Mozilla/5.0"})
    with _ur.urlopen(req, timeout=30, context=ctx) as r:
        d = json.loads(r.read().decode("utf-8", "replace") or "{}")
    return d.get("name")


def run_commands(base, token, cmds, wait=3.0, quiet_seconds=25.0, terminal=None):
    """在远端开一个终端，依次执行 cmds，返回累计输出。

    base  : https://xxx.container.x-gpu.com（不带末尾斜杠）
    token : Jupyter token
    cmds  : 命令字符串列表
    terminal : 终端号；None = 每次新建一个（避免读到上一次的旧输出）
    """
    if terminal is None:
        terminal = _new_terminal(base, token)
    tid = str(terminal)
    # ⚠️ WS 路径是 `/terminals/websocket/<id>`，**不带** `/api` 前缀。
    #    写成 `/api/terminals/websocket/...` 会 404（实测）。
    ws_url = "%s/terminals/websocket/%s?token=%s" % (
        base.replace("https://", "wss://").replace("http://", "ws://").rstrip("/"),
        tid, token)
    ws = _WS(ws_url, timeout=30)
    out = []
    try:
        for c in cmds:
            ws.send_text(json.dumps(["stdin", c + "\r"]))
            time.sleep(wait)
        # 收尾：读一段时间直到静默
        deadline = time.time() + quiet_seconds
        last = time.time()
        while time.time() < deadline:
            try:
                op, payload = ws.recv()
            except Exception:
                break
            if op == 0x1:
                try:
                    msg = json.loads(payload.decode("utf-8", "replace"))
                except ValueError:
                    continue
                if isinstance(msg, list) and len(msg) > 1 and msg[0] == "stdout":
                    out.append(str(msg[1]))
                    last = time.time()
            if time.time() - last > 4 and out:
                break
    finally:
        ws.close()
    return "".join(out)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("用法: python remote_exec.py <命令>")
        sys.exit(1)
    base = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
    tok = "fzis25xbnet1388rmkg4d1fax8e31kwx"
    print(run_commands(base, tok, sys.argv[1:]))
