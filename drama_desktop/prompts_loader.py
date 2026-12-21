# -*- coding: utf-8 -*-
"""Load drama prompt packs from disk (local + cloud).

Search order:
1) env DRAMA_PROMPTS_DIR
2) /root/xg-data/drama_prompts  (仙宫云持久盘)
3) <this_package>/prompts
4) sibling drama_desktop/prompts (when running under ComfyUI custom_nodes)
"""
from __future__ import annotations

import os
from pathlib import Path

_CLOUD = Path("/root/xg-data/drama_prompts")


def prompt_dirs():
    dirs = []
    env = (os.environ.get("DRAMA_PROMPTS_DIR") or "").strip()
    if env:
        dirs.append(Path(env))
    dirs.append(_CLOUD)
    here = Path(__file__).resolve().parent
    dirs.append(here / "prompts")
    # custom_nodes/comfyui_drama_pipeline -> ../../../drama_desktop/prompts (aki layout)
    # or sibling under drama_desktop when loader lives there
    if here.name == "comfyui_drama_pipeline":
        dirs.append(here / "prompts")
        # ComfyUI/custom_nodes/comfyui_drama_pipeline -> ../../../../drama_desktop/prompts
        cand = here.parents[2] / "drama_desktop" / "prompts"  # .../ComfyUI-aki-v3.2/drama_desktop
        dirs.append(cand)
        cand2 = here.parents[3] / "drama_desktop" / "prompts" if len(here.parents) > 3 else None
        if cand2:
            dirs.append(cand2)
    return dirs


def load_prompt(name: str, default: str = "") -> str:
    name = str(name or "").strip()
    if not name:
        return default
    if not name.endswith((".md", ".txt")):
        name = name + ".md"
    for d in prompt_dirs():
        try:
            p = Path(d) / name
            if p.is_file():
                txt = p.read_text(encoding="utf-8", errors="replace").strip()
                if txt:
                    return txt
        except Exception:
            continue
    return default


def zone1_four_round_rules() -> str:
    """Round1+2+4 rules for DramaScriptToStoryboard system prompt.

    Round3（定妆）不进拆镜节点，由 characters/extract 单独注入。
    Round4 强化「每镜画面提示词」质量（景别/色调/动作前帧/角色外貌一致）。
    """
    parts = []
    r1 = load_prompt("zone1_round1_text_to_storyboard")
    r2 = load_prompt("zone1_round2_av_optimize")
    r4 = load_prompt("zone1_round4_shot_prompts")
    if r1:
        parts.append("【四轮·第1轮 文本→初版分镜规则】\n" + r1)
    if r2:
        parts.append("【四轮·第2轮 视听优化规则】\n" + r2)
    if r4:
        parts.append("【四轮·第4轮 分镜绘画提示词规则】\n" + r4)
    if not parts:
        return ""
    parts.append(
        "【输出格式覆盖】以上规则用于提升镜头与画面提示词质量；"
        "最终只输出竖线分隔纯文本行（镜号|画面提示词|台词|时长|运镜|情绪|关键人物），"
        "禁止 Markdown 表格与解释。"
    )
    return "\n\n".join(parts)


def charsheet_round3() -> str:
    return load_prompt("zone1_round3_charsheet")


def shot_prompt_round4() -> str:
    return load_prompt("zone1_round4_shot_prompts")


def writing_formula() -> str:
    return load_prompt("writing_formula")
