# -*- coding: utf-8 -*-
"""Qwen-Image 2.1 文生图 / 图生图（百炼官方 API 主路 + 本地开源 endpoint 备选）。

QWEN_IMAGE_21_CHANNEL_V1

官方同步（默认旧域名，用户只需 Key）：
  POST https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation
也允许自定义 base（含 WorkspaceId 专属 maas.aliyuncs.com 域名）。
OpenAI 兼容备选：{base}/compatible-mode/v1/images/generations
本地：填写 qwen_img_local_endpoint 时走本地，不自动下载权重。

官方请求必须绕过系统代理（Clash 127.0.0.1:7897）。
"""
from __future__ import print_function

import base64
import json
import mimetypes
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

CHANNEL = "qwen_image"
LABEL = "Qwen-Image 2.1"
DEFAULT_BASE = "https://dashscope.aliyuncs.com"
DEFAULT_MODEL = "qwen-image-2.1-turbo"
MODELS = ("qwen-image-2.1-turbo", "qwen-image-2.1-pro")
DASHSCOPE_PATH = "/api/v1/services/aigc/multimodal-generation/generation"
OAI_PATH = "/compatible-mode/v1/images/generations"
DEFAULT_SIZE_DS = "1024*1536"
DEFAULT_SIZE_OAI = "1024x1536"
MAX_REF_IMAGES = 10

MISSING_KEY = (
    "Qwen-Image 2.1 通道未配置完整：请到系统设置 → 模型配置填写百炼 API Key，"
    "或填写本地开源服务地址（不自动下载模型权重）。"
)

# 1x1 PNG，仅用于 dry_run，避免误发付费请求。
_DRY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def cfg(s):
    s = s or {}
    key = str(s.get("qwen_img_api_key") or "").strip()
    base = str(s.get("qwen_img_base_url") or DEFAULT_BASE).strip().rstrip("/")
    model = str(s.get("qwen_img_model") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    local_ep = str(s.get("qwen_img_local_endpoint") or "").strip().rstrip("/")
    protocol = str(s.get("qwen_img_protocol") or "dashscope").strip().lower() or "dashscope"
    if protocol not in ("dashscope", "openai"):
        protocol = "dashscope"
    prompt_extend = bool(s.get("qwen_img_prompt_extend"))
    dry_run = bool(s.get("qwen_img_dry_run") or s.get("mock"))
    return {
        "api_key": key,
        "base_url": base or DEFAULT_BASE,
        "model": model,
        "local_endpoint": local_ep,
        "protocol": protocol,
        "prompt_extend": prompt_extend,
        "watermark": False,
        "dry_run": dry_run,
    }


def official_ready(s):
    return bool(cfg(s).get("api_key"))


def local_ready(s):
    return bool(cfg(s).get("local_endpoint"))


def key_ready(s):
    """可选通道就绪：官方 Key 或本地 endpoint 任一即可。"""
    return official_ready(s) or local_ready(s)


def status_blob(s):
    c = cfg(s)
    return {
        "ready": key_ready(s),
        "official_ready": official_ready(s),
        "local_ready": local_ready(s),
        "model": c.get("model") or "",
        "base_url": c.get("base_url") or "",
        "has_local_endpoint": bool(c.get("local_endpoint")),
        "protocol": c.get("protocol") or "dashscope",
        "dry_run": bool(c.get("dry_run")),
    }


def map_size_dashscope(size=None, aspect=None):
    """映射为百炼 parameters.size：宽*高（星号），默认竖屏 1024*1536。"""
    mapped = _map_size_pair(size, aspect)
    return "%d*%d" % mapped


def map_size_openai(size=None, aspect=None):
    """映射为 OpenAI 兼容 size：宽x高（字母 x）。"""
    mapped = _map_size_pair(size, aspect)
    return "%dx%d" % mapped


def _map_size_pair(size, aspect):
    raw = str(size or "").strip()
    if raw:
        # 2K / 1K / 4K 档：按 9:16 竖屏换算到允许像素范围
        low = raw.lower()
        if low in ("1k", "1K"):
            return (768, 1152)
        if low in ("2k", "2K"):
            return (1024, 1536)
        if low in ("4k", "4K"):
            return (1296, 1944)  # 仍落在 512^2–2048^2 内的 9:16
        m = re.match(r"^\s*(\d+)\s*[xX*×]\s*(\d+)\s*$", raw)
        if m:
            w, h = int(m.group(1)), int(m.group(2))
            return _clamp_wh(w, h)
    asp = str(aspect or "").strip().replace("：", ":")
    if asp in ("9:16", "9/16", "portrait", "竖屏"):
        return (1024, 1536)
    if asp in ("16:9", "16/9", "landscape", "横屏"):
        return (1536, 1024)
    if asp in ("1:1", "1/1", "square", "方形"):
        return (1024, 1024)
    if asp in ("3:4", "3/4"):
        return (960, 1280)
    if asp in ("4:3", "4/3"):
        return (1280, 960)
    return (1024, 1536)


def _clamp_wh(w, h):
    w = max(1, int(w))
    h = max(1, int(h))
    area = w * h
    lo, hi = 512 * 512, 2048 * 2048
    if area < lo or area > hi:
        # 按比例缩放到合法面积，优先贴 1024*1536 量级
        scale = (min(max(area, lo), hi) / float(area)) ** 0.5
        w = max(512, min(2048, int(round(w * scale))))
        h = max(512, min(2048, int(round(h * scale))))
    return (w, h)


def file_to_data_url(path):
    p = os.path.abspath(str(path or ""))
    if not p or not os.path.isfile(p):
        raise ValueError("参考图不存在：%s" % path)
    mime = mimetypes.guess_type(p)[0] or "image/png"
    if mime not in ("image/png", "image/jpeg", "image/jpg", "image/webp", "image/bmp", "image/gif", "image/tiff"):
        mime = "image/png"
    if mime == "image/jpg":
        mime = "image/jpeg"
    with open(p, "rb") as f:
        data = f.read()
    return "data:%s;base64,%s" % (mime, base64.b64encode(data).decode("ascii"))


def normalize_image_item(item):
    """本地路径 / data URL / http(s) URL → 接口可用的 image 字符串。"""
    if not item:
        return None
    if isinstance(item, dict):
        item = item.get("image") or item.get("url") or item.get("path") or ""
    s = str(item).strip()
    if not s:
        return None
    if s.startswith("data:") or s.startswith("http://") or s.startswith("https://"):
        return s
    if os.path.isfile(s):
        return file_to_data_url(s)
    return None


def build_dashscope_body(prompt, size=None, aspect=None, images=None, model=None, prompt_extend=False, watermark=False, seed=None):
    content = []
    refs = []
    for it in (images or []):
        norm = normalize_image_item(it)
        if norm:
            refs.append(norm)
        if len(refs) >= MAX_REF_IMAGES:
            break
    for url in refs:
        content.append({"image": url})
    content.append({"text": str(prompt or "")})
    params = {
        "size": map_size_dashscope(size, aspect),
        "n": 1,
        "prompt_extend": bool(prompt_extend),
        "watermark": bool(watermark),
    }
    if seed is not None:
        try:
            params["seed"] = int(seed) % 2147483648
        except Exception:
            pass
    return {
        "model": str(model or DEFAULT_MODEL),
        "input": {"messages": [{"role": "user", "content": content}]},
        "parameters": params,
    }


def build_openai_body(prompt, size=None, aspect=None, images=None, model=None, prompt_extend=False, watermark=False):
    body = {
        "model": str(model or DEFAULT_MODEL),
        "prompt": str(prompt or ""),
        "size": map_size_openai(size, aspect),
        "n": 1,
        # 12 步曾出「偏软微厚涂」观感（2026-12-26 用户反馈）；18 步细节更实，
        # 单张 ~17s→~24s，26 镜可接受。
        "num_inference_steps": 18,
    }
    refs = []
    for it in (images or []):
        norm = normalize_image_item(it)
        if norm:
            refs.append(norm)
        if len(refs) >= MAX_REF_IMAGES:
            break
    if refs:
        body["image"] = refs if len(refs) > 1 else refs[0]
    # 扩展字段：按文档可关改写与水印
    body["prompt_extend"] = bool(prompt_extend)
    body["watermark"] = bool(watermark)
    return body


def _urlopen(req, timeout=180):
    return _opener.open(req, timeout=timeout)


def _request_json(url, payload, api_key, timeout=180, attempts=3):
    """POST JSON，带分级重试：连接类错误/5xx 重试（隧道抖动、上游瞬断），
    4xx 参数类错误不重试（重试也不会好）。默认 3 次，退避 5s/10s。
    背景：隧道 SSH 偶发 10054/10061，一次抖动就废一镜 —— 必须在请求层兜住。
    """
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_err = ""
    for i in range(max(1, attempts)):
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if api_key:
            headers["Authorization"] = "Bearer %s" % api_key
        req = urllib.request.Request(url, data=data, headers=headers,
                                     method="POST")
        try:
            resp = _urlopen(req, timeout=timeout)
            raw = resp.read()
            code = getattr(resp, "status", None) or resp.getcode()
            try:
                return json.loads(raw.decode("utf-8", "replace")), code
            except Exception:
                raise RuntimeError("Qwen-Image 响应不是 JSON")
        except urllib.error.HTTPError as e:
            err = e.read() if hasattr(e, "read") else b""
            msg = err.decode("utf-8", "replace")[:500]
            if e.code in (500, 502, 503, 504) and i < attempts - 1:
                last_err = "HTTP %s：%s" % (e.code, msg[:120])
                time.sleep(4 * (i + 1))
                continue
            raise RuntimeError("Qwen-Image HTTP %s：%s" % (e.code, msg))
        except Exception as e:
            if i < attempts - 1:
                last_err = "%s: %s" % (type(e).__name__, str(e)[:120])
                time.sleep(5 * (i + 1))
                continue
            raise RuntimeError("Qwen-Image 请求失败：%s" % e)
    raise RuntimeError("Qwen-Image 请求失败（重试 %d 次后）：%s"
                       % (attempts, last_err))


def _extract_image_bytes(obj):
    if obj is None:
        return None
    if isinstance(obj, (bytes, bytearray)):
        return bytes(obj)
    if isinstance(obj, dict):
        # DashScope: output.choices[0].message.content[0].image
        for path in (
            ("output", "choices"),
            ("choices",),
            ("data",),
            ("output", "results"),
        ):
            cur = obj
            ok = True
            for k in path:
                if isinstance(cur, dict) and k in cur:
                    cur = cur[k]
                else:
                    ok = False
                    break
            if ok and isinstance(cur, list) and cur:
                got = _extract_image_bytes(cur[0])
                if got:
                    return got
        for k in ("image", "url", "b64_json", "image_base64", "output"):
            if k in obj:
                got = _extract_image_bytes(obj[k])
                if got:
                    return got
        # message.content list
        msg = (obj.get("message") or {}) if isinstance(obj.get("message"), dict) else {}
        content = msg.get("content")
        if isinstance(content, list):
            for it in content:
                got = _extract_image_bytes(it)
                if got:
                    return got
        return None
    if isinstance(obj, list):
        for it in obj:
            got = _extract_image_bytes(it)
            if got:
                return got
        return None
    s = str(obj).strip()
    if not s:
        return None
    if s.startswith("data:image"):
        try:
            return base64.b64decode(s.split(",", 1)[1])
        except Exception:
            return None
    if re.fullmatch(r"[A-Za-z0-9+/=\s]+", s) and len(s) > 200:
        try:
            return base64.b64decode(s)
        except Exception:
            pass
    if s.startswith("http://") or s.startswith("https://"):
        req = urllib.request.Request(s, method="GET")
        resp = _urlopen(req, timeout=120)
        return resp.read()
    return None


LAST_GATEWAY_FILE = ""  # 最近一次网关响应附带的云端产物句柄（i2v 免重传用）


def _stash_gateway_handle(obj):
    """网关在响应 item 里附 gateway_file 时记下句柄（仅自托管网关会带）。"""
    global LAST_GATEWAY_FILE
    try:
        for it in (obj.get("data") or []) if isinstance(obj, dict) else []:
            gf = str((it or {}).get("gateway_file") or "").strip()
            if gf:
                LAST_GATEWAY_FILE = gf
                return
    except Exception:
        pass


def generate_image(settings, prompt, size=None, aspect=None, images=None, seed=None, negative_prompt=None):
    """生成一张图，返回 PNG/JPEG 字节。缺 Key/本地地址时抛出中文错误。不自动下载权重。

    negative_prompt 仅 3.0 系列支持，2.1 默认忽略。
    """
    c = cfg(settings)
    if c.get("dry_run"):
        return _DRY_PNG
    if not key_ready(settings):
        raise RuntimeError(MISSING_KEY)
    images = list(images or [])
    use_local = local_ready(settings)
    if use_local:
        base = c["local_endpoint"]
        # 本地转发：优先 OpenAI 兼容，其次 DashScope 形态
        url_oai = base if base.endswith("/images/generations") else (base + "/v1/images/generations")
        body = build_openai_body(prompt, size=size, aspect=aspect, images=images, model=c["model"], prompt_extend=c["prompt_extend"], watermark=False)
        obj, _code = _request_json(url_oai, body, c.get("api_key") or "local", timeout=300)
        _stash_gateway_handle(obj)
        raw = _extract_image_bytes(obj)
        if not raw:
            raise RuntimeError("本地 Qwen-Image 未返回图片")
        return raw

    if c.get("protocol") == "openai":
        url = c["base_url"] + OAI_PATH
        body = build_openai_body(prompt, size=size, aspect=aspect, images=images, model=c["model"], prompt_extend=c["prompt_extend"], watermark=False)
    else:
        url = c["base_url"] + DASHSCOPE_PATH
        body = build_dashscope_body(
            prompt, size=size, aspect=aspect, images=images, model=c["model"],
            prompt_extend=c["prompt_extend"], watermark=False, seed=seed,
        )
        # 2.1 不传 negative_prompt；3.0 才支持。若用户强行选了 3.0 再带上。
        if negative_prompt and "qwen-image-3" in str(c["model"]):
            body.setdefault("parameters", {})["negative_prompt"] = str(negative_prompt)
    obj, _code = _request_json(url, body, c["api_key"], timeout=180)
    _stash_gateway_handle(obj)
    raw = _extract_image_bytes(obj)
    if not raw:
        raise RuntimeError("Qwen-Image 未返回图片")
    return raw
