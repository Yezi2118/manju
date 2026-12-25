# -*- coding: utf-8 -*-
"""Qwen3-TTS 音色克隆 + 对白合成（百炼官方 API 主路 + 本地开源备选）。

QWEN3_TTS_CHANNEL_V1

系统音色合成（默认 qwen3-tts-flash）：
  POST {base}/api/v1/services/aigc/multimodal-generation/generation
  Authorization: Bearer KEY
  body: {model, input:{text, voice, language_type}}

音色复刻（默认 qwen3-tts-vc-2026-01-22）：
  POST {base}/api/v1/services/audio/tts/customization
  model=voice-enrollment, input.action=create_voice, audio 支持 URL 或 data URI
  合成时用同一复刻模型 + 返回的 voice_id。

Key：qwen_tts_api_key，空则回退 qwen_img_api_key（共用百炼 Key）。
本地：qwen_tts_local_endpoint，不自动下载权重。
官方请求必须绕过系统代理。
"""
from __future__ import print_function

import base64
import json
import mimetypes
import os
import time
import urllib.error
import urllib.request

CHANNEL = "qwen3"
LABEL = "Qwen3-TTS 音色克隆"
DEFAULT_BASE = "https://dashscope.aliyuncs.com"
DEFAULT_TTS_MODEL = "qwen3-tts-flash"
DEFAULT_VC_MODEL = "qwen3-tts-vc-2026-01-22"
DEFAULT_VOICE = "Cherry"
SYNTH_PATH = "/api/v1/services/aigc/multimodal-generation/generation"
ENROLL_PATH = "/api/v1/services/audio/tts/customization"

MISSING_KEY = (
    "Qwen3-TTS 未配置完整：请到系统设置 → 模型配置填写百炼 API Key"
    "（可与 Qwen-Image 共用；本项留空则回退出图 Key），"
    "或填写本地开源服务地址 / 本地模型目录对应的服务（不自动下载权重）。"
)
MISSING_REF_AUDIO = "音色克隆需要上传参考音频（建议 10–20 秒清晰朗读），并尽量附上转写文本。"

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def cfg(s):
    s = s or {}
    key = str(s.get("qwen_tts_api_key") or s.get("qwen_img_api_key") or "").strip()
    base = str(s.get("qwen_tts_base_url") or DEFAULT_BASE).strip().rstrip("/")
    model = str(s.get("qwen_tts_model") or DEFAULT_TTS_MODEL).strip() or DEFAULT_TTS_MODEL
    vc_model = str(s.get("qwen_tts_vc_model") or DEFAULT_VC_MODEL).strip() or DEFAULT_VC_MODEL
    voice = str(s.get("qwen_tts_voice") or DEFAULT_VOICE).strip() or DEFAULT_VOICE
    local_ep = str(s.get("qwen_tts_local_endpoint") or "").strip().rstrip("/")
    local_dir = str(s.get("qwen_tts_local_model_dir") or "").strip()
    language = str(s.get("qwen_tts_language") or "Chinese").strip() or "Chinese"
    dry_run = bool(s.get("qwen_tts_dry_run") or s.get("mock"))
    return {
        "api_key": key,
        "base_url": base or DEFAULT_BASE,
        "model": model,
        "vc_model": vc_model,
        "voice": voice,
        "local_endpoint": local_ep,
        "local_model_dir": local_dir,
        "language": language,
        "dry_run": dry_run,
    }


def official_ready(s):
    return bool(cfg(s).get("api_key"))


def local_ready(s):
    c = cfg(s)
    # 仅有模型目录不够：必须有可访问的本地服务，避免悄悄下载权重
    return bool(c.get("local_endpoint"))


def key_ready(s):
    return official_ready(s) or local_ready(s)


def status_blob(s):
    c = cfg(s)
    return {
        "ready": key_ready(s),
        "official_ready": official_ready(s),
        "local_ready": local_ready(s),
        "model": c.get("model") or "",
        "vc_model": c.get("vc_model") or "",
        "voice": c.get("voice") or "",
        "base_url": c.get("base_url") or "",
        "has_local_endpoint": bool(c.get("local_endpoint")),
        "has_local_model_dir": bool(c.get("local_model_dir")),
        "dry_run": bool(c.get("dry_run")),
        "key_fallback": (not str((s or {}).get("qwen_tts_api_key") or "").strip()) and official_ready(s),
    }


def file_to_data_url(path):
    p = os.path.abspath(str(path or ""))
    if not p or not os.path.isfile(p):
        raise ValueError("参考音频不存在：%s" % path)
    mime = mimetypes.guess_type(p)[0] or "audio/wav"
    if mime not in ("audio/wav", "audio/x-wav", "audio/mpeg", "audio/mp3", "audio/mp4", "audio/m4a", "audio/x-m4a"):
        ext = os.path.splitext(p)[1].lower()
        mime = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4"}.get(ext, "audio/wav")
    with open(p, "rb") as f:
        data = f.read()
    if len(data) > 10 * 1024 * 1024:
        raise RuntimeError("参考音频超过 10MB，请先裁剪后再克隆")
    return "data:%s;base64,%s" % (mime, base64.b64encode(data).decode("ascii"))


def build_synth_body(text, voice=None, language="Chinese", model=None):
    return {
        "model": str(model or DEFAULT_TTS_MODEL),
        "input": {
            "text": str(text or ""),
            "voice": str(voice or DEFAULT_VOICE),
            "language_type": str(language or "Chinese"),
        },
    }


def build_clone_body(audio, target_model=None, prefix="drama", ref_text=None):
    audio_s = str(audio or "").strip()
    body = {
        "model": "voice-enrollment",
        "input": {
            "action": "create_voice",
            "target_model": str(target_model or DEFAULT_VC_MODEL),
            "prefix": _safe_prefix(prefix),
            "audio": audio_s,
        },
    }
    if ref_text:
        # 部分文档用 text / preferred 转写；保留但不作为必填
        body["input"]["text"] = str(ref_text)
    return body


def build_query_voice_body(voice_id):
    return {
        "model": "voice-enrollment",
        "input": {"action": "query_voice", "voice_id": str(voice_id or "")},
    }


def _safe_prefix(prefix):
    s = "".join(ch for ch in str(prefix or "drama") if ch.isalnum())
    if not s:
        s = "drama"
    return s[:10]


def _urlopen(req, timeout=60):
    return _opener.open(req, timeout=timeout)


def _http_json(url, payload, api_key, timeout=60, attempts=3):
    """POST JSON，分级重试：连接类错误/5xx 重试（隧道抖动、TTS 上游瞬断 500），
    4xx 不重试。退避 4s/8s。背景：2026-12-25 第 9 镜配音因一次上游 500 整镜失败。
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
            try:
                return json.loads(raw.decode("utf-8", "replace"))
            except Exception:
                raise RuntimeError("Qwen3-TTS 响应不是 JSON")
        except urllib.error.HTTPError as e:
            err = e.read() if hasattr(e, "read") else b""
            msg = err.decode("utf-8", "replace")[:500]
            if e.code in (500, 502, 503, 504) and i < attempts - 1:
                last_err = "HTTP %s：%s" % (e.code, msg[:120])
                time.sleep(4 * (i + 1))
                continue
            raise RuntimeError("Qwen3-TTS HTTP %s：%s" % (e.code, msg))
        except Exception as e:
            if i < attempts - 1:
                last_err = "%s: %s" % (type(e).__name__, str(e)[:120])
                time.sleep(4 * (i + 1))
                continue
            raise RuntimeError("Qwen3-TTS 请求失败：%s" % e)
    raise RuntimeError("Qwen3-TTS 请求失败（重试 %d 次后）：%s"
                       % (attempts, last_err))


def _extract_audio_bytes(obj, api_key=""):
    if obj is None:
        return None
    if isinstance(obj, (bytes, bytearray)):
        return bytes(obj)
    if isinstance(obj, dict):
        out = obj.get("output") if isinstance(obj.get("output"), dict) else obj
        audio = out.get("audio") if isinstance(out, dict) else None
        if isinstance(audio, dict):
            if audio.get("data"):
                try:
                    return base64.b64decode(audio.get("data"))
                except Exception:
                    pass
            url = audio.get("url") or ""
            if url:
                return _download(url, api_key)
        if out.get("url"):
            return _download(out.get("url"), api_key)
        for k in ("audio_url", "url", "b64_json"):
            if out.get(k) or obj.get(k):
                v = out.get(k) or obj.get(k)
                if k == "b64_json" or (isinstance(v, str) and not v.startswith("http")):
                    try:
                        return base64.b64decode(v)
                    except Exception:
                        pass
                if isinstance(v, str) and v.startswith("http"):
                    return _download(v, api_key)
    return None


def _download(url, api_key=""):
    headers = {}
    if api_key:
        headers["Authorization"] = "Bearer %s" % api_key
    req = urllib.request.Request(url, headers=headers, method="GET")
    resp = _urlopen(req, timeout=120)
    return resp.read()


def _extract_voice_id(obj):
    if not isinstance(obj, dict):
        return ""
    out = obj.get("output") if isinstance(obj.get("output"), dict) else obj
    return str(out.get("voice_id") or out.get("voice") or obj.get("voice_id") or "").strip()


def synthesize(settings, text, voice=None, language=None, model=None):
    c = cfg(settings)
    if c.get("dry_run"):
        return b"FAKE_QWEN3_TTS_DRY_RUN"
    if not key_ready(settings):
        raise RuntimeError(MISSING_KEY)
    if not str(text or "").strip():
        raise RuntimeError("合成文本不能为空")
    use_voice = voice or c["voice"]
    use_lang = language or c["language"]
    use_model = model or c["model"]
    if local_ready(settings):
        # 本地 OpenAI 兼容 /v1/audio/speech；也可直接打用户给的完整路径
        base = c["local_endpoint"]
        url = base if base.endswith("/audio/speech") else (base + "/v1/audio/speech")
        body = {"model": use_model, "input": str(text), "voice": use_voice, "response_format": "wav"}
        # 兼容本地 generate_voice_clone 风格
        if language:
            body["language"] = use_lang
        obj = _http_json(url, body, c.get("api_key") or "local", timeout=180)
        raw = _extract_audio_bytes(obj, c.get("api_key") or "")
        if raw:
            return raw
        # 有的本地实现直接返回 wav 字节被 json 解析失败——上面已要求 JSON。
        raise RuntimeError("本地 Qwen3-TTS 未返回音频")
    url = c["base_url"] + SYNTH_PATH
    body = build_synth_body(text, voice=use_voice, language=use_lang, model=use_model)
    obj = _http_json(url, body, c["api_key"], timeout=120)
    raw = _extract_audio_bytes(obj, c["api_key"])
    if not raw:
        raise RuntimeError("Qwen3-TTS 未返回音频")
    return raw


def clone_voice(settings, audio, ref_text=None, prefix="drama"):
    """创建复刻音色，返回 voice_id。audio 可以是路径 / data URI / URL。"""
    c = cfg(settings)
    if c.get("dry_run"):
        return "dry_run_voice_id"
    if not key_ready(settings):
        raise RuntimeError(MISSING_KEY)
    audio_s = str(audio or "").strip()
    if not audio_s:
        raise RuntimeError(MISSING_REF_AUDIO)
    if os.path.isfile(audio_s):
        audio_s = file_to_data_url(audio_s)
    if local_ready(settings):
        base = c["local_endpoint"]
        url = base + "/voice/clone" if not base.endswith("clone") else base
        body = {"ref_audio": audio_s, "ref_text": ref_text or "", "prefix": _safe_prefix(prefix)}
        obj = _http_json(url, body, c.get("api_key") or "local", timeout=180)
        vid = _extract_voice_id(obj)
        if not vid:
            raise RuntimeError("本地音色克隆未返回 voice_id")
        return vid
    url = c["base_url"] + ENROLL_PATH
    body = build_clone_body(audio_s, target_model=c["vc_model"], prefix=prefix, ref_text=ref_text)
    obj = _http_json(url, body, c["api_key"], timeout=120)
    vid = _extract_voice_id(obj)
    if not vid:
        raise RuntimeError("音色克隆未返回 voice_id")
    # 轮询就绪（最多约 30 秒）
    qurl = url
    for _ in range(30):
        q = _http_json(qurl, build_query_voice_body(vid), c["api_key"], timeout=30)
        out = q.get("output") if isinstance(q.get("output"), dict) else q
        status = str((out or {}).get("status") or "").upper()
        if status in ("OK", "SUCCESS", "READY", ""):
            # 空状态视为创建接口已同步完成
            if status in ("OK", "SUCCESS", "READY") or _ == 0:
                if status:
                    break
        if status and status not in ("DEPLOYING", "PENDING", "PROCESSING"):
            raise RuntimeError("音色状态异常：%s" % status)
        time.sleep(1)
    return vid
