# -*- coding: utf-8 -*-
"""开源四服务权重下载与校验（ModelScope 优先，HF 回退，断点续传）。

用法：
  python download_models.py --tier 24g [--root /root/autodl-tmp/models] [--only images,tts]

清单分五组（--only 可选组合）：
  images    Qwen-Image 2.1 全量 checkpoint（SGLang-Diffusion 用，~32GB）
  images-t  Qwen-Image 2.1 Turbo（可选 8 步加速档）
  tts       Qwen3-TTS 1.7B CustomVoice + Base（两个各 ~3.4GB；Base 用于克隆）
  music3    MiniMax-Music3（~57.4GB）
  h3-comfy  Comfy-Org 的 H3 INT8 量化包（走 ComfyUI 原生节点的 24G 实用路线）
  h3-server MiniMaxAI/MiniMax-H3 官方 BF16（vLLM-Omni/SGLang 服务器路线，~270GB！默认不下）

默认 --tier 只影响提示信息；实际下哪组由 --only 决定（缺省 = images,tts,music3,h3-comfy）。
校验：目录非空 + 总体积 ≥ 预期下限；官方未公布逐文件 sha256 的标注 skip-hash。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

# 本脚本常由 venv 里的 python 直接调用（PATH 不含 venv/bin），CLI（modelscope/hf）
# 装在同一个 venv——用 sys.prefix 定位环境 bin 目录并置顶注入 PATH；
# 不能用 sys.executable.resolve()：venv 的 python 是指向基座的符号链接，会穿透
_BIN = str(Path(sys.prefix) / "bin")
_ENV = {**os.environ, "PATH": _BIN + os.pathsep + os.environ.get("PATH", "")}

# repo 清单：ms = ModelScope id（已核实的才填），hf = HuggingFace id
# 出处：deploy/README-部署.md「出处与待核实」一节
MANIFEST = {
    "images": {
        "dir": "qwen-image-2.1",
        "min_gb": 25,
        "entries": [
            {"ms": "Qwen/Qwen-Image-2.1", "hf": "Qwen/Qwen-Image-2.1", "min_gb": 24,
             "note": "HF 已核实（SGLang cookbook）；ModelScope 镜像 id 待核实，命令会自动尝试"},
        ],
    },
    "images-t": {
        "dir": "qwen-image-2.1-turbo",
        "min_gb": 25,
        "entries": [
            {"hf": "Qwen/Qwen-Image-2.1-Turbo", "note": "可选加速档；HF 已核实"},
        ],
    },
    "tts": {
        "dir": "qwen3-tts",
        "min_gb": 5,
        "entries": [
            {"ms": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", "hf": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
             "sub": "custom", "min_gb": 3, "note": "预置音色（Cherry 等）；魔搭镜像已核实"},
            {"ms": "Qwen/Qwen3-TTS-12Hz-1.7B-Base", "hf": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
             "sub": "base", "min_gb": 3, "note": "克隆（ref_audio+ref_text）；魔搭镜像已核实"},
        ],
    },
    "music3": {
        "dir": "minimax-music3",
        "min_gb": 50,
        "entries": [
            {"ms": "MiniMax/MiniMax-Music3", "hf": "MiniMaxAI/MiniMax-Music3", "min_gb": 45,
             "note": "两边均已核实存在；ModelScope 优先（HF CDN 在国内不稳）"},
        ],
    },
    "h3-comfy": {
        "dir": "minimax-h3-comfy",
        "min_gb": 30,
        "entries": [
            {"ms": "Comfy-Org/MiniMax-H3", "hf": "Comfy-Org/MiniMax-H3", "min_gb": 40,
             "files": ["diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                        "text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
                        "vae/minimax_h3_video_vae_fp16.safetensors",
                        "vae/minimax_h3_audio_vae_fp32.safetensors",
                        "loras/minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors"],
             "note": "ComfyUI 原生 H3 节点用；路径按 2026-11-15 仓库树核实"
                      "（diffusion_models/ text_encoders/ vae/ loras/ 前缀必须有）"},
        ],
    },
    "h3-server": {
        "dir": "minimax-h3",
        "min_gb": 250,
        "entries": [
            {"hf": "MiniMaxAI/MiniMax-H3", "gated": True,
             "note": "⚠️ HF 仓库 gated，需先 hf auth login 且获得访问批准；"
                      "每个分区 BF16 ~134GiB，两分区共 ~270GB，仅服务器路线需要"},
        ],
    },
}
DEFAULT_ONLY = "images,tts,music3,h3-comfy"


def _run(cmd: list[str]) -> bool:
    print("+", " ".join(cmd), flush=True)
    try:
        return subprocess.call(cmd, env=_ENV) == 0
    except FileNotFoundError:
        print(f"  （{cmd[0]} 不存在，跳过该通道）", flush=True)
        return False


def dir_total(dirpath: Path) -> int:
    if not dirpath.exists():
        return 0
    # .incomplete/.tmp 是断点续传的半成品，不能计入"已下载"体积
    return sum(f.stat().st_size for f in dirpath.rglob("*")
               if f.is_file() and not f.name.endswith((".incomplete", ".tmp", ".part")))


def download_entry(entry: dict, root: Path) -> tuple[bool, str]:
    sub = str(entry.get("sub") or "")
    dest = root / sub if sub else root
    if entry.get("files"):
        # 按文件名抓取（h3-comfy 用）：优先 ModelScope CLI 的单文件模式，失败回退 HF
        ok_all = True
        for fn in entry["files"]:
            if not _fetch_file(entry, fn, dest):
                ok_all = False
        return ok_all, str(dest)
    # "已下载"判定：条目声明了 min_gb 才走快速通道，且必须 ≥ 期望体积才算完
    # ——半成品/残留一律放行给下载器去续传补齐（images 曾被 .incomplete 骗过）
    expected = entry.get("min_gb")
    if expected and dir_total(dest) >= int(expected * 2**30):
        return True, str(dest)
    ms, hf = entry.get("ms"), entry.get("hf")
    if ms and shutil.which("modelscope", path=_ENV["PATH"]) and _run(["modelscope", "download", "--model", ms, "--local_dir", str(dest)]):
        return True, str(dest)
    if hf:
        if entry.get("gated") and not _hf_logged_in():
            return False, f"{hf} 是 gated 仓库：先 `hf auth login` 并获得访问批准"
        if _run(["hf", "download", hf, "--local-dir", str(dest)]) or \
           _run(["huggingface-cli", "download", hf, "--local-dir", str(dest)]):
            return True, str(dest)
        if ms and shutil.which("modelscope", path=_ENV["PATH"]) is None:
            print("提示：未装 modelscope CLI，可 `pip install modelscope` 后重试走魔搭", flush=True)
    return False, "两条通道都失败"


def _fetch_file(entry: dict, fn: str, dest: Path) -> bool:
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / fn
    if target.exists() and target.stat().st_size > 1_000_000:
        print(f"SKIP {fn}（已存在）", flush=True)
        return True
    # 魔搭单文件优先（机房里最稳最快），失败再走 hf（Xet 后端需 HF_HUB_DISABLE_XET=1）
    ms = entry.get("ms")
    if ms and shutil.which("modelscope", path=_ENV["PATH"]) and \
       _run(["modelscope", "download", "--model", ms, fn, "--local_dir", str(dest)]) and \
       target.exists() and target.stat().st_size > 1_000_000:
        return True
    ok = _run(["hf", "download", entry["hf"], fn, "--local-dir", str(dest)])
    if not ok:
        print(f"WARN {fn} 单文件下载失败；如目录仍缺该文件，请到 {entry['hf']} 页面核对其实际路径", flush=True)
    return target.exists() and target.stat().st_size > 1_000_000


def _hf_logged_in() -> bool:
    from huggingface_hub import HfApi  # noqa: PLC0415
    try:
        return bool(HfApi().whoami())
    except Exception:
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tier", choices=["24g", "48g", "80g"], default="24g")
    ap.add_argument("--root", default=str(Path(__file__).parent / "models"))
    ap.add_argument("--only", default=DEFAULT_ONLY, help="逗号分隔组名，见文件头注释")
    args = ap.parse_args()
    root = Path(args.root)
    root.mkdir(parents=True, exist_ok=True)
    groups = [g.strip() for g in args.only.split(",") if g.strip()]
    results: dict[str, str] = {}
    for g in groups:
        spec = MANIFEST.get(g)
        if not spec:
            print(f"未知组：{g}（可用：{', '.join(MANIFEST)}）")
            continue
        dest = root / spec["dir"]
        ok_all, notes = True, []
        for entry in spec["entries"]:
            ok, where = download_entry(entry, dest)
            ok_all = ok_all and ok
            notes.append(where)
        total_gb = dir_total(dest) / 2**30
        size_ok = total_gb >= spec["min_gb"]
        results[g] = f"{'OK' if ok_all and size_ok else 'FAIL'} {total_gb:.1f}GB -> {dest}"
        print(f"[{g}] {results[g]}", flush=True)
        if not size_ok and ok_all:
            print(f"[{g}] 警告：体积 {total_gb:.1f}GB 低于预期下限 {spec['min_gb']}GB，请人工核对是否下全")
    print("== SUMMARY ==")
    print(json.dumps(results, ensure_ascii=False, indent=1))
    return 0 if all(v.startswith("OK") for v in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
