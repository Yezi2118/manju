# -*- coding: utf-8 -*-
import os, sys, urllib.request
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")

os.environ["HTTPS_PROXY"] = "http://127.0.0.1:7897"
os.environ["https_proxy"] = "http://127.0.0.1:7897"
os.environ["HTTP_PROXY"] = "http://127.0.0.1:7897"
os.environ["http_proxy"] = "http://127.0.0.1:7897"

bare = urllib.request.build_opener()
bare_proxies = {}
for h in bare.handlers:
    if isinstance(h, urllib.request.ProxyHandler):
        bare_proxies = dict(h.proxies)
print("bare proxies", bare_proxies)
assert bare_proxies.get("https") or bare_proxies.get("http"), bare_proxies

import doubao, jimeng, kling, liblib

def proxy_map(op):
    out = {}
    for h in op.handlers:
        if isinstance(h, urllib.request.ProxyHandler):
            out.update({k: v for k, v in (h.proxies or {}).items() if v})
    return out

def assert_direct(mod, url):
    proxies = proxy_map(mod._opener(url))
    assert not proxies, (mod.__name__, proxies)
    print("OK", mod.__name__, "direct")

assert_direct(doubao, "https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks")
assert_direct(jimeng, "https://visual.volcengineapi.com/")
assert_direct(kling, "https://api.klingai.com/v1/videos")
assert_direct(liblib, "https://openapi.liblibai.cloud/api/generate")
print("ALL_PASS")
