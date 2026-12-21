# -*- coding: utf-8 -*-
"""漫剧开源通道网关（单文件 FastAPI）。

把桌面端已实现的四个「本地 endpoint」客户端协议，映射到自建开源模型服务：

  桌面端 → 网关(9100)                      网关 → 上游
  ---------------------------------------------------------------
  POST /qwen/v1/images/generations      → SGLang-Diffusion :9101
      （body 带 image 时转成 multipart /v1/images/edits）
  POST /v2/video_generation             → vLLM-Omni H3 :9102 /v1/videos
  GET  /v2/query/video_generation/{id}     （网关内做异步任务表，
  POST /voice/clone                        上游按同步方式调用）
  POST /v1/audio/speech                 → TTS CustomVoice :9103 /
                                           TTS Base(克隆) :9105
  /music3/*                             → SGLang-Omni :9104 原样透传

桌面端要求：TTS 必须返回 JSON（audio.data 为 base64）；H3 走宽松解析；
图片返回 {"data":[{"b64_json":...}]}；配乐可吃原始字节。本网关全部满足。

启动：GATEWAY_TOKEN=可选共享令牌 UPSTREAM_* 各上游地址 python gateway.py
依赖：fastapi uvicorn httpx（pip install fastapi "uvicorn[standard]" httpx）
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

# ── 配置（全部可用环境变量覆盖）───────────────────────────────
PORT = int(os.environ.get("GATEWAY_PORT", "9100"))
TOKEN = os.environ.get("GATEWAY_TOKEN", "").strip()
UP_IMAGES = os.environ.get("UPSTREAM_IMAGES", "http://127.0.0.1:9101").rstrip("/")
UP_H3 = os.environ.get("UPSTREAM_H3", "http://127.0.0.1:9102").rstrip("/")
UP_TTS_CUSTOM = os.environ.get("UPSTREAM_TTS_CUSTOM", "http://127.0.0.1:9103").rstrip("/")
UP_TTS_BASE = os.environ.get("UPSTREAM_TTS_BASE", "http://127.0.0.1:9105").rstrip("/")
UP_MUSIC = os.environ.get("UPSTREAM_MUSIC", "http://127.0.0.1:9104").rstrip("/")
DATA = Path(os.environ.get("GATEWAY_DATA", str(Path(__file__).parent / "gateway_data")))
OUT_DIR = DATA / "outputs"
VOICE_DIR = DATA / "voices"
JOURNAL = DATA / "tasks.json"
for p in (OUT_DIR, VOICE_DIR):
    p.mkdir(parents=True, exist_ok=True)

# H3 任务态内存表（journal 落盘防重启丢历史）
_tasks: dict[str, dict] = {}
if JOURNAL.exists():
    try:
        _tasks = json.loads(JOURNAL.read_text(encoding="utf-8"))
    except Exception:
        _tasks = {}

_lock = threading.Lock()
app = FastAPI(title="manju-open-gateway", version="1.0")
_client = httpx.Client(trust_env=False, timeout=httpx.Timeout(3600.0, connect=15.0))


def _save_tasks() -> None:
    with _lock:
        JOURNAL.write_text(json.dumps(_tasks, ensure_ascii=False, indent=1), encoding="utf-8")


def _auth(request: Request) -> None:
    if not TOKEN:
        return
    got = request.headers.get("authorization", "")
    if got.replace("Bearer", "").replace("bearer", "").strip() != TOKEN:
        raise HTTPException(status_code=401, detail="网关令牌不匹配")


def _abs_base(request: Request) -> str:
    """构造对外绝对地址：优先 X-Forwarded-Proto（仙宫云 HTTPS 映射）。"""
    scheme = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("host") or f"127.0.0.1:{PORT}"
    return f"{scheme}://{host}"


def _decode_data_uri(uri: str) -> bytes:
    m = re.match(r"data:[^;]+;base64,(.+)$", uri.strip(), re.S)
    if not m:
        raise HTTPException(status_code=400, detail="参考图仅支持 data:image/...;base64 或 http(s) URL")
    try:
        return base64.b64decode(m.group(1))
    except binascii.Error as e:
        raise HTTPException(status_code=400, detail=f"base64 解码失败：{e}")


def _ratio_size(ratio: str) -> str | None:
    """H3-Base 短边 768、32 对齐（官方：1344x768 为 16:9 原生画布）。"""
    table = {
        "9:16": (768, 1344), "16:9": (1344, 768), "1:1": (768, 768),
        "3:4": (768, 1024), "4:3": (1024, 768), "2:3": (768, 1152),
        "3:2": (1152, 768),
    }
    dims = table.get(str(ratio or "").strip())
    return f"{dims[0]}x{dims[1]}" if dims else None


def _frames_for(duration_s: float) -> int:
    """H3 帧网格：17k+5 @ 24fps（官方 ComfyUI 指南）。5s→124 帧。"""
    raw = max(1.0, float(duration_s)) * 24.0
    k = max(1, round((raw - 5) / 17.0))
    return 17 * k + 5


# ── 出图：JSON 直通；带参考图 → 转 /v1/images/edits multipart ──
@app.post("/qwen/v1/images/generations")
async def images_generate(request: Request):
    _auth(request)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体必须是 JSON")
    images = body.pop("image", None) or []
    if isinstance(images, str):
        images = [images]
    if not images:
        r = _client.post(f"{UP_IMAGES}/v1/images/generations", json=body,
                         headers={"Authorization": request.headers.get("authorization", "")})
        return JSONResponse(content=r.json() if "json" in r.headers.get("content-type", "") else {"data": []},
                            status_code=r.status_code)
    # i2i：桌面端发的是 data URI 数组 → SGLang 的编辑端点吃 multipart 文件
    files, blobs = [], []
    for i, it in enumerate(images):
        if str(it).startswith("http"):
            blobs.append(_client.get(str(it)).content)
        else:
            blobs.append(_decode_data_uri(str(it)))
        files.append(("image", (f"ref{i}.png", blobs[-1], "image/png")))
    form = {"prompt": (None, str(body.get("prompt", ""))),
            "response_format": (None, "b64_json")}
    if body.get("size"):
        form["size"] = (None, str(body["size"]))
    r = _client.post(f"{UP_IMAGES}/v1/images/edits", data=form, files=files)
    if r.status_code >= 400:
        raise HTTPException(status_code=r.status_code, detail=f"出图上游错误：{r.text[:400]}")
    return JSONResponse(content=r.json())


# ── 出视频：MiniMax v2 协议 → vLLM-Omni /v1/videos（同步后台执行）──
@app.post("/v2/video_generation")
async def h3_create(request: Request):
    _auth(request)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体必须是 JSON")
    content = body.get("content") or []
    prompt = ""
    image_uri = None
    for part in content:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text":
            prompt = str(part.get("text") or "")
        elif part.get("type") == "image_url":
            image_uri = str((part.get("image_url") or {}).get("url") or "") or image_uri
    task_id = uuid.uuid4().hex[:16]
    rec = {"status": "running", "created": time.time(),
           "prompt": prompt[:120], "error": ""}
    with _lock:
        _tasks[task_id] = rec
        _save_tasks()

    def drive() -> None:
        payload: dict = {
            "prompt": prompt,
            "extra_params": {"task": "fl2va" if image_uri else "t2va"},
        }
        size = _ratio_size(body.get("ratio"))
        if image_uri and body.get("ratio") == "adaptive":
            size = None  # 首帧比例自适应：交给上游取图推断（待现场核实字段）
        if size:
            payload["size"] = size
        payload["frames"] = _frames_for(body.get("duration") or 5)
        if image_uri:
            payload["image"] = image_uri  # data URI 直传；字段名待现场核实（README）
        try:
            r = _client.post(f"{UP_H3}/v1/videos", json=payload)
            ct = r.headers.get("content-type", "")
            if r.status_code >= 400:
                raise RuntimeError(f"上游 {r.status_code}: {r.text[:300]}")
            mp4 = b""
            if "json" in ct:
                obj = r.json()
                url = ""
                for key in ("url", "video_url", "file_url", "download_url"):
                    if isinstance(obj.get(key), str):
                        url = obj[key]
                        break
                if url:
                    mp4 = _client.get(url).content
                else:
                    b64 = str(obj.get("b64_json") or obj.get("video_b64") or "")
                    if b64:
                        mp4 = base64.b64decode(b64)
            else:
                mp4 = r.content
            if not mp4:
                raise RuntimeError("上游未返回视频字节")
            out = OUT_DIR / f"{task_id}.mp4"
            out.write_bytes(mp4)
            rec["status"], rec["file"] = "succeeded", out.name
        except Exception as e:  # noqa: BLE001 —— 任务线程兜底，错误进查询接口
            rec["status"], rec["error"] = "failed", str(e)[:500]
        finally:
            _save_tasks()

    threading.Thread(target=drive, daemon=True).start()
    return {"task_id": task_id}


@app.get("/v2/query/video_generation/{task_id}")
async def h3_query(task_id: str, request: Request):
    _auth(request)
    rec = _tasks.get(task_id)
    if not rec:
        raise HTTPException(status_code=404, detail="任务不存在")
    base = _abs_base(request)
    out: dict = {"task_id": task_id, "status": rec["status"]}
    if rec["status"] == "succeeded" and rec.get("file"):
        url = f"{base}/files/{rec['file']}"
        out["task"] = {"status": "succeeded", "file": {"download_url": url},
                       "video_url": url, "content": {"url": url}}
    elif rec["status"] == "failed":
        out["task"] = {"status": "failed", "error": rec.get("error", "")}
        out["error"] = rec.get("error", "")
    else:
        out["task"] = {"status": rec["status"]}
    return out


# ── 配音：克隆注册 + 按音色路由到 Base / CustomVoice 上游 ──
def _voices() -> dict:
    f = DATA / "voices.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


@app.post("/voice/clone")
async def voice_clone(request: Request):
    _auth(request)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体必须是 JSON")
    ref = str(body.get("ref_audio") or "").strip()
    if not ref:
        raise HTTPException(status_code=400, detail="缺少 ref_audio")
    blobs = _decode_data_uri(ref) if ref.startswith("data:") else _client.get(ref).content
    prefix = re.sub(r"[^0-9A-Za-z_-]", "", str(body.get("prefix") or "drama")) or "drama"
    vid = f"{prefix}_{uuid.uuid4().hex[:8]}"
    (VOICE_DIR / f"{vid}.wav").write_bytes(blobs)
    voices = _voices()
    voices[vid] = {"ref_audio": ref, "ref_text": str(body.get("ref_text") or ""),
                   "file": f"{vid}.wav"}
    (DATA / "voices.json").write_text(json.dumps(voices, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"voice_id": vid}


@app.post("/v1/audio/speech")
async def speech(request: Request):
    _auth(request)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体必须是 JSON")
    voices = _voices()
    vid = str(body.get("voice") or "").strip()
    payload = {k: v for k, v in body.items() if k != "model"}  # 上游单模型，去掉桌面端的云端模型名
    if vid in voices:
        v = voices[vid]
        ref = v.get("ref_audio") or ""
        if not ref.startswith("data:"):
            path = VOICE_DIR / str(v.get("file") or "")
            blob = path.read_bytes() if path.exists() else _decode_data_uri(ref)
            ref = "data:audio/wav;base64," + base64.b64encode(blob).decode()
        payload.update({"task_type": "Base", "ref_audio": ref,
                        "non_streaming_mode": True,
                        **({"ref_text": v["ref_text"]} if v.get("ref_text") else {})})
        upstream = UP_TTS_BASE
    else:
        upstream = UP_TTS_CUSTOM
    r = _client.post(f"{upstream}/v1/audio/speech", json=payload)
    if r.status_code >= 400:
        raise HTTPException(status_code=r.status_code, detail=f"TTS 上游错误：{r.text[:400]}")
    return {"audio": {"data": base64.b64encode(r.content).decode()}}


@app.get("/v1/tts/voices")
async def list_voices():
    return {"voices": [{"voice_id": k, "ref_text": v.get("ref_text", "")} for k, v in _voices().items()]}


# ── 配乐：原样透传（桌面端可吃原始 wav 字节）──────────────────
@app.post("/music3/{rest:path}")
async def music_proxy(rest: str, request: Request):
    _auth(request)
    body = await request.body()
    headers = {"Content-Type": request.headers.get("content-type", "application/json"),
               "Authorization": request.headers.get("authorization", "")}
    r = _client.post(f"{UP_MUSIC}/{rest}", content=body, headers=headers)
    return Response(content=r.content, status_code=r.status_code,
                    media_type=r.headers.get("content-type", "application/octet-stream"))


@app.get("/files/{name}")
async def files(name: str, request: Request):
    _auth(request)
    if not re.fullmatch(r"[0-9a-f]{16}\.mp4", name):
        raise HTTPException(status_code=400, detail="非法文件名")
    p = OUT_DIR / name
    if not p.exists():
        raise HTTPException(status_code=404, detail="成片尚未生成")
    return FileResponse(p, media_type="video/mp4", filename=name)


@app.get("/healthz")
async def healthz():
    def probe(url: str) -> str:
        try:
            r = _client.get(f"{url}/health", timeout=5)
            return "ok" if r.status_code < 500 else f"http{r.status_code}"
        except Exception:
            try:
                r = _client.get(f"{url}/v1/models", timeout=5)
                return "ok" if r.status_code < 500 else f"http{r.status_code}"
            except Exception:
                return "down"
    return {"ok": True, "tasks": len(_tasks), "voices": len(_voices()),
            "upstreams": {"images": probe(UP_IMAGES), "h3": probe(UP_H3),
                          "tts_custom": probe(UP_TTS_CUSTOM), "tts_base": probe(UP_TTS_BASE),
                          "music": probe(UP_MUSIC)}}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")
