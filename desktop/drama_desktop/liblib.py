# -*- coding: utf-8 -*-
"""LiblibAI 官方 OpenAPI 客户端 —— 文生图（WebUI text2img）。

鉴权：AccessKey + SecretKey → HMAC-SHA1
  Signature = urlsafe_b64(HMAC-SHA1(SK, "{apiPath}&{timestampMs}&{nonce}")).rstrip("=")
  Query: AccessKey / Signature / Timestamp / SignatureNonce

端点（base 默认 https://openapi.liblibai.cloud）：
  POST /api/generate/webui/text2img
  POST /api/generate/webui/status

设计原则（与 jimeng.py / kling.py / doubao.py 对齐）：
* 缺 Key 时抛清晰中文错，绝不静默改道扣别家额度。
* dry_run / mock 路径不发付费请求。
* 密钥绝不写入日志原文。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import random
import string
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

DEFAULT_BASE = "https://openapi.liblibai.cloud"
# 官方 Java SDK 示例常用模板；用户可在设置覆盖
DEFAULT_TEMPLATE_UUID = "6f7c4652458d4802969f8d089cf5b91f"
TEXT2IMG_PATH = "/api/generate/webui/text2img"
STATUS_PATH = "/api/generate/webui/status"

MISSING_KEY = (
    "请先在设置填写 Liblib AccessKey/SecretKey。\n"
    "→ 全局设置「出图设置」→ 通道选「LiblibAI」，粘贴 AK/SK 并保存；\n"
    "→ 开放平台：https://www.liblib.art/apis\n"
    "→ Base 默认 https://openapi.liblibai.cloud"
)

MISSING_TEMPLATE = (
    "Liblib 通道缺 templateUuid。\n"
    "→ 全局设置填写 liblib_template_uuid（工作流/应用开放 API 页可见）；\n"
    "→ 或保留默认星流示例模板后再测。"
)

_ASPECT_WH = {
    "1:1": (1024, 1024),
    "16:9": (1280, 720),
    "9:16": (720, 1280),
    "4:3": (1152, 864),
    "3:4": (864, 1152),
    "3:2": (1216, 832),
    "2:3": (832, 1216),
}


class LiblibError(RuntimeError):
    """用户可读的 Liblib API 错误。"""


def _mask(key: str) -> str:
    k = str(key or "")
    if not k:
        return ""
    if len(k) <= 8:
        return "***"
    return k[:4] + "…" + k[-4:]


def cfg(s=None) -> dict:
    s = s or {}
    env_ak = os.environ.get("LIBLIB_ACCESS_KEY") or os.environ.get("LIBLIBAI_ACCESS_KEY") or ""
    env_sk = os.environ.get("LIBLIB_SECRET_KEY") or os.environ.get("LIBLIBAI_SECRET_KEY") or ""
    ak = str(s.get("liblib_access_key") or env_ak or "").strip()
    sk = str(s.get("liblib_secret_key") or env_sk or "").strip()
    base = str(s.get("liblib_base_url") or DEFAULT_BASE).strip().rstrip("/") or DEFAULT_BASE
    tmpl = str(s.get("liblib_template_uuid") or DEFAULT_TEMPLATE_UUID).strip()
    dry = bool(
        s.get("mock")
        or str(s.get("liblib_dry_run") or "").strip().lower() in ("1", "true", "yes", "on")
        or str(os.environ.get("LIBLIB_DRY_RUN") or "").strip().lower() in ("1", "true", "yes", "on")
    )
    return {
        "access_key": ak,
        "secret_key": sk,
        "base_url": base,
        "template_uuid": tmpl,
        "dry_run": dry,
    }


def key_ready(s=None) -> bool:
    c = cfg(s)
    return bool(c["access_key"] and c["secret_key"])


def require_key(s=None) -> dict:
    c = cfg(s)
    if not c["access_key"] or not c["secret_key"]:
        if not c["dry_run"]:
            raise LiblibError(MISSING_KEY)
    return c


def _nonce(n=16) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(random.choice(alphabet) for _ in range(n))


def _sign(secret_key: str, api_path: str, timestamp_ms: int, nonce: str) -> str:
    data = "%s&%s&%s" % (api_path, timestamp_ms, nonce)
    dig = hmac.new(secret_key.encode("utf-8"), data.encode("utf-8"), hashlib.sha1).digest()
    return base64.urlsafe_b64encode(dig).rstrip(b"=").decode("utf-8")


def _signed_url(c: dict, api_path: str) -> str:
    ts = int(time.time() * 1000)
    nonce = str(uuid.uuid1())
    sig = _sign(c["secret_key"], api_path, ts, nonce)
    q = urllib.parse.urlencode({
        "AccessKey": c["access_key"],
        "Signature": sig,
        "Timestamp": str(ts),
        "SignatureNonce": nonce,
    })
    return c["base_url"].rstrip("/") + api_path + "?" + q


def _opener(url: str):
    """官方大陆 API 一律直连，不走 Clash 等系统/环境代理。"""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _http_json(c: dict, api_path: str, body: dict, timeout=120) -> dict:
    url = _signed_url(c, api_path)
    payload = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "drama-desktop-liblib/1.0",
    }
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with _opener(url).open(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
        return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        body_txt = ""
        try:
            body_txt = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        raise LiblibError(_explain_http(e.code, body_txt, api_path))
    except LiblibError:
        raise
    except Exception as e:
        raise LiblibError("请求 Liblib API 失败（%s）：%s" % (api_path, e))


def _explain_http(code: int, raw: str, api_path: str) -> str:
    low = (raw or "").lower()
    if code in (401, 403):
        return (
            "Liblib 鉴权失败（HTTP %d，%s）。\n"
            "→ 检查 AccessKey/SecretKey 是否正确、有无多余空格；\n"
            "→ 原文：%s" % (code, api_path, (raw or "")[:220])
        )
    if code == 429:
        return "Liblib 限流（HTTP 429）。稍后再试。原文：%s" % (raw or "")[:220]
    if any(x in low for x in ("insufficient", "balance", "quota", "积分", "余额", "额度")):
        return "Liblib 拒绝：积分或额度不足（HTTP %d）。原文：%s" % (code, (raw or "")[:220])
    return "Liblib HTTP %d（%s）：%s" % (code, api_path, (raw or "")[:300])


def _check_biz(resp: dict, what: str) -> dict:
    if not isinstance(resp, dict):
        raise LiblibError("Liblib %s返回非对象：%s" % (what, type(resp).__name__))
    code = resp.get("code")
    if code not in (0, "0", None):
        raise LiblibError(
            "Liblib %s失败：code=%s msg=%s"
            % (what, code, str(resp.get("msg") or resp.get("message") or "")[:220])
        )
    data = resp.get("data")
    return data if isinstance(data, dict) else (resp if isinstance(resp, dict) else {})


def _parse_size(size=None, aspect=None):
    sz = str(size or "").strip().lower().replace("×", "x").replace("*", "x")
    if "x" in sz:
        try:
            w, h = [int(x) for x in sz.split("x", 1)]
            if 64 <= w <= 4096 and 64 <= h <= 4096:
                return w, h
        except Exception:
            pass
    a = str(aspect or "1:1").strip()
    return _ASPECT_WH.get(a, _ASPECT_WH["1:1"])


def _stub_png() -> bytes:
    return base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )


def create_text2img(s, prompt: str, size=None, aspect=None, seed=None,
                    negative_prompt: str = "", steps=None, cfg=None,
                    sampler=None, img_count=1, **_extra) -> str:
    """提交文生图，返回 generateUuid。"""
    c = require_key(s)
    if c["dry_run"]:
        return "dry-run-liblib-%s" % int(time.time())
    if not c["template_uuid"]:
        raise LiblibError(MISSING_TEMPLATE)
    w, h = _parse_size(size, aspect)
    try:
        seed_i = int(seed) if seed is not None and str(seed).strip() != "" else -1
    except Exception:
        seed_i = -1
    try:
        steps_i = int(steps) if steps is not None else int(s.get("img_steps") or 30)
    except Exception:
        steps_i = 30
    try:
        cfg_f = float(cfg) if cfg is not None else float(s.get("img_cfg") or 7)
    except Exception:
        cfg_f = 7.0
    try:
        n = max(1, min(4, int(img_count or 1)))
    except Exception:
        n = 1
    gen = {
        "prompt": str(prompt or "").strip(),
        "negativePrompt": str(negative_prompt or "").strip(),
        "width": w,
        "height": h,
        "imgCount": n,
        "steps": steps_i,
        "cfgScale": cfg_f,
        "seed": seed_i,
    }
    if sampler is not None and str(sampler).strip() != "":
        try:
            gen["sampler"] = int(sampler)
        except Exception:
            pass
    body = {
        "templateUuid": c["template_uuid"],
        "generateParams": gen,
    }
    resp = _http_json(c, TEXT2IMG_PATH, body)
    data = _check_biz(resp, "提交文生图")
    uid = data.get("generateUuid") or data.get("generate_uuid") or ""
    if not uid:
        raise LiblibError("Liblib 提交成功但无 generateUuid：%s" % json.dumps(resp, ensure_ascii=False)[:280])
    return str(uid)


def poll_status(s, generate_uuid: str, timeout: int = 300, interval: float = 3.0) -> dict:
    c = require_key(s)
    if c["dry_run"] or str(generate_uuid).startswith("dry-run"):
        return {"generateStatus": 5, "images": [{"imageUrl": "dry-run"}]}
    deadline = time.time() + max(30, int(timeout))
    last = {}
    while time.time() < deadline:
        resp = _http_json(c, STATUS_PATH, {"generateUuid": generate_uuid})
        data = _check_biz(resp, "查询状态")
        last = data if isinstance(data, dict) else {}
        st = last.get("generateStatus")
        # 官方：5=成功；部分文档亦用 3
        if st in (5, 3, "5", "3"):
            return last
        if st in (6, 7, "6", "7"):  # 失败 / 超时类
            raise LiblibError(
                "Liblib 生图失败 generateStatus=%s msg=%s"
                % (st, str(last.get("generateMsg") or last.get("msg") or "")[:220])
            )
        time.sleep(max(1.0, float(interval)))
    raise LiblibError("Liblib 轮询超时（%ss），末状态：%s" % (timeout, json.dumps(last, ensure_ascii=False)[:240]))


def _image_urls(done: dict):
    out = []
    if not isinstance(done, dict):
        return out
    imgs = done.get("images") or done.get("imageList") or []
    if isinstance(imgs, list):
        for it in imgs:
            if isinstance(it, str) and it.startswith("http"):
                out.append(it)
            elif isinstance(it, dict):
                u = it.get("imageUrl") or it.get("url") or it.get("image_url") or ""
                if isinstance(u, str) and u.startswith("http"):
                    out.append(u)
    return out


def _fetch_bytes(url: str, timeout=180) -> bytes:
    headers = {"User-Agent": "drama-desktop-liblib/1.0"}
    req = urllib.request.Request(url, headers=headers)
    with _opener(url).open(req, timeout=timeout) as r:
        return r.read()


def generate_image(s, prompt: str, size=None, aspect=None, seed=None,
                   negative_prompt: str = "", timeout: int = 300, **kwargs) -> bytes:
    """提交 + 轮询 + 下载首张图字节。dry_run 返回 1×1 PNG stub。"""
    c = require_key(s)
    if c["dry_run"]:
        return _stub_png()
    uid = create_text2img(
        s, prompt, size=size, aspect=aspect, seed=seed,
        negative_prompt=negative_prompt,
        steps=kwargs.get("steps"), cfg=kwargs.get("cfg"),
        sampler=kwargs.get("sampler"), img_count=kwargs.get("img_count") or 1,
    )
    done = poll_status(s, uid, timeout=timeout)
    urls = _image_urls(done)
    if urls:
        if urls[0] == "dry-run":
            return _stub_png()
        return _fetch_bytes(urls[0])
    raise LiblibError(
        "Liblib 出图成功但无 imageUrl：%s" % json.dumps(done, ensure_ascii=False)[:280]
    )


def status_blob(s=None) -> dict:
    c = cfg(s)
    return {
        "ready": key_ready(s),
        "base_url": c["base_url"],
        "template_uuid_set": bool(c["template_uuid"]),
        "access_key_set": bool(c["access_key"]),
        "secret_key_set": bool(c["secret_key"]),
        "dry_run": c["dry_run"],
        "access_key_mask": _mask(c["access_key"]),
    }
