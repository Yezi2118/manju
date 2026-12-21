# -*- coding: utf-8 -*-
"""MiniMax Music3 背景音乐（本地/自建 endpoint 主路 + 官方云 API 备选）。

MINIMAX_MUSIC3_CHANNEL_V1

重要：自 2026-08-20 起，Music Generation 云 API 不再对新用户开放；旧付费用户仍可用。
因此产品主路是本地 / 自建 SGLang-Omni：
  POST {local}/v1/audio/speech
  input=歌词（可用 [Intro] (instrumental) / [Instrumental]）
  instructions=风格描述
  response_format=wav

官方云 API 备选（若仍可用）：
  POST {base}/v1/music_generation
  国内可设为 https://api.minimax.cn ，国际默认 https://api.minimax.io
  model=music-3.0，is_instrumental 按文档可选。

Key：minimax_music_api_key，空则回退 minimax_api_key（与 H3 共用）。
不自动下载权重。官方请求必须绕过系统代理。
"""
from __future__ import print_function

import json
import urllib.error
import urllib.request

CHANNEL = "music3"
LABEL = "MiniMax Music3"
DEFAULT_CLOUD_BASE = "https://api.minimax.io"
DEFAULT_MODEL = "music-3.0"
CLOUD_PATH = "/v1/music_generation"
LOCAL_SPEECH_PATH = "/v1/audio/speech"
NEW_USER_CLOUD_NOTE = (
    "自 2026-08-20 起，MiniMax Music Generation 云 API 不再对新用户开放，"
    "仅旧付费用户仍可使用。新用户请填写本地 / 自建 SGLang-Omni 地址作为主路。"
)

MISSING_ENDPOINT = (
    "MiniMax Music3 未配置完整：请到系统设置 → 模型配置填写本地 / 自建 Music3 服务地址"
    "（推荐 SGLang-Omni /v1/audio/speech，不自动下载权重）。"
    "若你是云 API 旧付费用户，也可填写 MiniMax Key 走云端（新用户不可用）。"
)

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def cfg(s):
    s = s or {}
    key = str(s.get("minimax_music_api_key") or s.get("minimax_api_key") or "").strip()
    cloud_base = str(s.get("minimax_music_base_url") or DEFAULT_CLOUD_BASE).strip().rstrip("/")
    local_ep = str(s.get("minimax_music_local_endpoint") or "").strip().rstrip("/")
    model = str(s.get("minimax_music_model") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    prefer = str(s.get("minimax_music_prefer") or "local").strip().lower() or "local"
    if prefer not in ("local", "cloud"):
        prefer = "local"
    dry_run = bool(s.get("minimax_music_dry_run") or s.get("mock"))
    return {
        "api_key": key,
        "cloud_base": cloud_base or DEFAULT_CLOUD_BASE,
        "local_endpoint": local_ep,
        "model": model,
        "prefer": prefer,
        "dry_run": dry_run,
    }


def local_ready(s):
    return bool(cfg(s).get("local_endpoint"))


def official_ready(s):
    return bool(cfg(s).get("api_key"))


def key_ready(s):
    # 主路是本地；仅有云 Key 也算“可尝试”，但界面必须提示新用户可能不可用
    return local_ready(s) or official_ready(s)


def status_blob(s):
    c = cfg(s)
    return {
        "ready": key_ready(s),
        "official_ready": official_ready(s),
        "local_ready": local_ready(s),
        "model": c.get("model") or "",
        "cloud_base": c.get("cloud_base") or "",
        "has_local_endpoint": bool(c.get("local_endpoint")),
        "prefer": c.get("prefer") or "local",
        "dry_run": bool(c.get("dry_run")),
        "cloud_new_user_note": NEW_USER_CLOUD_NOTE,
        "key_fallback": (not str((s or {}).get("minimax_music_api_key") or "").strip()) and official_ready(s),
    }


def default_instrumental_lyrics():
    return "[Intro] (instrumental)\n[Instrumental]"


def build_local_speech_body(lyrics, instructions="", model=None, is_instrumental=False):
    text = str(lyrics or "").strip()
    if is_instrumental and not text:
        text = default_instrumental_lyrics()
    return {
        "model": str(model or DEFAULT_MODEL),
        "input": text,
        "instructions": str(instructions or ""),
        "response_format": "wav",
    }


def build_cloud_body(lyrics, prompt="", model=None, is_instrumental=False):
    body = {
        "model": str(model or DEFAULT_MODEL),
        "prompt": str(prompt or ""),
        "lyrics": str(lyrics or ""),
    }
    if is_instrumental:
        body["is_instrumental"] = True
        if not body["prompt"]:
            raise ValueError("纯器乐模式需要填写风格描述（prompt / instructions）")
        if not body["lyrics"]:
            body["lyrics"] = default_instrumental_lyrics()
    return body


def _urlopen(req, timeout=180):
    return _opener.open(req, timeout=timeout)


def _http(url, payload, api_key, timeout=180, expect_json=True):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json, audio/wav, audio/*, */*"}
    if api_key:
        headers["Authorization"] = "Bearer %s" % api_key
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        resp = _urlopen(req, timeout=timeout)
        raw = resp.read()
        ctype = (resp.headers.get("Content-Type") or "").lower()
    except urllib.error.HTTPError as e:
        err = e.read() if hasattr(e, "read") else b""
        msg = err.decode("utf-8", "replace")[:500]
        raise RuntimeError("MiniMax Music3 HTTP %s：%s" % (e.code, msg))
    except Exception as e:
        raise RuntimeError("MiniMax Music3 请求失败：%s" % e)
    if expect_json and "json" in ctype:
        try:
            return json.loads(raw.decode("utf-8", "replace")), raw, ctype
        except Exception:
            return None, raw, ctype
    if raw[:4] == b"RIFF" or raw[:4] == b"fLaC" or raw[:3] == b"ID3" or raw[:2] == b"\xff\xfb":
        return None, raw, ctype
    # 尝试 JSON
    try:
        return json.loads(raw.decode("utf-8", "replace")), raw, ctype
    except Exception:
        return None, raw, ctype


def _extract_audio(obj, raw, api_key=""):
    if raw and (raw[:4] == b"RIFF" or raw[:4] == b"fLaC" or raw[:3] == b"ID3"):
        return raw
    if not isinstance(obj, dict):
        return raw if raw and len(raw) > 64 else None
    # 常见字段：data.audio / audio / audio_url
    data = obj.get("data") if isinstance(obj.get("data"), dict) else obj
    for k in ("audio", "audio_base64", "b64_json"):
        v = data.get(k) if isinstance(data, dict) else None
        if isinstance(v, str) and len(v) > 80 and not v.startswith("http"):
            import base64
            try:
                return base64.b64decode(v)
            except Exception:
                pass
    url = ""
    if isinstance(data, dict):
        url = data.get("audio_url") or data.get("url") or ""
        if not url and isinstance(data.get("audio"), dict):
            url = data["audio"].get("url") or ""
    if url:
        headers = {}
        if api_key:
            headers["Authorization"] = "Bearer %s" % api_key
        req = urllib.request.Request(url, headers=headers, method="GET")
        resp = _urlopen(req, timeout=120)
        return resp.read()
    return None


def generate(settings, lyrics="", instructions="", is_instrumental=False, prefer=None):
    """生成配乐，返回 wav/mp3 字节。dry_run 不发网。"""
    c = cfg(settings)
    if c.get("dry_run"):
        return b"FAKE_MINIMAX_MUSIC3_DRY_RUN"
    use = (prefer or c.get("prefer") or "local").lower()
    if use == "local" and not local_ready(settings):
        if official_ready(settings):
            use = "cloud"
        else:
            raise RuntimeError(MISSING_ENDPOINT)
    if use == "cloud" and not official_ready(settings):
        if local_ready(settings):
            use = "local"
        else:
            raise RuntimeError(MISSING_ENDPOINT)

    if use == "local":
        base = c["local_endpoint"]
        url = base if base.endswith("/audio/speech") else (base + LOCAL_SPEECH_PATH)
        body = build_local_speech_body(lyrics, instructions=instructions, model=c["model"], is_instrumental=is_instrumental)
        obj, raw, _ct = _http(url, body, c.get("api_key") or "local", timeout=300)
        audio = _extract_audio(obj, raw, c.get("api_key") or "")
        if not audio:
            raise RuntimeError("本地 Music3 未返回音频")
        return audio

    url = c["cloud_base"] + CLOUD_PATH
    try:
        body = build_cloud_body(lyrics, prompt=instructions, model=c["model"], is_instrumental=is_instrumental)
    except ValueError as e:
        raise RuntimeError(str(e))
    obj, raw, _ct = _http(url, body, c["api_key"], timeout=300)
    audio = _extract_audio(obj, raw, c["api_key"])
    if not audio:
        # 常见：新用户云 API 关闭
        msg = ""
        if isinstance(obj, dict):
            msg = str(obj.get("base_resp", {}).get("status_msg") or obj.get("message") or obj.get("error") or "")[:300]
        raise RuntimeError("MiniMax Music3 云 API 未返回音频。%s %s" % (NEW_USER_CLOUD_NOTE, msg))
    return audio
