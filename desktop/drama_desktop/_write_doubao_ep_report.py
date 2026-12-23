# -*- coding: utf-8 -*-
from pathlib import Path
from datetime import datetime
import json

now = datetime.now()
ts = now.strftime("%Y%m%d-%H%M")
stamp = now.strftime("%Y-%m-%d %H:%M") + "（Asia/Shanghai）"

ping = json.loads(Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\_doubao_chat_ep_ping.json").read_text(encoding="utf-8"))
http = ping.get("http")
body = str(ping.get("body") or "")
body_short = body[:500].replace("\n", " ")
chat_pass = bool(ping.get("pass") and http == 200)
model_not_open = bool(ping.get("model_not_open")) or ("ModelNotOpen" in body)
access_denied = "AccessDenied" in body

before = {
    "llm_model": "doubao-seed-evolving-latest-version",
    "doubao_llm_model": "doubao-seed-evolving-latest-version",
    "doubao_img_model": "doubao-seedream-5-0-pro-260628",
    "doubao_vid_model": "doubao-seedance-2-0-260128",
}
after = {
    "llm_model": "ep-20261101120953-2l55z",
    "doubao_llm_model": "ep-20261101120953-2l55z",
    "doubao_img_model": "ep-20261101121113-244n7",
    "doubao_vid_model": "doubao-seedance-2-0-260128",  # unchanged; Seedance ep not created
}

overall = "PASS" if chat_pass else "FAIL"
chat_row = "**PASS**（HTTP 200）" if chat_pass else f"**FAIL**（HTTP {http}；code={'AccessDenied' if access_denied else ('ModelNotOpen' if model_not_open else 'other')}）"

body_md = f"""# 豆包 / 火山方舟 ARK 验通（接入点 ep- 接线）

时间：{stamp}

## 结论

| 项 | 结果 |
|----|------|
| Settings 文本模型接线 | **PASS**（`llm_model` / `doubao_llm_model` → `ep-20261101120953-2l55z`） |
| Settings Seedream 接线 | **PASS**（`doubao_img_model` → `ep-20261101121113-244n7`） |
| Settings Seedance / 视频 | **SKIP / 保持原值**（`doubao_vid_model=doubao-seedance-2-0-260128`；视频 ep 尚未创建） |
| 代码 fallback 默认值 | **PASS**（`doubao.py` / `app.py` DEFAULTS 同步文本+出图 ep；视频默认未动） |
| 8760 重启加载 | **PASS**（PID 换新；HTTP 200；bootstrap `cloud.doubao.llm_model/img_model` 已是新 ep） |
| Key 落盘 | **PASS**（masked=`ark-…8fa2`，len=46） |
| 廉价 Chat ping（仅文本 ep） | {chat_row} |
| ModelNotOpen 是否消失 | **是（对该 ep- 调用）**：不再返回 `ModelNotOpen`；改为 **`AccessDenied`（403）** |
| Seedream / Seedance 付费调用 | **未做**（按要求避免花费） |

**总评：{overall}（接线完成；对话未通）。** 成功标准「`ep-20261101120953-2l55z` chat → 200」未达成。

## 1. Settings before → after（密钥脱敏）

| 字段 | 更新前 | 更新后 |
|------|--------|--------|
| `doubao_api_key` / `llm_api_key` | masked=`ark-…8fa2` | 不变 |
| `doubao_base_url` / `llm_base_url` | `https://ark.cn-beijing.volces.com/api/v3` | 不变 |
| `llm_model` | `{before['llm_model']}` | `{after['llm_model']}` |
| `doubao_llm_model` | `{before['doubao_llm_model']}` | `{after['doubao_llm_model']}` |
| `doubao_img_model` | `{before['doubao_img_model']}` | `{after['doubao_img_model']}` |
| `doubao_vid_model` | `{before['doubao_vid_model']}` | `{after['doubao_vid_model']}`（未改） |
| `img_channel` / `video_channel` / `llm_provider` | `doubao` | 不变 |

代码 fallback：
- `doubao.py`：`DEFAULT_LLM_MODEL=ep-20261101120953-2l55z`，`DEFAULT_IMG_MODEL=ep-20261101121113-244n7`，`DEFAULT_VID_MODEL` 仍为 Seedance 旧 ID
- `app.py` DEFAULTS：同上

## 2. 8760

- 旧进程 PID 44876 已停；新进程监听 `127.0.0.1:8760`，首页 HTTP 200。
- bootstrap：`cloud.doubao.ready=true`，`llm_model=ep-20261101120953-2l55z`，`img_model=ep-20261101121113-244n7`，`vid_model=doubao-seedance-2-0-260128`，`key_masked=ark-…8fa2`。

## 3. 廉价 Chat ping（ARK 直连）

- URL：`POST https://ark.cn-beijing.volces.com/api/v3/chat/completions`
- model：`ep-20261101120953-2l55z`
- prompt：`只回复一个字：通`（`max_tokens=8`）
- **HTTP {http}**
- body 摘要：`{body_short}`

对照：
- 基础模型名 `doubao-seed-evolving` / `doubao-seed-evolving-latest-version` 仍为 **404 ModelNotOpen**（账号 `2133783486` 未开通预置点）。
- `GET /models` 仍只有目录模型名，**不含**自定义 `ep-…`（正常；自定义接入点不进该列表）。
- 未调用 Seedream 出图 / Seedance 视频。

## 4. 你需要做的（若要让 chat 变 200）

1. 在 [方舟控制台](https://console.volcengine.com/ark) 确认接入点 `ep-20261101120953-2l55z` 状态为健康，且与当前 API Key **同账号 / 同项目**。
2. 若 Key 是项目级/IAM 受限 Key：给该 Key 授予该推理接入点的调用权限，或改用有权限的 API Key 写回 `doubao_api_key` / `llm_api_key`。
3. Seedance 视频 ep 创建后，把 ID 发来写入 `doubao_vid_model`（当前刻意保留旧值）。
4. 修好权限后再跑一次廉价 chat；不要先跑 Seedream/Seedance 付费。

## 5. 未做 / 刻意跳过

- 未发起 Seedream / Seedance 付费生成。
- 未改 API Key 原文；报告仅含 masked。
- 未创建视频接入点。
"""

out_dir = Path(r"E:\漫剧工作流\_reports")
out_dir.mkdir(parents=True, exist_ok=True)
name = f"豆包验通-{ts}.md"
out = out_dir / name
out.write_text(body_md, encoding="utf-8")
latest = out_dir / "豆包验通-latest.md"
latest.write_text(body_md, encoding="utf-8")
# restore accurate before/after note
Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\_ark_ep_prev.json").write_text(
    json.dumps({"before": before, "after": after, "chat": {"http": http, "pass": chat_pass, "model_not_open": model_not_open, "access_denied": access_denied}}, ensure_ascii=False, indent=2),
    encoding="utf-8",
)
print("WROTE", out)
print("WROTE", latest)
print("OVERALL", overall, "HTTP", http, "ModelNotOpen", model_not_open, "AccessDenied", access_denied)
