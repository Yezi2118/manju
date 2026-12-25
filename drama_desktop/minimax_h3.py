# -*- coding: utf-8 -*-
"""MiniMax H3 视频生成（国内官方 API 主路 + 本地开源 endpoint 备选）。

MINIMAX_H3_CHANNEL_V1

国内默认：
  POST https://api.minimax.cn/v2/video_generation
  GET  https://api.minimax.cn/v2/query/video_generation/{task_id}
国际备选 base：https://api.minimax.io ；也允许设置为 https://api.minimaxi.com。
本地：填写 minimax_h3_local_endpoint 时走本地，不自动下载权重。

本地镜图以 data:image/<fmt>;base64,... 作为首帧（官方同时支持公网 URL / mm_file://）。
官方请求必须绕过系统代理。
"""
from __future__ import print_function

import base64
import json
import mimetypes
import os
import time
import urllib.error
import urllib.parse
import urllib.request

CHANNEL = "minimax_h3"
LABEL = "MiniMax H3"
DEFAULT_BASE = "https://api.minimax.cn"
DEFAULT_MODEL = "MiniMax-H3"
MODELS = ("MiniMax-H3", "MiniMax-H3-Highspeed", "MiniMax-H3-Lite", "MiniMax-H3-Max")
DEFAULT_RESOLUTION = "768P"
CREATE_PATH = "/v2/video_generation"
QUERY_PATH = "/v2/query/video_generation/"

MISSING_KEY = (
    "MiniMax H3 通道未配置完整：请到系统设置 → 模型配置填写 MiniMax API Key，"
    "或填写本地开源服务地址（不自动下载模型权重）。"
)
MISSING_FRAME = (
    "MiniMax H3 图生视频需要已有分镜图作为首帧。"
    "请先跑「区二 · 逐镜出图」。"
)

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def cfg(s):
    s = s or {}
    key = str(s.get("minimax_api_key") or "").strip()
    base = str(s.get("minimax_base_url") or DEFAULT_BASE).strip().rstrip("/")
    model = str(s.get("minimax_h3_model") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    local_ep = str(s.get("minimax_h3_local_endpoint") or "").strip().rstrip("/")
    resolution = str(s.get("minimax_h3_resolution") or DEFAULT_RESOLUTION).strip() or DEFAULT_RESOLUTION
    if resolution.upper() not in ("768P", "2K"):
        resolution = DEFAULT_RESOLUTION
    else:
        resolution = resolution.upper() if resolution.upper() == "2K" else "768P"
    dry_run = bool(s.get("minimax_h3_dry_run") or s.get("mock"))
    return {
        "api_key": key,
        "base_url": base or DEFAULT_BASE,
        "model": model,
        "local_endpoint": local_ep,
        "resolution": resolution,
        "dry_run": dry_run,
    }


def official_ready(s):
    return bool(cfg(s).get("api_key"))


def local_ready(s):
    return bool(cfg(s).get("local_endpoint"))


def key_ready(s):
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
        "resolution": c.get("resolution") or DEFAULT_RESOLUTION,
        "dry_run": bool(c.get("dry_run")),
    }


def clamp_duration(seconds):
    try:
        d = int(round(float(seconds)))
    except Exception:
        d = 5
    if d < 4:
        d = 4
    if d > 15:
        d = 15
    return d


def file_to_data_url(path):
    p = os.path.abspath(str(path or ""))
    if not p or not os.path.isfile(p):
        raise ValueError("首帧图不存在：%s" % path)
    mime = mimetypes.guess_type(p)[0] or "image/png"
    if mime == "image/jpg":
        mime = "image/jpeg"
    if mime not in ("image/png", "image/jpeg", "image/webp", "image/heic", "image/heif"):
        mime = "image/png"
    with open(p, "rb") as f:
        data = f.read()
    # 请求体上限 64MB；base64 放大约 33%，过大则报错提示改分辨率/压缩
    if len(data) > 20 * 1024 * 1024:
        raise RuntimeError("首帧图过大（>20MB），请先压缩后再走 MiniMax H3")
    return "data:%s;base64,%s" % (mime, base64.b64encode(data).decode("ascii"))


def normalize_image_url(image):
    if not image:
        return None
    s = str(image).strip()
    if not s:
        return None
    if s.startswith("data:") or s.startswith("http://") or s.startswith("https://") or s.startswith("mm_file://"):
        return s
    if os.path.isfile(s):
        return file_to_data_url(s)
    return s


def build_create_body(prompt, image=None, duration=5, resolution=None, ratio=None, model=None, gateway_file=None):
    """构造创建任务请求体（不发网）。i2v 默认 ratio=adaptive；纯文生视频用 9:16。

    gateway_file：云机网关侧已留存的出图句柄（gw_xxx.png）。带它时首帧不回传本机、
    也不再上行——网关在云端直接取文件，本机指令流量降到 KB 级。
    """
    content = [{"type": "text", "text": str(prompt or "")}]
    img_url = normalize_image_url(image) if image else None
    if gateway_file:
        img_url = "gateway:" + str(gateway_file)
    if img_url:
        content.append({
            "type": "image_url",
            "image_url": {"url": img_url},
            "role": "first_frame",
        })
        if not ratio:
            ratio = "adaptive"
    else:
        if not ratio:
            ratio = "9:16"
        if ratio == "adaptive":
            # 文生视频 ratio 必填且不能为 adaptive
            ratio = "9:16"
    body = {
        "model": str(model or DEFAULT_MODEL),
        "content": content,
        "duration": clamp_duration(duration),
        "resolution": resolution or DEFAULT_RESOLUTION,
    }
    if ratio:
        body["ratio"] = ratio
    return body


def _urlopen(req, timeout=60):
    return _opener.open(req, timeout=timeout)


def _http_json(method, url, payload=None, api_key="", timeout=60):
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer %s" % api_key
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        resp = _urlopen(req, timeout=timeout)
        raw = resp.read()
        code = getattr(resp, "status", None) or resp.getcode()
    except urllib.error.HTTPError as e:
        err = e.read() if hasattr(e, "read") else b""
        msg = err.decode("utf-8", "replace")[:500]
        raise RuntimeError("MiniMax H3 HTTP %s：%s" % (e.code, msg))
    except Exception as e:
        raise RuntimeError("MiniMax H3 请求失败：%s" % e)
    try:
        return json.loads(raw.decode("utf-8", "replace")), code
    except Exception:
        raise RuntimeError("MiniMax H3 响应不是 JSON")


def _download_bytes(url, api_key=""):
    headers = {}
    if api_key:
        headers["Authorization"] = "Bearer %s" % api_key
    req = urllib.request.Request(url, headers=headers, method="GET")
    resp = _urlopen(req, timeout=180)
    return resp.read()


def _parse_task_id(obj):
    if not isinstance(obj, dict):
        return ""
    if obj.get("task_id"):
        return str(obj.get("task_id"))
    task = obj.get("task") or {}
    if isinstance(task, dict) and task.get("id"):
        return str(task.get("id"))
    if isinstance(task, dict) and task.get("task_id"):
        return str(task.get("task_id"))
    return ""


def _parse_status(obj):
    if not isinstance(obj, dict):
        return "", obj
    task = obj.get("task") if isinstance(obj.get("task"), dict) else obj
    status = str(task.get("status") or obj.get("status") or "").strip().lower()
    return status, task


def _parse_video_url(task):
    if not isinstance(task, dict):
        return ""
    content = task.get("content") if isinstance(task.get("content"), dict) else {}
    url = content.get("url") or task.get("video_url") or task.get("file_url") or ""
    return str(url or "").strip()


def generate_video(settings, prompt, image=None, duration=5, ratio=None, resolution=None, poll_interval=10, poll_timeout=900, gateway_file=None):
    """创建并轮询 H3 视频任务，返回 MP4 字节。dry_run 不发网。"""
    c = cfg(settings)
    if c.get("dry_run"):
        # 最小合法-ish 占位，仅供通路测试
        return b"FAKE_MINIMAX_H3_DRY_RUN"
    if not key_ready(settings):
        raise RuntimeError(MISSING_KEY)
    if image and not (str(image).startswith("http") or str(image).startswith("data:") or str(image).startswith("mm_file://") or os.path.isfile(str(image))):
        raise RuntimeError(MISSING_FRAME)
    body = build_create_body(
        prompt, image=image, duration=duration,
        resolution=resolution or c["resolution"],
        ratio=ratio, model=c["model"], gateway_file=gateway_file,
    )
    if local_ready(settings):
        base = c["local_endpoint"]
        create_url = base + CREATE_PATH if not base.endswith(CREATE_PATH) else base
        query_base = base
        key = c.get("api_key") or "local"
    else:
        create_url = c["base_url"] + CREATE_PATH
        query_base = c["base_url"]
        key = c["api_key"]
    obj, _code = _http_json("POST", create_url, body, api_key=key, timeout=600)  # 24G 首帧 base64 上行过代理需 >60s
    task_id = _parse_task_id(obj)
    if not task_id:
        # 有的本地实现同步返回视频
        raw = None
        if isinstance(obj, dict):
            url = _parse_video_url(obj.get("task") if isinstance(obj.get("task"), dict) else obj)
            if url:
                raw = _download_bytes(url, api_key=key)
        if raw:
            return raw
        raise RuntimeError("MiniMax H3 未返回 task_id")
    deadline = time.time() + max(30, int(poll_timeout or 900))
    interval = max(5, int(poll_interval or 10))
    last = obj
    while time.time() < deadline:
        time.sleep(interval)
        qurl = query_base + QUERY_PATH + urllib.parse.quote(str(task_id))
        last, _c = _http_json("GET", qurl, None, api_key=key, timeout=60)
        status, task = _parse_status(last)
        if status in ("succeeded", "success", "ok", "finished", "done"):
            url = _parse_video_url(task)
            if not url:
                raise RuntimeError("MiniMax H3 任务成功但没有成片地址")
            return _download_bytes(url, api_key=key)
        if status in ("failed", "cancelled", "canceled", "error"):
            err = ""
            if isinstance(task, dict):
                err = str(task.get("error") or task.get("message") or "")[:300]
            raise RuntimeError("MiniMax H3 生成失败：%s %s" % (status, err))
    raise RuntimeError("MiniMax H3 等待超时（task_id=%s）" % task_id)


def generate_i2v(settings, image, prompt="", duration=5, ratio="adaptive", resolution=None, gateway_file=None):
    if not image and not gateway_file:
        raise RuntimeError(MISSING_FRAME)
    return generate_video(settings, prompt, image=image, duration=duration, ratio=ratio or "adaptive", resolution=resolution, gateway_file=gateway_file)
