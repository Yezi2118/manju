# -*- coding: utf-8 -*-
"""即梦（Jimeng）官方火山视觉客户端 —— 文生图 / 图生视频。

鉴权：AccessKey + SecretKey → HMAC-SHA256 Signature V4
  Region=cn-north-1  Service=cv  Host=visual.volcengineapi.com
提交：Action=CVSync2AsyncSubmitTask  Version=2022-08-31
查询：Action=CVSync2AsyncGetResult   Version=2022-08-31

默认 req_key：
  图  jimeng_t2i_v40（Image 4.0；可选 jimeng_seedream46_cvtob）
  视频 jimeng_ti2v_v30_pro（文档标注下线中，保持可配置）

设计原则（与 kling.py / doubao.py 对齐）：
* 缺 Key 时抛清晰中文错，绝不静默改道扣别家额度。
* dry_run / mock 路径不发付费请求。
* 密钥绝不写入日志原文。
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_BASE = "https://visual.volcengineapi.com"
DEFAULT_REGION = "cn-north-1"
DEFAULT_SERVICE = "cv"
DEFAULT_VERSION = "2022-08-31"
DEFAULT_IMG_REQ_KEY = "jimeng_t2i_v40"
DEFAULT_VID_REQ_KEY = "jimeng_ti2v_v30_pro"
DEFAULT_VID_FRAMES = 121  # ≈5s；241≈10s
DEFAULT_ASPECT = "16:9"

MISSING_KEY = (
    "请先在设置填写即梦（火山视觉）AccessKey/SecretKey。\n"
    "→ 全局设置「出图/出视频」→ 通道选「即梦官方」，粘贴 AK/SK 并保存；\n"
    "→ 控制台：https://console.volcengine.com/iam/keymanage/\n"
    "→ 视觉智能开通：https://console.volcengine.com/ai/ability/overview"
)

# Image 4.0 / 4.6 常见像素档（按比例近似）
_ASPECT_WH = {
    "1:1": (1328, 1328),
    "16:9": (1664, 936),
    "9:16": (936, 1664),
    "4:3": (1472, 1104),
    "3:4": (1104, 1472),
    "3:2": (1584, 1056),
    "2:3": (1056, 1584),
    "21:9": (2016, 864),
}


class JimengError(RuntimeError):
    """用户可读的即梦官方 API 错误。"""


def _mask(key: str) -> str:
    k = str(key or "")
    if not k:
        return ""
    if len(k) <= 8:
        return "***"
    return k[:4] + "…" + k[-4:]


def cfg(s=None) -> dict:
    """从 settings / 环境变量归一即梦配置（不改入参）。"""
    s = s or {}
    env_ak = os.environ.get("JIMENG_ACCESS_KEY") or os.environ.get("VOLC_ACCESS_KEY") or ""
    env_sk = os.environ.get("JIMENG_SECRET_KEY") or os.environ.get("VOLC_SECRET_KEY") or ""
    ak = str(s.get("jimeng_access_key") or env_ak or "").strip()
    sk = str(s.get("jimeng_secret_key") or env_sk or "").strip()
    base = str(s.get("jimeng_base_url") or DEFAULT_BASE).strip().rstrip("/") or DEFAULT_BASE
    img_key = str(s.get("jimeng_img_req_key") or DEFAULT_IMG_REQ_KEY).strip() or DEFAULT_IMG_REQ_KEY
    vid_key = str(s.get("jimeng_vid_req_key") or DEFAULT_VID_REQ_KEY).strip() or DEFAULT_VID_REQ_KEY
    region = str(s.get("jimeng_region") or DEFAULT_REGION).strip() or DEFAULT_REGION
    service = str(s.get("jimeng_service") or DEFAULT_SERVICE).strip() or DEFAULT_SERVICE
    frames_raw = s.get("jimeng_vid_frames") or s.get("vid_duration") or DEFAULT_VID_FRAMES
    try:
        frames = int(float(str(frames_raw)))
    except Exception:
        frames = DEFAULT_VID_FRAMES
    # 兼容把「秒」当成帧：5→121，10→241
    if frames in (5, 6, 7):
        frames = 121
    elif frames in (8, 9, 10, 11, 12):
        frames = 241
    if frames not in (121, 241):
        frames = 121 if frames < 180 else 241
    aspect = str(s.get("jimeng_vid_aspect_ratio") or s.get("aspect") or DEFAULT_ASPECT).strip() or DEFAULT_ASPECT
    dry = bool(
        s.get("mock")
        or str(s.get("jimeng_dry_run") or "").strip().lower() in ("1", "true", "yes", "on")
        or str(os.environ.get("JIMENG_DRY_RUN") or "").strip().lower() in ("1", "true", "yes", "on")
    )
    return {
        "access_key": ak,
        "secret_key": sk,
        "base_url": base,
        "region": region,
        "service": service,
        "img_req_key": img_key,
        "vid_req_key": vid_key,
        "vid_frames": frames,
        "vid_aspect_ratio": aspect,
        "dry_run": dry,
    }


def key_ready(s=None) -> bool:
    c = cfg(s)
    return bool(c["access_key"] and c["secret_key"])


def require_key(s=None) -> dict:
    c = cfg(s)
    if not key_ready(s) and not c["dry_run"]:
        raise JimengError(MISSING_KEY)
    return c


def _utc_now():
    try:
        from datetime import timezone
        return datetime.datetime.now(timezone.utc)
    except Exception:
        return datetime.datetime.utcnow()


def _hmac_sha256(key: bytes, content: str) -> bytes:
    return hmac.new(key, content.encode("utf-8"), hashlib.sha256).digest()


def _hash_sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _norm_query(params: dict) -> str:
    parts = []
    for key in sorted(params.keys()):
        val = params[key]
        parts.append(
            urllib.parse.quote(str(key), safe="-_.~")
            + "="
            + urllib.parse.quote(str(val), safe="-_.~")
        )
    return "&".join(parts).replace("+", "%20")


def _sign_headers(c: dict, method: str, query: dict, body: str) -> dict:
    """Volcengine Signature V4 headers for Visual/CV."""
    ak = c["access_key"]
    sk = c["secret_key"]
    region = c["region"]
    service = c["service"]
    host = urllib.parse.urlparse(c["base_url"]).hostname or "visual.volcengineapi.com"
    content_type = "application/json"
    now = _utc_now()
    x_date = now.strftime("%Y%m%dT%H%M%SZ")
    short_date = x_date[:8]
    payload_hash = _hash_sha256(body or "")
    signed_headers = "content-type;host;x-content-sha256;x-date"
    canonical_headers = (
        "content-type:" + content_type + "\n"
        + "host:" + host + "\n"
        + "x-content-sha256:" + payload_hash + "\n"
        + "x-date:" + x_date + "\n"
    )
    canonical_request = "\n".join([
        method.upper(),
        "/",
        _norm_query(query),
        canonical_headers,
        signed_headers,
        payload_hash,
    ])
    credential_scope = "/".join([short_date, region, service, "request"])
    string_to_sign = "\n".join([
        "HMAC-SHA256",
        x_date,
        credential_scope,
        _hash_sha256(canonical_request),
    ])
    k_date = _hmac_sha256(sk.encode("utf-8"), short_date)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    k_signing = _hmac_sha256(k_service, "request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    authorization = (
        "HMAC-SHA256 Credential=%s/%s, SignedHeaders=%s, Signature=%s"
        % (ak, credential_scope, signed_headers, signature)
    )
    return {
        "Content-Type": content_type,
        "Host": host,
        "X-Date": x_date,
        "X-Content-Sha256": payload_hash,
        "Authorization": authorization,
        "User-Agent": "drama-desktop-jimeng/1.0",
        "Accept": "application/json",
    }


def _opener(url: str):
    """官方大陆 API 一律直连，不走 Clash 等系统/环境代理。"""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _http_json(c: dict, action: str, body: dict, timeout=120) -> dict:
    query = {"Action": action, "Version": DEFAULT_VERSION}
    payload = json.dumps(body or {}, ensure_ascii=False)
    headers = _sign_headers(c, "POST", query, payload)
    qs = _norm_query(query)
    url = c["base_url"].rstrip("/") + "/?" + qs
    req = urllib.request.Request(
        url, data=payload.encode("utf-8"), headers=headers, method="POST")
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
        raise JimengError(_explain_http(e.code, body_txt, action))
    except JimengError:
        raise
    except Exception as e:
        raise JimengError("请求即梦官方 API 失败（%s）：%s" % (action, e))


def _explain_http(code: int, raw: str, action: str) -> str:
    low = (raw or "").lower()
    if code in (401, 403):
        return (
            "即梦鉴权失败（HTTP %d，Action=%s）。\n"
            "→ 检查 AccessKey/SecretKey 是否正确、有无多余空格；Region/Service 应为 cn-north-1 / cv。\n"
            "→ 原文：%s" % (code, action, (raw or "")[:220])
        )
    if code == 429:
        return "即梦限流（HTTP 429）。稍后再试。原文：%s" % (raw or "")[:220]
    if any(x in low for x in ("insufficient", "balance", "quota", "billing", "credit", "余额", "额度")):
        return "即梦拒绝：账户余额或额度不足（HTTP %d）。原文：%s" % (code, (raw or "")[:220])
    return "即梦 HTTP %d（%s）：%s" % (code, action, (raw or "")[:300])


def _check_biz(resp: dict, what: str) -> dict:
    if not isinstance(resp, dict):
        raise JimengError("即梦%s返回非对象：%s" % (what, type(resp).__name__))
    code = resp.get("code")
    # 视觉 CV 成功码常见 10000；少数网关用 0
    if code not in (10000, 0, "10000", "0", None):
        raise JimengError(
            "即梦%s失败：code=%s message=%s"
            % (what, code, str(resp.get("message") or resp.get("ResponseMetadata") or "")[:220])
        )
    data = resp.get("data")
    if isinstance(data, dict):
        return data
    if data is None and isinstance(resp.get("Result"), dict):
        return resp["Result"]
    return resp if isinstance(resp, dict) else {}


def _parse_size(size=None, aspect=None) -> tuple:
    """返回 (width, height)。优先解析 'WxH' / 'W×H'；否则按 aspect 表。"""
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


def _image_b64_from_path(path: str) -> str:
    p = str(path or "")
    if not p or not os.path.isfile(p):
        raise JimengError("图生视频缺少首帧图片：%s" % (p or "(空)"))
    with open(p, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def _strip_data_url(image: str) -> str:
    s = str(image or "").strip()
    if not s:
        return ""
    if s.startswith("data:") and "," in s:
        return s.split(",", 1)[1].strip()
    return s


def submit_task(s, body: dict) -> str:
    """CVSync2AsyncSubmitTask → task_id。"""
    c = require_key(s)
    if c["dry_run"]:
        return "dry-run-jimeng-task"
    resp = _http_json(c, "CVSync2AsyncSubmitTask", body, timeout=120)
    data = _check_biz(resp, "提交任务")
    tid = data.get("task_id") or data.get("taskId") or resp.get("task_id")
    if not tid:
        raise JimengError(
            "即梦未返回 task_id：%s" % json.dumps(resp, ensure_ascii=False)[:280]
        )
    return str(tid)


def get_result(s, req_key: str, task_id: str, return_url: bool = True) -> dict:
    """CVSync2AsyncGetResult。"""
    c = require_key(s)
    if c["dry_run"] or str(task_id).startswith("dry-run"):
        return {
            "task_id": task_id,
            "status": "done",
            "image_urls": [],
            "video_url": "",
            "dry_run": True,
        }
    body = {"req_key": req_key, "task_id": str(task_id)}
    if return_url:
        body["req_json"] = json.dumps({"return_url": True}, ensure_ascii=False)
    resp = _http_json(c, "CVSync2AsyncGetResult", body, timeout=60)
    return _check_biz(resp, "查询结果")


def poll_result(s, req_key: str, task_id: str, timeout: int = 600,
                interval: float = 3.0, return_url: bool = True) -> dict:
    c = require_key(s)
    if c["dry_run"] or str(task_id).startswith("dry-run"):
        return get_result(s, req_key, task_id, return_url=return_url)
    deadline = time.time() + max(60, int(timeout))
    last = {}
    while time.time() < deadline:
        last = get_result(s, req_key, task_id, return_url=return_url)
        st = str(last.get("status") or "").lower()
        if st in ("done", "success", "succeed", "succeeded", "completed"):
            return last
        if st in ("failed", "fail", "error", "not_found", "cancelled", "canceled"):
            raise JimengError(
                "即梦任务失败（%s）：%s"
                % (task_id, json.dumps(last, ensure_ascii=False)[:280])
            )
        # in_queue / generating / running …
        time.sleep(max(1.5, float(interval)))
    raise JimengError(
        "即梦任务超时（id=%s，已等 %ss）。最后状态：%s"
        % (task_id, timeout, json.dumps(last, ensure_ascii=False)[:200])
    )


def create_image(s, prompt: str, size=None, aspect=None, seed=None,
                 negative_prompt: str = "", req_key=None, **_extra) -> str:
    """文生图提交 → task_id。默认 req_key=jimeng_t2i_v40。"""
    c = require_key(s)
    if c["dry_run"]:
        return "dry-run-jimeng-img"
    w, h = _parse_size(size, aspect)
    rk = str(req_key or c["img_req_key"] or DEFAULT_IMG_REQ_KEY).strip() or DEFAULT_IMG_REQ_KEY
    body = {
        "req_key": rk,
        "prompt": str(prompt or "").strip() or "漫剧镜头",
        "width": int(w),
        "height": int(h),
        "seed": int(seed) if seed is not None and str(seed).strip() != "" else -1,
        "use_pre_llm": True,
        "use_sr": True,
        "return_url": True,
    }
    neg = str(negative_prompt or "").strip()
    if neg:
        # 部分版本用 negative_prompt；无则忽略
        body["negative_prompt"] = neg
    return submit_task(s, body)


def _image_urls_from_result(done: dict) -> list:
    if not isinstance(done, dict):
        return []
    urls = done.get("image_urls") or done.get("imageUrls") or []
    if isinstance(urls, str) and urls.startswith("http"):
        return [urls]
    out = []
    if isinstance(urls, list):
        for u in urls:
            if isinstance(u, str) and u.startswith("http"):
                out.append(u)
            elif isinstance(u, dict) and u.get("url"):
                out.append(str(u["url"]))
    return out


def _b64_list_from_result(done: dict) -> list:
    if not isinstance(done, dict):
        return []
    arr = done.get("binary_data_base64") or done.get("binaryDataBase64") or []
    if isinstance(arr, str) and arr:
        return [arr]
    out = []
    if isinstance(arr, list):
        for x in arr:
            if isinstance(x, str) and x.strip():
                out.append(x.strip())
    return out


def _fetch_bytes(url: str, timeout=180) -> bytes:
    headers = {"User-Agent": "drama-desktop-jimeng/1.0"}
    req = urllib.request.Request(url, headers=headers)
    with _opener(url).open(req, timeout=timeout) as r:
        return r.read()


def generate_image(s, prompt: str, size=None, aspect=None, seed=None,
                   negative_prompt: str = "", timeout: int = 300, **kwargs) -> bytes:
    """提交 + 轮询 + 下载首张图字节。dry_run 返回 1×1 PNG stub。"""
    c = require_key(s)
    if c["dry_run"]:
        # 最小合法 PNG
        return base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        )
    rk = str(kwargs.get("req_key") or c["img_req_key"] or DEFAULT_IMG_REQ_KEY)
    tid = create_image(
        s, prompt, size=size, aspect=aspect, seed=seed,
        negative_prompt=negative_prompt, req_key=rk)
    done = poll_result(s, rk, tid, timeout=timeout, return_url=True)
    urls = _image_urls_from_result(done)
    if urls:
        return _fetch_bytes(urls[0])
    b64s = _b64_list_from_result(done)
    if b64s:
        return base64.b64decode(b64s[0])
    raise JimengError(
        "即梦出图成功但无 image_urls / binary_data_base64：%s"
        % json.dumps(done, ensure_ascii=False)[:280]
    )


def create_i2v(s, image, prompt: str = "", frames=None, aspect_ratio=None,
               req_key=None, **_extra) -> str:
    """图生视频提交。image: 本地路径 / https URL / raw base64 / data-url。"""
    c = require_key(s)
    if c["dry_run"]:
        return "dry-run-jimeng-i2v"
    rk = str(req_key or c["vid_req_key"] or DEFAULT_VID_REQ_KEY).strip() or DEFAULT_VID_REQ_KEY
    fr = frames if frames is not None else c["vid_frames"]
    try:
        fr = int(fr)
    except Exception:
        fr = DEFAULT_VID_FRAMES
    if fr in (5, 6, 7):
        fr = 121
    elif fr in (8, 9, 10, 11, 12):
        fr = 241
    if fr not in (121, 241):
        fr = 121 if fr < 180 else 241
    ar = str(aspect_ratio or c["vid_aspect_ratio"] or DEFAULT_ASPECT).strip() or DEFAULT_ASPECT
    body = {
        "req_key": rk,
        "prompt": str(prompt or "").strip() or "漫剧镜头",
        "frames": fr,
        "aspect_ratio": ar,
    }
    img = str(image or "").strip()
    if img and os.path.isfile(img):
        body["binary_data_base64"] = [_image_b64_from_path(img)]
    elif img.startswith("http://") or img.startswith("https://"):
        body["image_urls"] = [img]
    else:
        b64 = _strip_data_url(img)
        if not b64:
            raise JimengError("图生视频缺少 image（首帧）")
        body["binary_data_base64"] = [b64]
    return submit_task(s, body)


def _video_url_from_result(done: dict) -> str:
    if not isinstance(done, dict):
        return ""
    for k in ("video_url", "videoUrl", "url"):
        v = done.get(k)
        if isinstance(v, str) and v.startswith("http"):
            return v
    urls = done.get("video_urls") or done.get("videoUrls") or []
    if isinstance(urls, list):
        for u in urls:
            if isinstance(u, str) and u.startswith("http"):
                return u
            if isinstance(u, dict) and u.get("url"):
                return str(u["url"])
    return ""


def generate_i2v(s, image, prompt: str = "", frames=None, aspect_ratio=None,
                 timeout: int = 600, **kwargs) -> bytes:
    """创建 + 轮询 + 下载视频字节。dry_run 返回空 mp4 stub。"""
    c = require_key(s)
    if c["dry_run"]:
        return b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
    rk = str(kwargs.get("req_key") or c["vid_req_key"] or DEFAULT_VID_REQ_KEY)
    tid = create_i2v(
        s, image, prompt=prompt, frames=frames, aspect_ratio=aspect_ratio, req_key=rk)
    done = poll_result(s, rk, tid, timeout=timeout, return_url=True)
    vurl = _video_url_from_result(done)
    if vurl:
        return _fetch_bytes(str(vurl))
    b64s = _b64_list_from_result(done)
    if b64s:
        return base64.b64decode(b64s[0])
    raise JimengError(
        "即梦生视频成功但无 video_url：%s" % json.dumps(done, ensure_ascii=False)[:280]
    )


def status_blob(s=None) -> dict:
    """给 bootstrap 的非敏感状态。"""
    c = cfg(s)
    return {
        "ready": key_ready(s),
        "base_url": c["base_url"],
        "region": c["region"],
        "service": c["service"],
        "img_req_key": c["img_req_key"],
        "vid_req_key": c["vid_req_key"],
        "vid_frames": c["vid_frames"],
        "vid_aspect_ratio": c["vid_aspect_ratio"],
        "access_key_set": bool(c["access_key"]),
        "secret_key_set": bool(c["secret_key"]),
        "dry_run": c["dry_run"],
    }
