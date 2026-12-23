# -*- coding: utf-8 -*-
"""更新缺口清单 + 场景图冒烟日记。"""
from __future__ import annotations

import os
import time

REPORTS = r"E:\漫剧工作流\_reports"
DESK = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop"
ZONE = "Asia/Shanghai"


def now_label():
    # box/machine should already be Asia/Shanghai
    return time.strftime("%Y-%m-%d %H:%M") + " Asia/Shanghai"


def write_smoke(path_png: str, seconds: float, extras: dict):
    p = os.path.join(REPORTS, "场景图E2E冒烟.md")
    os.makedirs(REPORTS, exist_ok=True)
    body = f"""# 场景图 E2E 冒烟

> 时间：{now_label()}  
> 对齐：定妆照 `/api/characters/sheets` → 场景图 `/api/scenes/sheets`

## 结果

- **状态**：已通（本机 API 冒烟）
- **通道**：settings.img_channel=remote（仙宫云 Comfy）
- **剧集**：旧花轿
- **落盘**：`refs/scene/`（与素材库 / 分镜卡 `ref_scene` 一致）
- **产物**：`{path_png}`
- **耗时**：约 {seconds:.1f}s

## 入口

- 后端：`scenesheet.py` + `app.py` `/api/scenes/sheets`
- 前端：剧本与设定页「场景设定」→「生成场景图」
- 禁手：未改工作流 JSON

## 未做

- 从剧本/分镜自动提取场景设定
- 自动把场景图挂到各镜 `ref_scene`
- remote 参考图同步到仙宫云 input
- 定妆+场景双参考强制约束 SD 出图（IP-Adapter 等）

## 其它

{extras}
"""
    open(p, "w", encoding="utf-8", newline="\n").write(body)
    # also copy beside desk for continuity with 定妆照 doc naming if present
    try:
        open(os.path.join(DESK, "场景图E2E冒烟.md"), "w", encoding="utf-8", newline="\n").write(body)
    except Exception as e:
        print("desk copy warn", e)
    print("WROTE", p)


def patch_gap(path_png: str):
    gap = os.path.join(REPORTS, "漫剧全链路缺口清单.md")
    if not os.path.isfile(gap):
        print("gap missing", gap)
        return
    s = open(gap, encoding="utf-8").read()
    stamp = now_label()
    block = f"""
## 更新（{stamp}）· P0 场景图一键生成

**状态变更**：`/api/scenes/sheets` + 前端「生成场景图」→ **已通（已冒烟）**；旧花轿至少 1 张落在 `refs/scene/`。  
产物示例：`{path_png}`  
详见 `_reports/场景图E2E冒烟.md`。

仍缺口：自动提取场景、自动绑 `ref_scene`、remote 参考同步、双参考硬约束、LTX/i2v。

"""
    if "P0 场景图一键生成" in s:
        print("gap already has scenesheet update")
    else:
        # insert after title / first update if any
        lines = s.splitlines(True)
        # after first heading block
        insert_at = 0
        for i, ln in enumerate(lines[:40]):
            if ln.startswith("## "):
                insert_at = i
                break
        if insert_at == 0:
            lines.insert(1, block)
        else:
            lines.insert(insert_at, block)
        s = "".join(lines)

    # flip table rows if present
    s = s.replace(
        "| **场景图自动生成** | **缺口** | 无 `/api/...scene` 生成；仅上传单槽 `ref_scene`；旧花轿 **无 `scene/`** |",
        "| **场景图自动生成** | **已通**（2026-10-31 冒烟） | API+UI「生成场景图」；remote；落盘 `refs/scene/`；旧花轿已有至少 1 张 |",
    )
    s = s.replace(
        "| B | **场景图一键生成** | 仅上传 | 场景描述/分镜环境 → `scene/<名>.png` |",
        "| B | **场景图一键生成** | **已通**（2026-10-31） | 场景设定 → 生成 → `refs/scene/<名>.png` + ref/list 可见 |",
    )
    open(gap, "w", encoding="utf-8", newline="\n").write(s)
    print("UPDATED", gap)


def append_diary(path_png: str, seconds: float):
    diary = os.path.join(REPORTS, "工作日记.md")
    line = (
        f"\n## {now_label()} · 场景图一键生成\n\n"
        f"- 交付：`/api/scenes/sheets` + 剧本页「生成场景图」，落盘 `refs/scene/`\n"
        f"- 冒烟：旧花轿 `{path_png}`（约 {seconds:.1f}s，remote）\n"
        f"- 未做：自动提取/自动绑镜/remote 参考同步/双参考硬约束\n"
    )
    prev = open(diary, encoding="utf-8").read() if os.path.isfile(diary) else "# 漫剧工作日记\n"
    open(diary, "w", encoding="utf-8", newline="\n").write(prev + line)
    print("DIARY", diary)


if __name__ == "__main__":
    import json, sys
    path = sys.argv[1] if len(sys.argv) > 1 else ""
    sec = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
    write_smoke(path, sec, {"note": "apply from update_docs.py"})
    patch_gap(path)
    append_diary(path, sec)
