# -*- coding: utf-8 -*-
from pathlib import Path
import json, time
from datetime import datetime

log_path = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\_e2e_p0_log.json")
log = json.loads(log_path.read_text(encoding="utf-8")) if log_path.exists() else {}

now = datetime.now().strftime("%Y-%m-%d %H:%M")
report = f"""# P0-E2E 记录（remote 同步 / zone2 带参考 / compose 吃 clips / UI 自动绑定）

> 时间：{now}（Asia/Shanghai）  
> 机器：欢乐叶憨憨 · drama_desktop 8760  
> 剧集：`E:\\ComfyUI-aki\\ComfyUI-aki-v3.2\\ComfyUI\\output\\漫剧\\旧花轿\\`  
> **不含密钥 / 不含 SSH / Jupyter token**

---

## 结论一页

| # | 项 | 状态 | 说明 |
|---|---|---|---|
| 1 | 仙宫云 remote | **通** | 实例 `1o28zwtvwg1i88ct` 状态 running；Comfy 曾 503→502→`/system_stats` 200（约 20s 自愈，**未人工 boot**）；`/api/ping` → ComfyUI 0.39.1 |
| 2 | remote 参考同步 E2E | **通** | 4 张参考 `/upload/image` + `/view` 校验过（苏小满/媒婆/沈砚白 + 沈府后巷小门）；zone2 日志再同步本镜 2 张 |
| 3 | 带参考 zone2 镜002 | **通** | `img_channel=remote`；自动绑定 + 同步苏小满.png / 沈府后巷小门.png；`shots/镜002.png` 落盘约 1.5MB，mtime 本轮 |
| 4 | compose 吃 clips | **通** | `_build_plan`：镜 1/2/3/5 = **真 clips**；4/6–13 = Ken Burns；14 = 黑屏（无图无片）；成片已更新 |
| 5 | UI 一键自动绑定 | **通** | `EpisodePage`「参考素材库」按钮 → `POST /api/refs/autobind`；已 `npm run build` 同步到 `drama_desktop/ui/`（base `/ui/`） |

成片：`E:\\ComfyUI-aki\\ComfyUI-aki-v3.2\\ComfyUI\\output\\漫剧\\旧花轿\\成片.mp4`（约 17.6 MB，2026-10-31 17:31:53 Asia/Shanghai）

---

## 1) 仙宫云

- `comfy_url`：`https://1o28zwtvwg1i88ct-8188.container.x-gpu.com`（settings，密钥未回显）
- `img_channel`：`remote`
- XGC：`GET /open/instance/{{id}}` → **running**（浙江，RTX 4090 D）
- 初 ping：**503**（网关文案：实例可能正在启动中）→ 短暂 **502** → **200** `/system_stats`
- **未调用 boot**（实例已是 running，只是 Comfy 冷启动/网关抖动）
- 若再次长期 503 且 XGC status≠running：需用户在仙宫云开实例（本轮不在范围未强制开机）

---

## 2) remote 参考同步

前置：把 69B stub 参考升级为可解码 PNG（苏小满用镜002 缩略；其余纯色占位带标签），否则 LoadImage / 同步虽能过 size≥32 但图无效。

上传到远端 `output/漫剧/旧花轿/refs/{{character|scene}}/`，`/view` 头校验 PNG 魔数通过。zone2 运行时再次：

- `[remote] 参考已同步 …/refs/character/苏小满.png`
- `[remote] 参考已同步 …/refs/scene/沈府后巷小门.png`

autobind 后：`bound_char=13/14`（≈93%）、`bound_scene=14/14`、gate ok。

---

## 3) zone2 镜002

```
POST /api/run  {{mode:stage, stage:zone2, shots:[2], params:{{img_channel:remote, drama_name:旧花轿, reuse_csv:true}}}}
```

- pipeline：running → done，无 job_errors
- meta 镜2：`ref_image=["苏小满.png"]`，`ref_scene=沈府后巷小门.png`，`status=done`
- 产物：`shots/镜002.png` ≈1522967 B

---

## 4) compose 优先 clips

本机 `_build_plan` 断言（与成片同逻辑）：

| 类型 | 镜号 |
|---|---|
| **clips 真视频** | 1, 2, 3, 5 |
| Ken Burns 静图 | 4, 6, 7, 8, 9, 10, 11, 12, 13 |
| 黑屏垫 | 14（缺图缺片） |

镜2 ffmpeg 输入为 `clips/镜002.mp4`（无 `-loop 1`）。  
成片节点文案亦提示镜14缺图垫黑——与上表一致。

---

## 5) UI

改动：

| 路径 | 动作 |
|---|---|
| `desktop-ui/src/api/index.ts` | 新增 `refsAutobind` → `POST /api/refs/autobind` |
| `desktop-ui/src/pages/EpisodePage.tsx` | 「参考素材库」加「一键自动绑定」 |
| `drama_desktop/ui/` | vite build 同步（备份 `ui.bak-before-autobind-20261031-173500`） |

刷新 `http://127.0.0.1:8760/ui/` 即可见按钮（硬刷新以免旧 chunk）。

---

## 改动 / 产物文件

- 参考图（覆盖 stub）：`旧花轿/refs/character/*.png`、`refs/scene/沈府后巷小门.png`
- `shots/镜002.png`、`成片.mp4` 本轮更新
- UI 源 + `drama_desktop/ui` 如上
- 辅助脚本（可留可删）：`drama_desktop/_e2e_p0_run.py`、`_verify_compose_clips.py`、`_xgc_heal.py`、`_e2e_p0_log.json`

未改：工作流 JSON、CSV 五列、settings 密钥。

---

## 残留

1. 定妆/场景参考仍是**占位真 PNG**（非正式定妆照）；正式一致性请再跑「生成定妆照 / 场景图」。
2. clips 仅 001/002/003/005；其余镜 compose 仍 Ken Burns；要全真片需补 i2v。
3. 镜14 无图 → 成片黑屏垫。
4. 仙宫云若休眠后再 503，需用户开实例或再跑 heal 探测。
"""

out = Path(r"E:\漫剧工作流\_reports\P0-E2E记录.md")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(report, encoding="utf-8")

# append short section to P0落地记录
p0 = Path(r"E:\漫剧工作流\_reports\P0落地记录.md")
if p0.exists():
    old = p0.read_text(encoding="utf-8")
    if "P0-E2E记录" not in old:
        old += f"""

---

## E2E 续跑（{now} Asia/Shanghai）

详见同目录 [`P0-E2E记录.md`](./P0-E2E记录.md)。摘要：仙宫云通（503 自愈）；remote 参考同步 4/4；zone2 镜002 带 ref 通；compose 镜1/2/3/5 吃 clips；UI 已加「一键自动绑定」并同步 `/ui/`。
"""
        p0.write_text(old, encoding="utf-8")
print("WROTE", out)
print("bytes", out.stat().st_size)
