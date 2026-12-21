# -*- coding: utf-8 -*-
"""精品资源：优秀精品 LoRA 目录（与 style_packs 解耦）。

- 主数据：data/curated_loras.json（可手改 / 日后扩展）
- 并入风格包已知 LoRA 元数据（无下载链则不编造 URL）
- 可选扫描本机 ComfyUI models/loras，仅标注本地是否存在，不发明外链
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

_APP_DIR = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_JSON = os.path.join(_APP_DIR, "data", "curated_loras.json")

# 仅收录部署脚本/报告里出现过的真实下载链；禁止编造。
_KNOWN_DOWNLOAD_URLS = {
    "darkness_xl_v20.safetensors": (
        "https://huggingface.co/JujoHotaru/lora/resolve/main/sdxl/darkness_xl_v20.safetensors"
    ),
    "fl4t_flat_color_illustrious_v01.safetensors": (
        "https://civitai.com/api/download/models/1602206"
    ),

    "hanfu_illustrious_v1.0.safetensors": (
        "https://hf-mirror.com/75dhsx/bolero537/resolve/main/hanfu_illustrious_V1.0.safetensors"
    ),
    "traditional_chinese_clothes_sdxl.safetensors": (
        "https://civitai.com/api/download/models/1282253"
    ),
    "add-detail-xl.safetensors": (
        "https://hf-mirror.com/LyliaEngine/add-detail-xl/resolve/main/add-detail-xl.safetensors"
    ),
    "hinatuningfacedetailer_sdxl-v2-rank256-pruned.safetensors": (
        "https://civitai.com/api/download/models/285546"
    ),
    "lighting_slider_alpha1.0.safetensors": (
        "https://civitai.com/api/download/models/558248"
    ),
    "lighting slider_alpha1.0_rank4_noxattn_last.safetensors": (
        "https://civitai.com/api/download/models/558248"
    ),
    "sdxl_film_photography_style_betav0.4.safetensors": (
        "https://civitai.com/api/download/models/180569"
    ),
    "touch_of_grain.safetensors": (
        "https://civitai.com/api/download/models/2025226"
    ),
    "illustrious_xianxia_v1.safetensors": (
        "https://civitai.com/api/download/models/1089103"
    ),
    "illustrious_xianxia_-_v1.safetensors": (
        "https://civitai.com/api/download/models/1089103"
    ),
    "illumina_bloomxl-illustrious_style.safetensors": (
        "https://civitai.com/api/download/models/1949498"
    ),
    "ink_black_and_whiteillust.safetensors": (
        "https://civitai.com/api/download/models/2169738"
    ),
    "celestink.safetensors": (
        "https://civitai.com/api/download/models/2421826"
    ),
    "cinematic_glow_illustrious_v01.safetensors": (
        "https://civitai.com/api/download/models/2229885"
    ),
    "draft_v0.1.safetensors": (
        "https://civitai.com/api/download/models/2229885"
    ),
    "cinematic-lite.safetensors": (
        "https://civitai.com/api/download/models/287434"
    ),
    "jk.safetensors": (
        "https://civitai.com/api/download/models/1408713"
    ),
    "fl4t.safetensors": (
        "https://huggingface.co/Sytcs/flat/resolve/main/fl4t.safetensors"
    ),
    "anime-cel-shaded.safetensors": (
        "https://huggingface.co/strkyyy/anime-cel-shaded/resolve/main/anime-cel-shaded.safetensors"
    ),
    "eyes-for-illustrious-lora-perfect-anime-eyes.safetensors": (
        "https://huggingface.co/Muapi/eyes-for-illustrious-lora-perfect-anime-eyes/resolve/main/eyes-for-illustrious-lora-perfect-anime-eyes.safetensors"
    ),
    "detailer-tool-concept-lora-illustriousxl.safetensors": (
        "https://huggingface.co/Muapi/detailer-tool-concept-lora-illustriousxl/resolve/main/detailer-tool-concept-lora-illustriousxl.safetensors"
    ),
    "anti25d_xl_v10.safetensors": (
        "https://huggingface.co/JujoHotaru/lora/resolve/main/sdxl/anti25d_xl_v10.safetensors"
    ),
    "facelightup_xl_v20.safetensors": (
        "https://huggingface.co/JujoHotaru/lora/resolve/main/sdxl/facelightup_xl_v20.safetensors"
    ),
    "eyelashext_v10.safetensors": (
        "https://huggingface.co/JujoHotaru/lora/resolve/main/sdxl/eyelashext_v10.safetensors"
    ),
}


def _norm_file(name: str) -> str:
    return str(name or "").strip()


def _key(file_name: str) -> str:
    return _norm_file(file_name).lower()


def _catalog_path() -> str:
    return _DEFAULT_JSON


def load_seed_items(path: Optional[str] = None) -> List[Dict[str, Any]]:
    p = path or _catalog_path()
    try:
        with open(p, encoding="utf-8-sig") as f:
            doc = json.load(f)
    except Exception:
        return []
    items = doc.get("items") if isinstance(doc, dict) else doc
    if not isinstance(items, list):
        return []
    out: List[Dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        file_name = _norm_file(it.get("file") or it.get("name") or "")
        name = _norm_file(it.get("name") or file_name)
        if not name:
            continue
        row: Dict[str, Any] = {
            "id": _norm_file(it.get("id") or file_name or name),
            "name": name,
            "file": file_name or name,
        }
        if it.get("tags") is not None:
            row["tags"] = [str(t) for t in (it.get("tags") or [])]
        if it.get("trigger") is not None:
            row["trigger"] = str(it.get("trigger") or "").strip()
        if it.get("strength_hint") is not None and it.get("strength_hint") != "":
            try:
                row["strength_hint"] = float(it.get("strength_hint"))
            except Exception:
                pass
        elif it.get("strength") is not None and it.get("strength") != "":
            try:
                row["strength_hint"] = float(it.get("strength"))
            except Exception:
                pass
        for opt in ("preview", "download_url", "note"):
            if it.get(opt) is not None and str(it.get(opt)).strip():
                row[opt] = str(it.get(opt)).strip()
        if not row.get("download_url"):
            u = _KNOWN_DOWNLOAD_URLS.get(_key(row["file"]))
            if u:
                row["download_url"] = u
        out.append(row)
    return out


def _from_stylepacks() -> List[Dict[str, Any]]:
    try:
        import stylepacks
        packs = getattr(stylepacks, "STYLE_PACKS", {}) or {}
    except Exception:
        return []
    by_file: Dict[str, Dict[str, Any]] = {}
    for pack_name, pack in packs.items():
        if not isinstance(pack, dict):
            continue
        for x in pack.get("loras") or []:
            if not isinstance(x, dict):
                continue
            file_name = _norm_file(x.get("name") or "")
            if not file_name:
                continue
            k = _key(file_name)
            row = by_file.get(k) or {
                "id": os.path.splitext(file_name)[0],
                "name": os.path.splitext(file_name)[0].replace("_", " "),
                "file": file_name,
                "tags": [],
            }
            tags = list(row.get("tags") or [])
            for t in ("风格包", str(pack_name)):
                if t and t not in tags:
                    tags.append(t)
            row["tags"] = tags
            if x.get("trigger") and not row.get("trigger"):
                row["trigger"] = str(x.get("trigger")).strip()
            if x.get("strength") is not None and row.get("strength_hint") is None:
                try:
                    row["strength_hint"] = float(x.get("strength"))
                except Exception:
                    pass
            u = _KNOWN_DOWNLOAD_URLS.get(k)
            if u and not row.get("download_url"):
                row["download_url"] = u
            by_file[k] = row
    return list(by_file.values())


def _merge_fill(base: Dict[str, Any], extra: Dict[str, Any]) -> Dict[str, Any]:
    """base 优先；extra 只补缺字段，tags 做并集。"""
    row = dict(base)
    for kk, vv in extra.items():
        if kk == "tags":
            continue
        if row.get(kk) in (None, "", []):
            if vv not in (None, "", []):
                row[kk] = vv
    tags = []
    for t in list(base.get("tags") or []) + list(extra.get("tags") or []):
        s = str(t)
        if s and s not in tags:
            tags.append(s)
    if tags:
        row["tags"] = tags
    return row


def _local_lora_names() -> set:
    roots = [
        os.path.join(os.path.dirname(_APP_DIR), "ComfyUI", "models", "loras"),
        os.path.join(os.path.dirname(_APP_DIR), "models", "loras"),
    ]
    found = set()
    for root in roots:
        if not os.path.isdir(root):
            continue
        try:
            for name in os.listdir(root):
                low = name.lower()
                if low.endswith((".safetensors", ".pt", ".ckpt")):
                    found.add(low)
        except Exception:
            continue
    return found


def curated_loras(path: Optional[str] = None) -> List[Dict[str, Any]]:
    """合并 JSON 种子（优先）+ 风格包已知项；本机存在则 note 追加「本机已有」。"""
    merged: Dict[str, Dict[str, Any]] = {}

    # 先放风格包补丁，再以 JSON 种子覆盖/优先
    for it in _from_stylepacks():
        file_name = _norm_file(it.get("file") or it.get("name") or "")
        if not file_name:
            continue
        merged[_key(file_name)] = dict(it)

    for it in load_seed_items(path):
        file_name = _norm_file(it.get("file") or it.get("name") or "")
        if not file_name:
            continue
        k = _key(file_name)
        if k in merged:
            # 种子优先：以种子为 base，风格包只补缺
            merged[k] = _merge_fill(dict(it), merged[k])
        else:
            merged[k] = dict(it)

    local = _local_lora_names()
    out = list(merged.values())
    for row in out:
        file_name = _norm_file(row.get("file") or row.get("name") or "")
        row["file"] = file_name or row.get("file")
        if not row.get("id"):
            row["id"] = os.path.splitext(file_name)[0]
        if not row.get("name"):
            row["name"] = file_name
        if not row.get("download_url"):
            u = _KNOWN_DOWNLOAD_URLS.get(_key(file_name))
            if u:
                row["download_url"] = u
        if _key(file_name) in local:
            note = str(row.get("note") or "").strip()
            mark = "本机 models/loras 已检测到该文件"
            if mark not in note:
                row["note"] = (note + "；" + mark) if note else mark
        for drop in list(row.keys()):
            if row.get(drop) in (None, "", []) and drop not in ("id", "name", "file"):
                row.pop(drop, None)
    out.sort(key=lambda r: str(r.get("name") or r.get("file") or "").lower())
    return out


def curated_loras_payload() -> Dict[str, Any]:
    items = curated_loras()
    return {"ok": True, "count": len(items), "curated_loras": items}
