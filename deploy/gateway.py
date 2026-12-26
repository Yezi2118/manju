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
import faulthandler
import asyncio
import io
from collections import deque
import json
import os
import re
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path

# 现场排障：kill -USR1 <pid> 转储全部线程栈到 stderr
faulthandler.register(signal.SIGUSR1)

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

# ── 配置（全部可用环境变量覆盖）───────────────────────────────
PORT = int(os.environ.get("GATEWAY_PORT", "9100"))
TOKEN = os.environ.get("GATEWAY_TOKEN", "").strip()
UP_IMAGES = os.environ.get("UPSTREAM_IMAGES", "http://127.0.0.1:9101").rstrip("/")
UP_H3 = os.environ.get("UPSTREAM_H3", "http://127.0.0.1:9102").rstrip("/")
H3_MODE = os.environ.get("UPSTREAM_H3_MODE", "comfy").strip().lower()  # comfy | vllm（默认 comfy：ComfyUI H3 后端）
COMFY_URL = os.environ.get("COMFY_URL", "http://127.0.0.1:9106").rstrip("/")
COMFY_INPUT = Path(os.environ.get("COMFY_INPUT", "/root/deploy/comfyui/input"))
H3_UNET = os.environ.get("H3_UNET", "minimax_h3_fl2va_pruned_int8_convrot.safetensors")
H3_CLIP = os.environ.get("H3_CLIP", "qwen3vl_32b_minimax_h3_int8_convrot.safetensors")
H3_VAE = os.environ.get("H3_VAE", "minimax_h3_video_vae_fp16.safetensors")
H3_AUDIO_VAE = os.environ.get("H3_AUDIO_VAE", "minimax_h3_audio_vae_fp32.safetensors")
H3_STEPS = int(os.environ.get("H3_STEPS", "20"))
H3_TURBO = os.environ.get("H3_TURBO", "") == "1"
H3_TURBO_LORA = os.environ.get("H3_TURBO_LORA", "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors")
H3_TURBO_STEPS = int(os.environ.get("H3_TURBO_STEPS", "4"))
H3_TIMEOUT = int(os.environ.get("H3_TIMEOUT", "1800"))
UP_TTS_CUSTOM = os.environ.get("UPSTREAM_TTS_CUSTOM", "http://127.0.0.1:9103").rstrip("/")
UP_TTS_BASE = os.environ.get("UPSTREAM_TTS_BASE", "http://127.0.0.1:9105").rstrip("/")
UP_MUSIC = os.environ.get("UPSTREAM_MUSIC", "http://127.0.0.1:9104").rstrip("/")
UP_LLM = os.environ.get("UPSTREAM_LLM", "http://127.0.0.1:9107").rstrip("/")

# ── GPU 显存自动调度（无人值守核心）──────────────────────────────
# 出视频要独占 GPU（H3 ~24G），出图/配音/配乐按需让位；本模块按端口探测
# 服务状态，用部署目录里的交接脚本（video_prep/image_prep/voice_prep）
# 自动切换。GATEWAY_AUTOSWAP=0 可整体关闭。
DEPLOY_DIR = Path(__file__).resolve().parent
AUTOSWAP = os.environ.get("GATEWAY_AUTOSWAP", "1") != "0"
_SWAP_LOCK = threading.Lock()
_VIDEO_FLAG = {"active": False, "ts": 0.0}


def _port_up(port: int) -> bool:
    for path in ("/health", "/v1/models"):
        try:
            r = _client.get(f"http://127.0.0.1:{port}{path}", timeout=2)
            if r.status_code < 500:
                return True
        except Exception:
            continue
    return False


def _run_swap_script(name: str, timeout: int = 300) -> None:
    script = DEPLOY_DIR / name
    if not script.exists():
        script = Path("/tmp") / name
    if not script.exists():
        return
    try:
        subprocess.run(["bash", str(script)], timeout=timeout,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    except Exception:
        pass


def _ensure_images() -> None:
    """出图前：确保出图服务在线（image_prep 内部先拉配音占位，约 2-4 分钟冷启）。"""
    if not AUTOSWAP or _port_up(9101):
        return
    with _SWAP_LOCK:
        if _port_up(9101):
            return
        _stop_llm()
        _run_swap_script("image_prep.sh", timeout=540)


def _ensure_tts() -> None:
    """配音前：先让 ComfyUI 释放缓存的视频模型，再拉起 TTS。"""
    if not AUTOSWAP or _port_up(9103):
        return
    with _SWAP_LOCK:
        if _port_up(9103):
            return
        _stop_llm()
        _run_swap_script("voice_prep.sh", timeout=420)


def _stop_llm() -> None:
    """停自托管 LLM，给出图/配音/视频让显存（bf16 8B 权重 16G，24G 卡无法共存）。"""
    if not _port_up(9107):
        return
    subprocess.run(["bash", str(DEPLOY_DIR / "service_stop.sh"), "llm"],
                   timeout=90, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    for _ in range(24):
        if not _port_up(9107):
            return
        time.sleep(5)


def _ensure_llm() -> None:
    """LLM 请求前：确保 9107 在线；显存不够时由 llm_prep.sh 先停出图/配音（错峰）。"""
    if not AUTOSWAP or _port_up(9107):
        return
    with _SWAP_LOCK:
        if _port_up(9107):
            return
        _run_swap_script("llm_prep.sh", timeout=900)


def _video_window() -> None:
    """出视频前：独占 GPU（停出图+配音），并记录窗口供闲置回收。"""
    if not AUTOSWAP:
        return
    with _SWAP_LOCK:
        _run_swap_script("video_prep.sh")
    _VIDEO_FLAG["active"] = True
    _VIDEO_FLAG["ts"] = time.time()


def _gpu_reaper() -> None:
    """视频批次结束且闲置 10 分钟 → 自动恢复出图+配音常驻。"""
    while True:
        time.sleep(45)
        try:
            if not (AUTOSWAP and _VIDEO_FLAG["active"]):
                continue
            if time.time() - _VIDEO_FLAG["ts"] < 600:
                continue
            with _lock:
                busy = any(t.get("status") in ("running", "pending") for t in _tasks.values())
            if busy:
                _VIDEO_FLAG["ts"] = time.time()
                continue
            with _SWAP_LOCK:
                if _port_up(9101):
                    _VIDEO_FLAG["active"] = False
                    continue
                _run_swap_script("image_prep.sh", timeout=540)
                _VIDEO_FLAG["active"] = False
        except Exception:
            pass

# ── 自动调度结束 ────────────────────────────────────────────────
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

_lock = threading.RLock()  # 可重入：h3_create 持锁期间会调 _save_tasks（同样加锁），Lock 会自死锁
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
    await asyncio.to_thread(_ensure_images)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体必须是 JSON")
    images = body.pop("image", None) or []
    if isinstance(images, str):
        images = [images]
    if not images:
        def _txt2img():
            return _client.post(f"{UP_IMAGES}/v1/images/generations", json=body,
                                headers={"Authorization": request.headers.get("authorization", "")},
                                timeout=300)
        try:
            # 同步 httpx 调用必须丢进线程：在 async 处理器里直接调会冻结整个事件循环
            # （出图 30-90s 期间 healthz/其他请求全部超时——2026-12-25 整晚卡死的元凶）
            r = await asyncio.to_thread(_txt2img)
        except Exception:
            r = None
        if r is None or r.status_code >= 500:
            # sglang broker 偶发退出（health 503）：重拉实例后重试一次，不丢请求
            await asyncio.to_thread(_ensure_images)
            r = await asyncio.to_thread(_txt2img)
        if "json" not in r.headers.get("content-type", ""):
            return JSONResponse(content={"data": []}, status_code=r.status_code)
        out = r.json()
        # sglang 返回 url/file_path 引用；桌面端契约要内嵌 b64_json → 就地补齐
        for item in out.get("data") or []:
            if item.get("b64_json"):
                continue
            blob = b""
            fp = item.get("file_path")
            if fp and Path(fp).exists():
                blob = Path(fp).read_bytes()
            elif item.get("url"):
                u = str(item["url"])
                fr = await asyncio.to_thread(
                    _client.get, f"{UP_IMAGES}{u}" if u.startswith("/") else u)
                if fr.status_code < 400:
                    blob = fr.content
            if blob:
                item["b64_json"] = base64.b64encode(blob).decode()
        # 响应瘦身：PNG→JPEG（SSH 隧道流量 -95%，防平台限流断连）
        for item in (out.get("data") or []):
            if isinstance(item, dict) and item.get("b64_json"):
                item["b64_json"] = await asyncio.to_thread(_shrink_b64, item["b64_json"])
        _persist_handles(out)
        return JSONResponse(content=out, status_code=r.status_code)
    # i2i：桌面端发的是 data URI 数组 → SGLang 的编辑端点吃 multipart 文件
    files, blobs = [], []
    for i, it in enumerate(images):
        if str(it).startswith("http"):
            blobs.append((await asyncio.to_thread(_client.get, str(it))).content)
        else:
            blobs.append(_decode_data_uri(str(it)))
        files.append(("image", (f"ref{i}.png", blobs[-1], "image/png")))
    form = {"prompt": (None, str(body.get("prompt", ""))),
            "response_format": (None, "b64_json")}
    if body.get("size"):
        form["size"] = (None, str(body["size"]))
    def _i2i():
        return _client.post(f"{UP_IMAGES}/v1/images/edits", data=form, files=files,
                            timeout=300)
    try:
        r = await asyncio.to_thread(_i2i)
    except Exception:
        r = None
    if r is None or r.status_code >= 500:
        await asyncio.to_thread(_ensure_images)
        r = await asyncio.to_thread(_i2i)
    if r.status_code >= 400:
        raise HTTPException(status_code=r.status_code, detail=f"出图上游错误：{r.text[:400]}")
    out = r.json()
    for item in (out.get("data") or []):
        if isinstance(item, dict) and item.get("b64_json"):
            item["b64_json"] = await asyncio.to_thread(_shrink_b64, item["b64_json"])
    _persist_handles(out)
    return JSONResponse(content=out)


# ── 出视频：MiniMax v2 协议 → vLLM-Omni /v1/videos 或 ComfyUI（后台执行）──
def _persist_handles(out: dict) -> None:
    """生成图字节留在云机：OUT_DIR 存档 + 响应附带 gateway_file 句柄（i2v 免重传）。"""
    try:
        for item in (out or {}).get("data") or []:
            if not isinstance(item, dict) or item.get("gateway_file"):
                continue
            b64 = item.get("b64_json")
            if not b64:
                continue
            blob = base64.b64decode(b64)
            name = f"gw_{uuid.uuid4().hex[:16]}.png"
            (OUT_DIR / name).write_bytes(blob)
            item["gateway_file"] = name
    except Exception:
        pass


def _shrink_b64(b64: str, quality: int = 92) -> str:
    """PNG b64 → JPEG b64（体积 ~7MB → ~300KB）。

    ⭐ 为什么必须压：桌面经 SSH 隧道取图，26 镜 × 7MB 的持续大流量会把
       仙宫云 SSH 网关打到限流（banner 报错、隧道反复断）——2026-12-26 实测。
       JPEG q92 对出图/剪辑首帧足够；PIL 不可用时原样返回。
    """
    if not b64:
        return b64
    try:
        from PIL import Image  # 延迟导入；images/gateway venv 通常都有
        raw = base64.b64decode(b64)
        im = Image.open(io.BytesIO(raw))
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=quality)
        return base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return b64


def _first_frame_blob(image_uri: str) -> bytes:
    """首帧解析：gateway: 句柄直接读云端存档，免上行。"""
    if str(image_uri).startswith("gateway:"):
        p = OUT_DIR / str(image_uri).split("gateway:", 1)[1]
        return p.read_bytes()
    if str(image_uri).startswith("data:"):
        return _decode_data_uri(image_uri)
    return _client.get(image_uri).content


def _png_size(blob: bytes):
    if blob[:8] == b"\x89PNG\r\n\x1a\n" and blob[12:16] == b"IHDR":
        return int.from_bytes(blob[16:20], "big"), int.from_bytes(blob[20:24], "big")
    return None


def _comfy_size(body: dict, image_uri: str | None):
    size = _ratio_size(body.get("ratio"))
    w, h = (int(x) for x in size.split("x")) if size else (1344, 768)
    if image_uri and str(body.get("ratio") or "") == "adaptive":
        dims = _png_size(_first_frame_blob(image_uri))
        if dims:
            w, h = max(32, dims[0] // 32 * 32), max(32, dims[1] // 32 * 32)
    return w, h


def _comfy_graph(prompt: str, w: int, h: int, length: int, input_name: str | None):
    steps = H3_TURBO_STEPS if H3_TURBO else H3_STEPS
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": H3_UNET, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": H3_CLIP, "type": "minimax", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": H3_VAE}},
        "4": {"class_type": "VAELoader", "inputs": {"vae_name": H3_AUDIO_VAE}},
        "5": {"class_type": "MiniMaxH3ImageToVideo", "inputs": {
            "clip": ["2", 0], "vae": ["3", 0], "prompt": prompt,
            "width": w, "height": h, "length": length}},
        "6": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["5", 0]}},
        "7": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["5", 0], "negative": ["6", 0],
            "latent_image": ["5", 1], "seed": int.from_bytes(os.urandom(4), "big"),
            "steps": steps, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple",
            "denoise": 1.0}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "10": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["7", 0], "vae": ["4", 0]}},
        "11": {"class_type": "CreateVideo", "inputs": {"images": ["8", 0], "fps": 24, "audio": ["10", 0]}},
        "9": {"class_type": "SaveVideo", "inputs": {"video": ["11", 0],
               "filename_prefix": "video/MiniMax_H3", "format": "auto", "codec": "auto"}},
    }
    if H3_TURBO:
        g["12"] = {"class_type": "LoraLoader", "inputs": {
            "lora_name": H3_TURBO_LORA, "strength_model": 1.0, "strength_clip": 0.0,
            "model": ["1", 0], "clip": ["2", 0]}}
        g["7"]["inputs"]["model"] = ["12", 0]
    if input_name:
        g["20"] = {"class_type": "LoadImage", "inputs": {"image": input_name}}
        g["5"]["inputs"]["first_frame"] = ["20", 0]
    return g


def _comfy_drive(task_id: str, prompt: str, body: dict, image_uri: str | None) -> bytes:
    w, h = _comfy_size(body, image_uri)
    length = _frames_for(body.get("duration") or 5)
    input_name = None
    if image_uri:
        blob = _first_frame_blob(image_uri)
        input_name = f"h3_{task_id}.png"
        COMFY_INPUT.mkdir(parents=True, exist_ok=True)
        (COMFY_INPUT / input_name).write_bytes(blob)
    graph = _comfy_graph(prompt, w, h, length, input_name)
    r = _client.post(f"{COMFY_URL}/prompt", json={"prompt": graph, "client_id": "gateway"})
    if r.status_code >= 400:
        raise RuntimeError(f"ComfyUI /prompt {r.status_code}: {r.text[:300]}")
    pid = r.json()["prompt_id"]
    deadline = time.time() + H3_TIMEOUT
    st = {}
    while time.time() < deadline:
        time.sleep(8)
        try:
            hres = _client.get(f"{COMFY_URL}/history/{pid}")
            st = (hres.json() or {}).get(pid) if hres.status_code == 200 else {}
        except Exception:  # noqa: BLE001 —— 轮询抖动容忍
            st = {}
        if st:
            status = st.get("status", {})
            if status.get("status_str") == "error":
                raise RuntimeError(f"ComfyUI 执行失败: {json.dumps(status)[:400]}")
            if status.get("completed"):
                break
    else:
        raise RuntimeError(f"ComfyUI 超时（>{H3_TIMEOUT}s）")
    fname = subfolder = ""
    for node_out in (st.get("outputs") or {}).values():
        for key in ("images", "gifs", "videos"):
            for item in node_out.get(key) or []:
                if str(item.get("filename", "")).endswith((".mp4", ".mov", ".webm")):
                    fname, subfolder = item["filename"], item.get("subfolder", "")
    if not fname:
        raise RuntimeError(f"ComfyUI 未产出视频: {json.dumps(st.get('outputs'))[:300]}")
    v = _client.get(f"{COMFY_URL}/view", params={"filename": fname, "subfolder": subfolder, "type": "output"})
    if v.status_code >= 400 or not v.content:
        raise RuntimeError(f"ComfyUI /view {v.status_code}")
    return v.content


@app.post("/v2/video_generation")
async def h3_create(request: Request):
    _auth(request)
    await asyncio.to_thread(_video_window)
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
        try:
            if H3_MODE == "comfy":
                mp4 = _comfy_drive(task_id, prompt, body, image_uri)
            else:
                mp4 = _vllm_drive(prompt, body, image_uri)
            out = OUT_DIR / f"{task_id}.mp4"
            out.write_bytes(mp4)
            rec["status"], rec["file"] = "succeeded", out.name
        except Exception as e:  # noqa: BLE001 —— 任务线程兜底，错误进查询接口
            rec["status"], rec["error"] = "failed", str(e)[:500]
        finally:
            _save_tasks()

    def _vllm_drive(prompt: str, body: dict, image_uri: str | None) -> bytes:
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
            if str(image_uri).startswith("gateway:"):
                blob = _first_frame_blob(image_uri)
                image_uri = "data:image/png;base64," + base64.b64encode(blob).decode()
            payload["image"] = image_uri  # data URI 直传；字段名待现场核实（README）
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
        return mp4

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
    blobs = _decode_data_uri(ref) if ref.startswith("data:") \
        else (await asyncio.to_thread(_client.get, ref)).content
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
    await asyncio.to_thread(_ensure_tts)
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
    r = await asyncio.to_thread(_client.post, f"{upstream}/v1/audio/speech",
                                json=payload, timeout=180)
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
    r = await asyncio.to_thread(_client.post, f"{UP_MUSIC}/{rest}",
                                content=body, headers=headers, timeout=180)
    return Response(content=r.content, status_code=r.status_code,
                    media_type=r.headers.get("content-type", "application/octet-stream"))


# ── 自托管 LLM：OpenAI 兼容透传（剧本/分镜/字幕文字三件套）──────
@app.api_route("/llm/{rest:path}", methods=["POST", "GET"])
async def llm_proxy(rest: str, request: Request):
    _auth(request)
    await asyncio.to_thread(_ensure_llm)
    body = await request.body()
    headers = {"Content-Type": request.headers.get("content-type", "application/json"),
               "Authorization": request.headers.get("authorization", "")}
    if request.method == "GET":
        r = await asyncio.to_thread(_client.get, f"{UP_LLM}/{rest}",
                                    headers=headers, timeout=120)
    else:
        r = await asyncio.to_thread(_client.post, f"{UP_LLM}/{rest}",
                                    content=body, headers=headers, timeout=120)
    return Response(content=r.content, status_code=r.status_code,
                    media_type=r.headers.get("content-type", "application/json"))


_batch_queue = deque()
_BATCH_WORKER = {"running": False}


def _batch_worker() -> None:
    """批量视频串行执行：整批共用一次显存交接，GPU 镜间零等待。"""
    while _batch_queue:
        tid, t = _batch_queue.popleft()
        rec = _tasks.get(tid) or {}
        rec["status"] = "running"
        _save_tasks()
        try:
            prompt = str(t.get("prompt") or "")
            image_uri = ("gateway:" + str(t["gateway_file"])) if t.get("gateway_file") else None
            body = {"duration": t.get("duration") or 5, "ratio": t.get("ratio") or "adaptive"}
            mp4 = _comfy_drive(tid, prompt, body, image_uri)
            out = OUT_DIR / f"{tid}.mp4"
            out.write_bytes(mp4)
            rec["status"], rec["file"] = "succeeded", out.name
        except Exception as e:  # noqa: BLE001
            rec["status"], rec["error"] = "failed", str(e)[:500]
        _save_tasks()
    _BATCH_WORKER["running"] = False


@app.post("/v2/video_batch")
async def h3_batch(request: Request):
    _auth(request)
    body = await request.json()
    tasks_in = body.get("tasks") or []
    if not isinstance(tasks_in, list) or not tasks_in:
        raise HTTPException(status_code=400, detail="tasks 不能为空")
    await asyncio.to_thread(_video_window)
    ids = []
    for t in tasks_in:
        if not isinstance(t, dict):
            continue
        tid = uuid.uuid4().hex[:16]
        with _lock:
            _tasks[tid] = {"status": "queued", "created": time.time(),
                           "prompt": str(t.get("prompt") or "")[:120], "error": ""}
        ids.append(tid)
        _batch_queue.append((tid, t))
    _save_tasks()
    if not _BATCH_WORKER["running"]:
        _BATCH_WORKER["running"] = True
        threading.Thread(target=_batch_worker, daemon=True).start()
    return {"ok": True, "task_ids": ids}


@app.post("/upload/{name}")
async def upload_file(name: str, request: Request):
    """资产回填通道：仅接受 gw_NNN.png 句柄档命名，供「数据不出云机」补建存档。"""
    _auth(request)
    if not re.fullmatch(r"gw_[0-9]{1,4}\.png", name):
        raise HTTPException(status_code=400, detail="非法文件名")
    blob = await request.body()
    if not blob:
        raise HTTPException(status_code=400, detail="空请求体")
    (OUT_DIR / name).write_bytes(blob)
    return {"ok": True, "name": name, "size": len(blob)}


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
    # 缓存版：绝不在事件循环里同步探测上游（6上游x2尝试x5s会把healthz卡死60s，
    # 曾把整个网关卡死）。后台线程每15s刷新 _UPSTREAM_STATUS。
    with _UPSTREAM_LOCK:
        st = dict(_UPSTREAM_STATUS)
    return {"ok": True, "tasks": len(_tasks), "voices": len(_voices()),
            "upstreams": st}


_UPSTREAM_STATUS = {"images": "init", "h3": "init", "llm": "init",
                    "tts_custom": "init", "tts_base": "init", "music": "init"}
_UPSTREAM_LOCK = threading.Lock()


def _probe_upstream(url: str) -> str:
    try:
        r = _client.get(f"{url}/health", timeout=5)
        return "ok" if r.status_code < 500 else f"http{r.status_code}"
    except Exception:
        try:
            r = _client.get(f"{url}/v1/models", timeout=5)
            return "ok" if r.status_code < 500 else f"http{r.status_code}"
        except Exception:
            return "down"


def _upstream_probe_loop() -> None:
    while True:
        try:
            st = {"images": _probe_upstream(UP_IMAGES), "h3": _probe_upstream(UP_H3),
                  "llm": _probe_upstream(UP_LLM),
                  "tts_custom": _probe_upstream(UP_TTS_CUSTOM),
                  "tts_base": _probe_upstream(UP_TTS_BASE),
                  "music": _probe_upstream(UP_MUSIC)}
            with _UPSTREAM_LOCK:
                _UPSTREAM_STATUS.clear()
                _UPSTREAM_STATUS.update(st)
        except Exception:
            pass
        time.sleep(15)


threading.Thread(target=_upstream_probe_loop, daemon=True).start()
threading.Thread(target=_gpu_reaper, daemon=True).start()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")
