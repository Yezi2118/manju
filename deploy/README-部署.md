# 开源四服务部署包 · README

把桌面端的四个「本地 endpoint」通道接到**自建开源模型服务**上。两种部署路径：

| 路径 | 适用 | 用法 |
|---|---|---|
| **A（推荐）** | 仙宫云等 Jupyter 容器实例（容器内无 docker 权限） | `bash xgc_install.sh`，启动用 `service_start.sh` |
| B | 有 root 的通用 Linux GPU 服务器 | `docker compose up -d` |

## 端口与桌面端填法

网关 9100 是**唯一对外入口**（配乐也可走网关），仙宫云只需映射这一个 HTTP 端口。

| 桌面端设置项 | 填什么 |
|---|---|
| 出图 `qwen_img_local_endpoint` | `http://<实例地址>:9100/qwen` |
| 出视频 `minimax_h3_local_endpoint` | `http://<实例地址>:9100` |
| 配音 `qwen_tts_local_endpoint` | `http://<实例地址>:9100` |
| 配乐 `minimax_music_local_endpoint` | `http://<实例地址>:9100/music3` |

内部端口：9101 出图 · 9102 H3 · 9103 TTS-预置音色 · 9104 Music3 · 9105 TTS-克隆。全部只绑 127.0.0.1，外部不可直达。

可选安全：服务端设 `GATEWAY_TOKEN=xxx` 后，桌面端**各通道的 API Key 栏填同一个值**（网关按 Bearer 校验）。

## 显存档位与分时

桌面端流水线天然串行，单卡分时复用即可，不必多卡：

| 档位 | 常驻 | 按需（跑前 start、跑完 stop） |
|---|---|---|
| 24G（4090） | 网关 + 双 TTS（~8G） | **出图/视频/配乐严格分时**——出图峰值 22.7G（官方实测），与 TTS 同驻会 OOM |
| 48G | 网关 + 双 TTS + 出图 | H3 / Music3 按需 |
| 80G+ | 网关 + 双 TTS + 出图 + Music3 | H3 分时 |

⚠️ H3 两条路线按宿主资源二选一（见下「H3 路线」）。24G 单卡 + 小内存宿主 → **走 ComfyUI INT8 路线**；内存 ≥200GB → 服务器路线可行。

## H3 路线（二选一）

1. **服务器路线（本包默认）**：vLLM-Omni 单卡 + 块级 offload（官方 recipe）。官方权重 BF16 每分区 ~134GiB，两分区共 ~270GB 磁盘；单卡路线要求 **宿主内存 ≥200GB（推荐 384GB）**。启动 `bash service_start.sh h3`。HF 仓库是 gated（需 `hf auth login` + 访问批准）。
2. **ComfyUI INT8 路线（24G 卡的实用解）**：ComfyUI ≥0.30.0 原生 MiniMax H3 节点 + Comfy-Org INT8 权重（`minimax_h3_fl2va_pruned_int8_convrot.safetensors` 等）。跑在产品现有 ComfyUI(8188) 里，不需要网关；接进产品工作流 JSON 属于桌面端 M4 开发项。

## 网关协议映射（桌面端已实现、不可改的一侧）

- 出图：JSON 直通 `/v1/images/generations`；桌面端带参考图（data URI 数组）时自动转成 SGLang 的 `POST /v1/images/edits` multipart（`image` 字段重复多次保持顺序）。
- 出视频：桌面端 MiniMax v2 协议（`content[]` + `duration` + `resolution:768P` + `ratio`）→ 网关转 `/v1/videos`：`extra_params.task = fl2va/t2va`、`size` 按 ratio 取短边 768（9:16→768x1344）、`frames` 按 17k+5@24fps 网格（5s→124）。**同步后台执行**：create 立即返回 `task_id`，query 轮询，成片由网关托管在 `/files/<id>.mp4` 供桌面端下载。
- 配音：`/voice/clone` 注册（存参考音频，返回 voice_id）；`/v1/audio/speech` 按 voice 路由——已注册 → Base 上游（注入 `ref_audio`/`ref_text`/`task_type:"Base"`/`non_streaming_mode:true`），未注册 → CustomVoice 上游透传。响应统一包成 `{"audio":{"data":"<base64>"}}`（桌面端只认 JSON）。
- 配乐：`/music3/*` 原样透传到 SGLang-Omni（桌面端两种响应都认）。

## 出处（已核实）

- Qwen-Image 2.1 serving 与 4090 实测（18.7s/张、峰值 22.7GiB）：docs.sglang.io/cookbook/diffusion/Qwen-Image/Qwen-Image-2.1
- SGLang OpenAI API / images/edits multipart：docs.sglang.io/docs/sglang-diffusion/api/openai_api
- H3 官方自建指南（SGLang pinned、ComfyUI INT8 文件名、帧网格 17k+5）：platform.minimax.io/docs/guides/local-deploy-h3
- vLLM-Omni H3 recipe（/v1/videos、extra_params.task、内存要求）：github.com/vllm-project/vllm-omni → recipes/MiniMaxAI/MiniMax-H3.md
- vLLM-Omni Speech API（ref_audio=data URI、task_type、non_streaming_mode）：docs.vllm.ai/projects/vllm-omni/.../speech_api/ 与 recipes.vllm.ai/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice
- Music3 官方自建指南（sglang-omni==0.1.3、/v1/audio/speech、wav、stream=false）：platform.minimax.io/docs/guides/local-deploy-music-3

## 待核实（装机现场一次跑通后回填）

1. SGLang-Diffusion 的 pip 安装规格（官方主推源码/nightly 镜像；`SGLANG_SPEC` 环境变量可现场改）
2. vLLM-Omni `/v1/videos` 的图片输入字段名（网关现在把首帧 data URI 放 `image` 字段；若 400，按上游报错改 `gateway.py` 的 `h3_create`）
3. Qwen-Image-2.1 与 MiniMax-H3 的 ModelScope 镜像 id（Music3 已核实：`MiniMax/MiniMax-Music3`）
4. vllm-omni / sglang-omni 官方 docker 镜像的确切 tag（路径 B 用）
5. Music3 / H3 在目标卡上的实际峰值显存（决定 48G/80G 档能否共驻）

## 许可证标注（上线前必须做）

- UI 需醒目标注 **"MiniMax H3"** 与 **"MiniMax-Music3"**（两家社区许可要求）
- Qwen-Image 2.1 为**研究许可证**：商用需向 Qwen 申请；备选 **MiniMax-H3-Image**（MiniMax 自家开源生图模型，SGLang 同栈、可商用，接口同为 images generations/edits）——若选它，出图通道换模型路径即可，协议不变
- 详细条款见各 HF 仓库 LICENSE
