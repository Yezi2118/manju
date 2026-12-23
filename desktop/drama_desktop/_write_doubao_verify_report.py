# -*- coding: utf-8 -*-
from pathlib import Path
from datetime import datetime
import json

now = datetime.now()  # box/machine already Asia/Shanghai
ts = now.strftime("%Y%m%d-%H%M")
stamp = now.strftime("%Y-%m-%d %H:%M") + "（Asia/Shanghai）"

smoke = json.loads(Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\_doubao_live_smoke.json").read_text(encoding="utf-8"))
retry = json.loads(Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\_doubao_chat_retry.json").read_text(encoding="utf-8"))

body = f"""# 豆包 / 火山方舟 ARK 验通

时间：{stamp}

## 结论

| 项 | 结果 |
|----|------|
| Key 落盘 | **PASS**（settings 有 `doubao_api_key`，masked=`ark-…8fa2`，len=46） |
| 鉴权连通 | **PASS**（`GET /api/v3/models` → 138 个模型） |
| 文本冒烟 Seed Evolving | **FAIL**（模型未开通 / 配置 ID 偏差） |
| 通道切换落盘 | **PASS**（`img_channel=doubao` / `video_channel=doubao` / `llm_provider=doubao`） |
| 运行时加载 | **PASS**（已重启 8760；bootstrap `cloud.doubao.ready=true`） |

**总评：Key 有效且通道已切到豆包；对话调用失败，需在方舟控制台开通模型。**

## 1. Settings（密钥已脱敏）

- `doubao_api_key`: 有，masked=`ark-…8fa2`
- `doubao_base_url`: `https://ark.cn-beijing.volces.com/api/v3`
- `doubao_llm_model`（当前）: `doubao-seed-evolving-latest-version` ⚠️ 文档/模型列表正式 ID 为 `doubao-seed-evolving`
- `doubao_img_model`: `doubao-seedream-5-0-pro-260628`（在 /models 列表中）
- `doubao_vid_model`: `doubao-seedance-2-0-260128`（在 /models 列表中）
- `doubao_dry_run`: false
- `img_channel` / `video_channel` / `llm_provider`: 均为 `doubao`
- `llm_base_url` / `llm_model`: 已同步为方舟 base + Seed Evolving 系列

## 2. 8760

- 验通前进程仍是旧内存配置（bootstrap 仍显示 deepseek / remote）。
- 已 `Stop-Process` 后以 `--port 8760 --no-browser --force-new` 重启；HTTP 200。
- 重启后 bootstrap：`cloud.doubao.ready=true`，`key_masked=ark-…8fa2`，settings 通道均为 doubao。
- `app.img_channel` / `app.video_channel` 裁决结果均为 `doubao`。

## 3. 廉价冒烟

### 3.1 Models list（优先、最便宜）

- `GET https://ark.cn-beijing.volces.com/api/v3/models`
- **PASS**：count=138；含 `doubao-seed-evolving`、Seedream 5.0 / Seedance 2.0 等。

### 3.2 Chat ping

配置模型 `doubao-seed-evolving-latest-version`：

```
HTTP 404
code=ModelNotOpen
message=Your account 2133783486 has not activated the model doubao-seed-evolving-latest-version. Please activate the model service in the Ark Console.
```

纠正为文档 ID `doubao-seed-evolving` 再试：

```
HTTP 404
code=ModelNotOpen
message=... has not activated the model doubao-seed-evolving ...
```

其它候选（seed-1-6-lite / flash、1-5-lite 等）均为：

```
code=InvalidEndpointOrModel.NotFound
message=The model or endpoint … does not exist or you do not have access to it.
```

### 3.3 Seedream

未做付费出图；鉴权已由 models list 证明。待控制台开通 Seedream 后再测。

## 4. 你需要做的

1. 打开 [火山方舟控制台](https://console.volcengine.com/ark) → 模型开通 / 推理接入点。
2. 至少开通：**`doubao-seed-evolving`**（文本）；按需开通 Seedream / Seedance。
3. 建议把界面/设置里的 LLM 模型 ID 从 `doubao-seed-evolving-latest-version` 改成 **`doubao-seed-evolving`**（与官方一致）。
4. 开通后再点一次文本页或让我复测 chat ping。

## 5. 未做 / 刻意跳过

- 未发起 Seedream / Seedance 付费生成。
- 未改你的 API Key；报告与日志仅含 masked 形式。
- 未启动仙宫云。
"""

out_dir = Path(r"E:\漫剧工作流\_reports")
out_dir.mkdir(parents=True, exist_ok=True)
name = f"豆包验通-{ts}.md"
out = out_dir / name
out.write_text(body, encoding="utf-8")
latest = out_dir / "豆包验通-latest.md"
latest.write_text(body, encoding="utf-8")
print("WROTE", out)
print("WROTE", latest)
print("PASS_AUTH=1 PASS_CHANNEL=1 FAIL_CHAT=1")
