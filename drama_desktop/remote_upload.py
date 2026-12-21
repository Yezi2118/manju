# -*- coding: utf-8 -*-
"""把本地文件上传到云服务器（走 Jupyter 的 /api/contents 接口）。"""
import json
import ssl
import sys
import urllib.parse
import urllib.request


def upload(base, token, local_path, remote_path):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with open(local_path, "rb") as f:
        text = f.read().decode("utf-8")
    # Jupyter 的 contents API 用 JSON 传文本内容
    body = json.dumps({
        "type": "file",
        "format": "text",
        "content": text,
    }).encode("utf-8")
    u = "%s/api/contents%s?token=%s" % (
        base.rstrip("/"), urllib.parse.quote(remote_path, safe="/"), token)
    req = urllib.request.Request(u, data=body, method="PUT",
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
        return r.status


if __name__ == "__main__":
    base = sys.argv[1]
    tok = sys.argv[2]
    local = sys.argv[3]
    remote = sys.argv[4]
    print("HTTP", upload(base, tok, local, remote), "->", remote)
