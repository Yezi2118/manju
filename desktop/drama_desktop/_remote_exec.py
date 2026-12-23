"""通过 Jupyter kernel 在远端执行命令（临时工具）。

用法：python _remote_exec.py <kernel_id> <代码文件路径> [超时秒]
"""
import json
import ssl
import sys
import time
import uuid

import websocket

BASE = "https://1o28zwtvwg1i88ct-8888.container.x-gpu.com"
TOK = "fzis25xbnet1388rmkg4d1fax8e31kwx"


def run(kid, code, timeout=120):
    ws_url = "%s/api/kernels/%s/channels?token=%s" % (
        BASE.replace("https://", "wss://"), kid, TOK)
    ws = websocket.create_connection(
        ws_url, timeout=timeout, sslopt={"cert_reqs": ssl.CERT_NONE})
    msg_id = uuid.uuid4().hex
    ws.send(json.dumps({
        "header": {"msg_id": msg_id, "username": "drama",
                   "msg_type": "execute_request", "version": "5.3"},
        "parent_header": {}, "metadata": {},
        "content": {"code": code, "silent": False, "store_history": False,
                    "user_expressions": {}, "allow_stdin": False,
                    "stop_on_error": True},
        "channel": "shell",
    }))
    out, err = [], []
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            raw = ws.recv()
        except Exception:
            break
        if not raw:
            break
        m = json.loads(raw)
        t = m.get("msg_type") or (m.get("header") or {}).get("msg_type")
        c = m.get("content") or {}
        if t == "stream":
            (out if c.get("name") == "stdout" else err).append(c.get("text", ""))
        elif t in ("execute_result", "display_data"):
            out.append((c.get("data") or {}).get("text/plain", ""))
        elif t == "error":
            err.append("\n".join(c.get("traceback") or []) or c.get("evalue", ""))
        elif t == "execute_reply":
            break
    ws.close()
    return "".join(out), "".join(err)


if __name__ == "__main__":
    kid = sys.argv[1]
    code = open(sys.argv[2], encoding="utf-8").read()
    timeout = float(sys.argv[3]) if len(sys.argv) > 3 else 120
    o, e = run(kid, code, timeout)
    sys.stdout.write(o)
    if e:
        sys.stdout.write("\n--- STDERR ---\n" + e[:4000])
