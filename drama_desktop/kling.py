# -*- coding: utf-8 -*-
"""可灵（Kling）官方开放平台客户端 —— 图生视频 / 可选文生视频。

中国站标准鉴权：AccessKey + SecretKey → HS256 JWT（Bearer）。
可选：kling_api_key 直接 Bearer（新式新加坡风格）。

设计原则（与 doubao.py 对齐）：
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
import time
import urllib.error
import urllib.request

DEFAULT_BASE = "https://api.klingai.com"
DEFAULT_MODEL = "kling-v1-6"
DEFAULT_MODE = "std"
DEFAULT_DURATION = "5"

MISSING_KEY = (
    "请先在设置填写可灵 AccessKey/SecretKey。\n"
    "→ 全局设置「出视频设置」→ 视频通道选「可灵官方」，粘贴 AccessKey / SecretKey 并保存；\n"
    "→ 或填写可选的 kling_api_key（Bearer API Key）；\n"
    "→ 控制台：https://klingai.com/document-api/guides/get-started/overview"
)


class KlingError(RuntimeError):
    """用户可读的可灵官方 API 错误。"""


def _mask(key: str) -> str:
    k = str(key or "")
    if not k:
        return ""
    if len(k) <= 8:
        return "***"
    return k[:4] + "…" + k[-4:]


def cfg(s=None) -> dict:
    """从 settings / 环境变量归一可灵配置（不改入参）。"""
    s = s or {}
    env_ak = os.environ.get("KLING_ACCESS_KEY") or ""
    env_sk = os.environ.get("KLING_SECRET_KEY") or ""
    env_api = os.environ.get("KLING_API_KEY") or ""
    ak = str(s.get("kling_access_key") or env_ak or "").strip()
    sk = str(s.get("kling_secret_key") or env_sk or "").strip()
    api_key = str(s.get("kling_api_key") or env_api or "").strip()
    base = str(s.get("kling_base_url") or DEFAULT_BASE).strip().rstrip("/") or DEFAULT_BASE
    model = str(s.get("kling_model") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    mode = str(s.get("kling_mode") or DEFAULT_MODE).strip().lower() or DEFAULT_MODE
    if mode not in ("std", "pro"):
        mode = DEFAULT_MODE
    dur_raw = str(s.get("kling_duration") or s.get("vid_duration") or DEFAULT_DURATION).strip()
    if dur_raw not in ("5", "10"):
        try:
            di = int(float(dur_raw))
            dur_raw = "10" if di >= 8 else "5"
        except Exception:
            dur_raw = DEFAULT_DURATION
    dry = bool(
        s.get("mock")
        or str(s.get("kling_dry_run") or "").strip().lower() in ("1", "true", "yes", "on")
        or str(os.environ.get("KLING_DRY_RUN") or "").strip().lower() in ("1", "true", "yes", "on")
    )
    return {
        "access_key": ak,
        "secret_key": sk,
        "api_key": api_key,
        "base_url": base,
        "model": model,
        "mode": mode,
        "duration": dur_raw,
        "dry_run": dry,
    }


def key_ready(s=None) -> bool:
    c = cfg(s)
    if c["api_key"]:
        return True
    return bool(c["access_key"] and c["secret_key"])


def require_key(s=None) -> dict:
    c = cfg(s)
    if not key_ready(s) and not c["dry_run"]:
        raise KlingError(MISSING_KEY)
    return c


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def encode_jwt_hs256(access_key: str, secret_key: str, ttl: int = 1800) -> str:
    """HS256 JWT：header alg/typ；payload iss=AK, exp=now+1800, nbf=now-5。

    Prefer PyJWT when available；否则纯 stdlib hmac。永不打印 token。
    """
    ak = str(access_key or "").strip()
    sk = str(secret_key or "").strip()
    if not ak or not sk:
        raise KlingError(MISSING_KEY)
    now = int(time.time())
    headers = {"alg": "HS256", "typ": "JWT"}
    payload = {"iss": ak, "exp": now + int(ttl or 1800), "nbf": now - 5}
    try:
        import jwt  # PyJWT
        tok = jwt.encode(payload, sk, algorithm="HS256", headers=headers)
        return tok if isinstance(tok, str) else tok.decode("ascii")
    except Exception:
        pass
    h = _b64url(json.dumps(headers, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    p = _b64url(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    signing = (h + "." + p).encode("ascii")
    sig = hmac.new(sk.encode("utf-8"), signing, hashlib.sha256).digest()
    return h + "." + p + "." + _b64url(sig)


def _auth_header(c: dict) -> str:
    """Authorization Bearer：优先直连 API Key；否则 JWT(AK/SK)。每次请求新签。"""
    if c.get("api_key"):
        return "Bearer " + str(c["api_key"]).strip()
    tok = encode_jwt_hs256(c.get("access_key") or "", c.get("secret_key") or "")
    return "Bearer " + tok


def _opener(url: str):
    """官方大陆 API 一律直连，不走 Clash 等系统/环境代理。"""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _http_json(method: str, url: str, c: dict, payload=None, timeout=120):
    data = None
    headers = {
        "Authorization": _auth_header(c),
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "drama-desktop-kling/1.0",
    }
    if method.upper() != "GET":
        data = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    try:
        with _opener(url).open(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
        return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        raise KlingError(_explain_http(e.code, body, url))
    except KlingError:
        raise
    except Exception as e:
        raise KlingError("请求可灵官方 API 失败：%s" % e)


def _explain_http(code: int, raw: str, url: str) -> str:
    low = (raw or "").lower()
    if code in (401, 403):
        return (
            "可灵鉴权失败（HTTP %d）。\n"
            "→ 检查 AccessKey/SecretKey 或 API Key 是否正确、有无多余空格。\n"
            "→ 原文：%s" % (code, (raw or "")[:220])
        )
    if code == 404:
        return (
            "可灵路径不存在（HTTP 404）：%s\n"
            "→ 确认 base_url（默认 https://api.klingai.com；国内也可试 https://api-beijing.klingai.com）"
            % (url,)
        )
    if code == 429:
        return "可灵限流（HTTP 429）。稍后再试。原文：%s" % (raw or "")[:220]
    if any(x in low for x in ("insufficient", "balance", "quota", "billing", "credit", "余额", "额度")):
        return "可灵拒绝：账户余额或额度不足（HTTP %d）。原文：%s" % (code, (raw or "")[:220])
    return "可灵 HTTP %d：%s" % (code, (raw or "")[:300])


def _strip_data_url(image: str) -> str:
    """官方要求 base64 不含 data-url 前缀；https URL 原样。"""
    s = str(image or "").strip()
    if not s:
        return ""
    if s.startswith("data:") and "," in s:
        return s.split(",", 1)[1].strip()
    return s


def _image_payload_from_path(path: str) -> str:
    p = str(path or "")
    if not p or not os.path.isfile(p):
        raise KlingError("图生视频缺少首帧图片：%s" % (p or "(空)"))
    with open(p, "rb") as f:
        raw = f.read()
    return base64.b64encode(raw).decode("ascii")


def create_i2v(s, image, prompt: str = "", negative_prompt: str = "",
               model_name=None, mode=None, duration=None, cfg_scale=None,
               image_tail=None, **_extra) -> str:
    """POST /v1/videos/image2video → task_id。

    image: 本地路径 / https URL / raw base64 / data-url。
    """
    c = require_key(s)
    if c["dry_run"]:
        return "dry-run-kling-task"
    img = str(image or "").strip()
    if img and os.path.isfile(img):
        img = _image_payload_from_path(img)
    else:
        img = _strip_data_url(img)
    if not img:
        raise KlingError("图生视频缺少 image（首帧）")
    payload = {
        "model_name": str(model_name or c["model"]).strip() or DEFAULT_MODEL,
        "image": img,
        "prompt": str(prompt or "").strip() or "漫剧镜头",
        "mode": str(mode or c["mode"]).strip().lower() or DEFAULT_MODE,
        "duration": str(duration or c["duration"]).strip() or DEFAULT_DURATION,
    }
    if payload["duration"] not in ("5", "10"):
        payload["duration"] = "5"
    if payload["mode"] not in ("std", "pro"):
        payload["mode"] = "std"
    neg = str(negative_prompt or "").strip()
    if neg:
        payload["negative_prompt"] = neg
    if cfg_scale is not None:
        try:
            payload["cfg_scale"] = float(cfg_scale)
        except Exception:
            pass
    if image_tail:
        tail = str(image_tail).strip()
        if os.path.isfile(tail):
            tail = _image_payload_from_path(tail)
        else:
            tail = _strip_data_url(tail)
        if tail:
            payload["image_tail"] = tail
    url = c["base_url"] + "/v1/videos/image2video"
    resp = _http_json("POST", url, c, payload, timeout=120)
    code = resp.get("code")
    if code not in (0, None, "0"):
        raise KlingError(
            "可灵创建图生视频失败：code=%s message=%s"
            % (code, str(resp.get("message") or "")[:200])
        )
    data = resp.get("data") or {}
    if not isinstance(data, dict):
        data = {}
    tid = data.get("task_id") or data.get("id") or resp.get("task_id") or resp.get("id")
    if not tid:
        raise KlingError(
            "可灵未返回 task_id：%s" % json.dumps(resp, ensure_ascii=False)[:280]
        )
    return str(tid)


def query_i2v(s, task_id: str) -> dict:
    """GET /v1/videos/image2video/{task_id}。"""
    c = require_key(s)
    if c["dry_run"] or str(task_id).startswith("dry-run"):
        return {
            "task_id": task_id,
            "task_status": "succeed",
            "task_result": {"videos": [{"url": ""}]},
            "dry_run": True,
        }
    url = c["base_url"] + "/v1/videos/image2video/" + str(task_id)
    resp = _http_json("GET", url, c, timeout=60)
    code = resp.get("code")
    if code not in (0, None, "0"):
        raise KlingError(
            "可灵查询失败：code=%s message=%s"
            % (code, str(resp.get("message") or "")[:200])
        )
    data = resp.get("data")
    if isinstance(data, dict):
        return data
    return resp if isinstance(resp, dict) else {}


def poll_i2v(s, task_id: str, timeout: int = 600, interval: float = 5.0) -> dict:
    """轮询至 task_status succeed|failed。"""
    c = require_key(s)
    if c["dry_run"] or str(task_id).startswith("dry-run"):
        return query_i2v(s, task_id)
    deadline = time.time() + max(60, int(timeout))
    last = {}
    while time.time() < deadline:
        last = query_i2v(s, task_id)
        st = str(
            last.get("task_status")
            or last.get("status")
            or ""
        ).lower()
        if st in ("succeed", "succeeded", "success", "completed", "done"):
            return last
        if st in ("failed", "fail", "error", "cancelled", "canceled"):
            raise KlingError(
                "可灵任务失败（%s）：%s"
                % (task_id, json.dumps(last, ensure_ascii=False)[:280])
            )
        time.sleep(max(2.0, float(interval)))
    raise KlingError(
        "可灵任务超时（id=%s，已等 %ss）。最后状态：%s"
        % (task_id, timeout, json.dumps(last, ensure_ascii=False)[:200])
    )


def _video_url_from_result(done: dict) -> str:
    if not isinstance(done, dict):
        return ""
    tr = done.get("task_result") or {}
    if isinstance(tr, dict):
        videos = tr.get("videos") or []
        if isinstance(videos, list):
            for v in videos:
                if isinstance(v, dict) and v.get("url"):
                    return str(v["url"])
                if isinstance(v, str) and v.startswith("http"):
                    return v
    if done.get("url"):
        return str(done["url"])
    outputs = done.get("outputs") or []
    if isinstance(outputs, list):
        for o in outputs:
            if isinstance(o, dict) and (o.get("type") in (None, "video")) and o.get("url"):
                return str(o["url"])
    return ""


def _fetch_bytes(url: str, timeout=180) -> bytes:
    headers = {"User-Agent": "drama-desktop-kling/1.0"}
    req = urllib.request.Request(url, headers=headers)
    with _opener(url).open(req, timeout=timeout) as r:
        return r.read()


def generate_i2v(s, image, prompt: str = "", negative_prompt: str = "",
                 timeout: int = 600, **kwargs) -> bytes:
    """创建 + 轮询 + 下载视频字节。dry_run 返回空 mp4 stub。"""
    c = require_key(s)
    if c["dry_run"]:
        return b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
    tid = create_i2v(s, image, prompt=prompt, negative_prompt=negative_prompt, **kwargs)
    done = poll_i2v(s, tid, timeout=timeout)
    vurl = _video_url_from_result(done)
    if not vurl:
        raise KlingError(
            "可灵成功但无视频 URL：%s" % json.dumps(done, ensure_ascii=False)[:280]
        )
    return _fetch_bytes(str(vurl))


def create_t2v(s, prompt: str, negative_prompt: str = "",
               model_name=None, mode=None, duration=None, **_extra) -> str:
    """可选：POST /v1/videos/text2video。"""
    c = require_key(s)
    if c["dry_run"]:
        return "dry-run-kling-t2v"
    payload = {
        "model_name": str(model_name or c["model"]).strip() or DEFAULT_MODEL,
        "prompt": str(prompt or "").strip() or "漫剧镜头",
        "mode": str(mode or c["mode"]).strip().lower() or DEFAULT_MODE,
        "duration": str(duration or c["duration"]).strip() or DEFAULT_DURATION,
    }
    if payload["duration"] not in ("5", "10"):
        payload["duration"] = "5"
    neg = str(negative_prompt or "").strip()
    if neg:
        payload["negative_prompt"] = neg
    url = c["base_url"] + "/v1/videos/text2video"
    resp = _http_json("POST", url, c, payload, timeout=120)
    code = resp.get("code")
    if code not in (0, None, "0"):
        raise KlingError(
            "可灵文生视频失败：code=%s message=%s"
            % (code, str(resp.get("message") or "")[:200])
        )
    data = resp.get("data") or {}
    tid = (data.get("task_id") if isinstance(data, dict) else None) or resp.get("task_id")
    if not tid:
        raise KlingError("可灵文生视频未返回 task_id")
    return str(tid)


def status_blob(s=None) -> dict:
    """给 bootstrap 的非敏感状态。"""
    c = cfg(s)
    ready = key_ready(s)
    auth = "api_key" if c["api_key"] else ("ak_sk" if (c["access_key"] and c["secret_key"]) else "none")
    return {
        "ready": ready,
        "base_url": c["base_url"],
        "model": c["model"],
        "mode": c["mode"],
        "duration": c["duration"],
        "auth": auth,
        "access_key_set": bool(c["access_key"]),
        "secret_key_set": bool(c["secret_key"]),
        "api_key_set": bool(c["api_key"]),
        "dry_run": c["dry_run"],
    }
