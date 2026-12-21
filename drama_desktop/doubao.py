# -*- coding: utf-8 -*-
"""火山方舟（Volcengine ARK）豆包客户端 —— Seedream 出图 / Seedance 生视频 / Seed Evolving 文本。

设计原则（与 app.py 直连分支一致）：
* 缺 Key 时抛清晰中文错，绝不静默改道扣别家额度。
* dry_run / mock 路径不发付费请求（冒烟与 CI 用）。
* 密钥绝不写入日志原文。
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

DEFAULT_BASE = "https://ark.cn-beijing.volces.com/api/v3"
#: ⚠️ 默认模型**一律留空**：ep-… 接入点 ID 是每个账号各自创建的，
#:    写死在这里，换台电脑就必然 404 / InvalidEndpoint.ClosedEndpoint，
#:    而且报错完全指向不到「你该填自己的接入点」。
#:    用户必须在「模型配置 → 豆包 / 火山方舟」里填自己的 ID。
DEFAULT_LLM_MODEL = ""
DEFAULT_IMG_MODEL = ""
DEFAULT_VID_MODEL = ""

MODEL_HINT = (
    "还没填豆包「%s」接入点 ID（ep-…）。\n"
    "→ 火山方舟控制台 → 在线推理 → 创建/开启推理接入点，复制 ID；\n"
    "→ 回到「模型配置 → 豆包 / 火山方舟」对应输入框粘贴并保存。\n"
    "→ 控制台：https://console.volcengine.com/ark"
)


MISSING_KEY = (
    "还没填豆包（火山方舟 ARK）API Key。\n"
    "→ 到「生图生视频」页的「豆包 / 火山方舟」卡片粘贴 Key 并保存；\n"
    "→ 或在环境变量 ARK_API_KEY / DOUBAO_API_KEY 里放一份。\n"
    "→ 控制台：https://console.volcengine.com/ark"
)


class DoubaoError(RuntimeError):
    """用户可读的豆包/ARK 错误。"""


def _mask(key: str) -> str:
    k = str(key or "")
    if len(k) <= 8:
        return "***"
    return k[:4] + "…" + k[-4:]


def cfg(s=None) -> dict:
    """从 settings / 环境变量归一豆包配置（不改入参）。"""
    s = s or {}
    env_key = (
        os.environ.get("ARK_API_KEY")
        or os.environ.get("DOUBAO_API_KEY")
        or os.environ.get("VOLCENGINE_API_KEY")
        or ""
    )
    key = str(s.get("doubao_api_key") or env_key or "").strip()
    base = str(s.get("doubao_base_url") or DEFAULT_BASE).strip().rstrip("/")
    if base.endswith("/api/v3"):
        pass
    elif base.endswith("/api"):
        base = base + "/v3"
    elif "volces.com" in base and "/api/v3" not in base:
        base = base.rstrip("/") + "/api/v3"
    return {
        "api_key": key,
        "base_url": base or DEFAULT_BASE,
        "llm_model": str(s.get("doubao_llm_model") or DEFAULT_LLM_MODEL).strip(),
        "img_model": str(s.get("doubao_img_model") or DEFAULT_IMG_MODEL).strip(),
        "vid_model": str(s.get("doubao_vid_model") or DEFAULT_VID_MODEL).strip(),
        "dry_run": bool(
            s.get("mock")
            or str(s.get("doubao_dry_run") or "").strip().lower() in
               ("1", "true", "yes", "on")
            or str(os.environ.get("DOUBAO_DRY_RUN") or "").strip().lower() in
               ("1", "true", "yes", "on")
        ),
    }


def key_ready(s=None) -> bool:
    return bool(cfg(s).get("api_key"))


def require_model(c, kind: str) -> str:
    """取模型 ID；空就抛可执行的提示，而不是发一个必然失败的请求。

    kind: llm / img / vid —— 对应三个输入框。
    """
    key = {"llm": "llm_model", "img": "img_model", "vid": "vid_model"}.get(kind, "")
    name = {"llm": "文本模型", "img": "出图模型", "vid": "视频模型"}.get(kind, "模型")
    mid = str((c or {}).get(key) or "").strip()
    if not mid:
        raise DoubaoError(MODEL_HINT % name)
    return mid


def require_key(s=None) -> dict:
    c = cfg(s)
    if not c["api_key"] and not c["dry_run"]:
        raise DoubaoError(MISSING_KEY)
    return c


def _opener(base: str):
    """官方大陆 API 一律直连，不走 Clash 等系统/环境代理。

    实测：走 127.0.0.1:7897 时火山方舟会出现 SSL UNEXPECTED_EOF，
    出视频请求卡住或失败，界面像「点击没有反应」。
    """
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _is_transient_net_error(exc) -> bool:
    """请求根本没发出去/连接被掐断 —— 可以安全重试。

    ⚠️ 只认「连不上」这一类：SSL 握手 EOF、连接被重置、对端断开。
       超时**不重试**（请求可能已经在服务端执行，重发就是重复计费）。
    """
    import ssl
    import http.client
    seen = 0
    cur = exc
    while cur is not None and seen < 5:
        if isinstance(cur, ssl.SSLError):
            return True
        if isinstance(cur, (ConnectionResetError, ConnectionAbortedError,
                            http.client.RemoteDisconnected)):
            return True
        txt = str(cur).lower()
        if "unexpected_eof_while_reading" in txt or "connection reset" in txt:
            return True
        cur = getattr(cur, "reason", None) or getattr(cur, "__cause__", None)
        seen += 1
    return False


def _http_json(method: str, url: str, key: str, payload=None, timeout=120):
    data = None
    headers = {
        "Authorization": "Bearer " + str(key or "").strip(),
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "drama-desktop-doubao/1.0",
    }
    if method.upper() != "GET":
        data = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    attempts = 3
    for i in range(attempts):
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
            raise DoubaoError(_explain_http(e.code, body, url))
        except DoubaoError:
            raise
        except Exception as e:
            # ⭐ 批量出图跑到第 2、3 镜时偶发 SSL 握手 EOF，整镜直接判失败。
            #    连接层抖动不该让一张已经付过钱的图白丢，重试两次。
            if i < attempts - 1 and _is_transient_net_error(e):
                time.sleep(2 + 3 * i)
                continue
            raise DoubaoError("请求火山方舟失败：%s" % e)



def _explain_http(code: int, raw: str, url: str) -> str:
    low = (raw or "").lower()
    if code in (401, 403):
        if any(x in low for x in ("insufficient", "balance", "quota", "billing", "credit")):
            return (
                "豆包/ARK 拒绝：账户余额或额度不足（HTTP %d）。\n"
                "→ Key 多半是对的，去火山方舟控制台充值。原文：%s"
                % (code, (raw or "")[:220])
            )
        return (
            "豆包/ARK 鉴权失败（HTTP %d）。\n"
            "→ 检查 API Key 是否属于方舟、有没有多余空格/换行。\n"
            "→ 原文：%s" % (code, (raw or "")[:220])
        )
    if code == 404:
        return (
            "豆包/ARK 路径不存在（HTTP 404）：%s\n"
            "→ 确认 base_url 为 https://ark.cn-beijing.volces.com/api/v3"
            % (url,)
        )
    if code == 429:
        return "豆包/ARK 限流（HTTP 429）。稍后再试。原文：%s" % (raw or "")[:220]
    return "豆包/ARK HTTP %d：%s" % (code, (raw or "")[:300])


def generate_image(s, prompt: str, size: str = "2K", watermark: bool = False,
                   seed=None, negative_prompt: str = "") -> bytes:
    """Seedream 文生图。返回图片字节。dry_run 返回 1x1 PNG。
    seed / negative_prompt：尽力传；方舟不认则剥掉重试。
    """
    c = require_key(s)
    if c["dry_run"]:
        import base64
        return base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO5W2fQAAAAASUVORK5CYII="
        )
    url = c["base_url"] + "/images/generations"
    payload = {
        "model": require_model(c, "img"),
        "prompt": str(prompt or "").strip(),
        "size": size or "2K",
        "response_format": "url",
        "watermark": bool(watermark),
    }
    if seed is not None:
        try:
            si = int(seed)
            if si >= 0:
                payload["seed"] = si
        except Exception:
            pass
    neg = str(negative_prompt or "").strip()
    if neg:
        payload["negative_prompt"] = neg
    if not payload["prompt"]:
        raise DoubaoError("出图提示词为空")
    try:
        resp = _http_json("POST", url, c["api_key"], payload, timeout=180)
    except Exception as e:
        msg = str(e).lower()
        if "seed" in msg or "negative" in msg or "400" in msg:
            payload.pop("seed", None)
            payload.pop("negative_prompt", None)
            resp = _http_json("POST", url, c["api_key"], payload, timeout=180)
        else:
            raise
    data = resp.get("data") or []
    if isinstance(data, dict):
        data = [data]
    for item in data:
        if not isinstance(item, dict):
            continue
        if item.get("b64_json"):
            import base64
            return base64.b64decode(item["b64_json"])
        if item.get("url"):
            return _fetch_bytes(item["url"], c["api_key"])
    raise DoubaoError(
        "Seedream 未返回图片：%s" % json.dumps(resp, ensure_ascii=False)[:280]
    )


def _fetch_bytes(url: str, key: str, timeout=120) -> bytes:
    headers = {"User-Agent": "drama-desktop-doubao/1.0"}
    if key and "volces.com" in str(url):
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, headers=headers)
    with _opener(url).open(req, timeout=timeout) as r:
        return r.read()


def create_video_task(s, prompt: str, image_url=None,
                      duration: int = 5, ratio: str = "9:16", seed=None,
                      fps=None, num_frames=None, motion_strength=None,
                      camera_fixed=None, **_extra) -> str:
    """创建 Seedance 任务，返回 task id。
    Phase-2：fps/num_frames/motion_strength/camera_fixed 尽力写入；
    方舟不认这些字段时由调用方日志说明（不伪造专用 API）。"""
    c = require_key(s)
    if c["dry_run"]:
        return "dry-run-task"
    content = [{"type": "text", "text": str(prompt or "").strip() or "漫剧镜头"}]
    if image_url:
        content.append({
            "type": "image_url",
            "image_url": {"url": image_url},
            "role": "first_frame",
        })
    payload = {
        "model": require_model(c, "vid"),
        "content": content,
        "duration": int(duration or 5),
        "ratio": ratio or "9:16",
    }
    if seed is not None:
        try:
            si = int(seed)
            if si >= 0:
                payload["seed"] = si
        except Exception:
            pass
    # Phase-2：先带可选字段；Seedance i2v 对 frames 等会 400，失败后剥掉重试。
    extras = {}
    try:
        if fps is not None:
            extras["fps"] = int(fps)
        if num_frames is not None and int(num_frames) > 0:
            extras["frames"] = int(num_frames)
        if motion_strength is not None:
            extras["motion_strength"] = float(motion_strength)
        if camera_fixed:
            extras["camera_fixed"] = True
    except Exception:
        extras = {}
    url = c["base_url"] + "/contents/generations/tasks"
    attempt = dict(payload)
    attempt.update(extras)
    try:
        resp = _http_json("POST", url, c["api_key"], attempt, timeout=60)
    except DoubaoError as e:
        msg = str(e).lower()
        if extras and ("400" in msg or "invalidparameter" in msg or "frames" in msg or "fps" in msg):
            resp = _http_json("POST", url, c["api_key"], payload, timeout=60)
        else:
            raise
    tid = resp.get("id") or (resp.get("data") or {}).get("id")
    if not tid:
        raise DoubaoError(
            "Seedance 未返回任务 id：%s" % json.dumps(resp, ensure_ascii=False)[:280]
        )
    return str(tid)


def poll_video_task(s, task_id: str, timeout: int = 300, interval: float = 3.0) -> dict:
    """轮询任务直到 succeeded/failed。"""
    c = require_key(s)
    if c["dry_run"] or str(task_id).startswith("dry-run"):
        return {"id": task_id, "status": "succeeded", "content": {"video_url": ""}, "dry_run": True}
    url = c["base_url"] + "/contents/generations/tasks/" + str(task_id)
    deadline = time.time() + max(30, int(timeout))
    last = {}
    while time.time() < deadline:
        last = _http_json("GET", url, c["api_key"], timeout=60)
        st = str(last.get("status") or "").lower()
        if st in ("succeeded", "success", "completed", "done"):
            return last
        if st in ("failed", "error", "cancelled", "canceled"):
            raise DoubaoError(
                "Seedance 任务失败（%s）：%s"
                % (task_id, json.dumps(last, ensure_ascii=False)[:280])
            )
        time.sleep(max(1.0, float(interval)))
    raise DoubaoError(
        "Seedance 任务超时（id=%s，已等 %ss）。最后状态：%s"
        % (task_id, timeout, json.dumps(last, ensure_ascii=False)[:200])
    )


def generate_video(s, prompt: str, image_url=None,
                   duration: int = 5, ratio: str = "9:16",
                   timeout: int = 300, seed=None,
                   fps=None, num_frames=None, motion_strength=None,
                   camera_fixed=None, **_extra) -> bytes:
    """Seedance 生成并下载视频字节。dry_run 返回空 mp4 ftyp stub。"""
    c = require_key(s)
    if c["dry_run"]:
        return b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
    tid = create_video_task(
        s, prompt, image_url=image_url, duration=duration, ratio=ratio, seed=seed,
        fps=fps, num_frames=num_frames, motion_strength=motion_strength,
        camera_fixed=camera_fixed)
    done = poll_video_task(s, tid, timeout=timeout)
    vurl = None
    content = done.get("content") or {}
    if isinstance(content, dict):
        vurl = content.get("video_url") or content.get("url")
    if not vurl:
        data = done.get("data") or {}
        if isinstance(data, dict):
            c2 = data.get("content") or data
            if isinstance(c2, dict):
                vurl = c2.get("video_url") or c2.get("url")
    if not vurl and done.get("video_url"):
        vurl = done["video_url"]
    if not vurl:
        raise DoubaoError(
            "Seedance 成功但无视频 URL：%s" % json.dumps(done, ensure_ascii=False)[:280]
        )
    return _fetch_bytes(str(vurl), c["api_key"])


def chat(s, messages, temperature=None, timeout: int = 120) -> str:
    """OpenAI 兼容 /chat/completions。"""
    c = require_key(s)
    if c["dry_run"]:
        return "[doubao dry-run] ok"
    url = c["base_url"] + "/chat/completions"
    body = {
        "model": require_model(c, "llm"),
        "messages": messages,
    }
    if temperature is not None:
        body["temperature"] = float(temperature)
    resp = _http_json("POST", url, c["api_key"], body, timeout=timeout)
    try:
        return resp["choices"][0]["message"]["content"]
    except Exception:
        raise DoubaoError(
            "豆包文本接口响应异常：%s" % json.dumps(resp, ensure_ascii=False)[:280]
        )


def apply_llm_preset(settings: dict) -> dict:
    """把豆包文本模型写进 llm_* 字段（供界面一键切换）。"""
    c = cfg(settings)
    out = dict(settings or {})
    out["llm_base_url"] = c["base_url"]
    out["llm_model"] = c["llm_model"]
    if c["api_key"]:
        out["llm_api_key"] = c["api_key"]
    out["llm_provider"] = "doubao"
    return out


def status_blob(s=None) -> dict:
    """给 bootstrap 的非敏感状态。"""
    c = cfg(s)
    return {
        "ready": bool(c["api_key"]),
        "base_url": c["base_url"],
        "llm_model": c["llm_model"],
        "img_model": c["img_model"],
        "vid_model": c["vid_model"],
        "key_masked": _mask(c["api_key"]) if c["api_key"] else "",
        "dry_run": c["dry_run"],
    }
