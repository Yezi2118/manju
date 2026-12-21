# 漫剧工作流（manju）

剧本 → 分镜 → 出图 → 出视频 → 配音 → 配乐 → 成片的**单机桌面**自动生成流水线。

产品理念：机器做 80%，人只在关键节点微调 —— **分镜级可编辑 + 单镜重生成**（重跑一镜绝不重跑全流程、绝不重复计费）。

## 组成

| 目录 | 说明 |
|---|---|
| `drama_desktop/` | 桌面端编排后端：纯 Python 标准库（零第三方依赖），HTTP + WebSocket，常驻端口 8760 |
| `desktop-ui/` | 桌面端前端：React 18 + Semi Design，Vite 构建，产物由后端静态托管 |
| `_oneclick/` | Windows 一键安装器源码（C#） |

生成引擎依托本地 ComfyUI（自研 11 个节点 + 87 节点端到端工作流，7 阶段编排），同时支持多家云端厂商直连通道。

## 能力一览

- 剧本导入（粘贴 / txt / docx / md / pdf）→ LLM 自动分镜（镜号 / 场景 / 景别 / 画面描述 / 台词 五列表）
- 分镜编辑：逐镜提示词、景别、运镜（11 维词表）、时长、参考图（定妆照 + 场景图双参考）
- 出图通道：Gemini / Seedream / Flux / Qwen-Image / Liblib / 本地 SDXL 等
- 出视频通道：Kling / Seedance / MiniMax H3 / 本地 LTX / Wan 等
- 配音：系统音色 / 音色克隆（Qwen3-TTS）；配乐：MiniMax Music3
- 成片合成、封面、NTS 情绪曲线与角色出场诊断、成本护栏、资产批准门闸

## 开源模型通道（进行中）

四个关键生成节点支持自建开源服务，在设置里填 endpoint 即可切换，程序不自动下载权重：

| 节点 | 模型 | 本地服务协议 |
|---|---|---|
| 文生图 / 图生图 | Qwen-Image 2.1 | OpenAI 兼容 `POST /v1/images/generations` |
| 文生视频 / 图生视频 | MiniMax H3-Base（开源权重） | 仿官方 `POST /v2/video_generation` + 任务轮询 |
| 配音 / 音色克隆 | Qwen3-TTS | OpenAI 兼容 `POST /v1/audio/speech` |
| 背景音乐 | MiniMax Music3 | SGLang-Omni `POST /v1/audio/speech` |

部署目标：云端 GPU 服务器或本地 GPU 机器均可。部署脚本将随开发进度补充。

## 运行

```text
后端：  cd drama_desktop && python app.py        # 纯标准库，需 Python 3.8+
前端：  cd desktop-ui && npm install && npm run dev   # /api 代理到 127.0.0.1:8760
```

完整产品以分发包形式交付（轻装版 / 安装包 / 绿色整合包），运行数据、模型与密钥不在本仓库内。
