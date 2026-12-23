# 漫剧工作流 · 仙宫云部署说明

> 目标：把本地的「漫剧自动生成工作流」搬到仙宫云的 GPU 实例上跑，
> 用 GPU 替代本地 CPU（本地出图 7~23 分钟/镜，GPU 上通常 10~30 秒/镜）。

---

## 一、先决条件（这些必须你本人操作）

| 步骤 | 说明 |
|---|---|
| 1. 注册/登录 | 在 [xiangongyun.com](https://www.xiangongyun.com/) 注册并完成**实名认证** |
| 2. 选镜像 | 在「部署 GPU」页选一个 **ComfyUI 类镜像**（链接里的 `image=28c998d4-...` 就是你选的） |
| 3. 选 GPU | 页面右上选 GPU 型号（如 RTX 4090D 48G），确认价格 |
| 4. 点「部署」 | 创建实例，等待开机（通常 1~3 分钟） |
| 5. 进控制台 | 打开 JupyterLab / 终端 |

> ⚠️ 这几步涉及你的账号、实名和付费，**只能由你在浏览器里完成**。

---

## 二、部署（上传包 + 跑脚本）

### 2.1 上传部署包

在仙宫云实例的 **JupyterLab** 里：

1. 打开左侧文件树，进到 `/root`（或你的数据盘目录）
2. 把 `漫剧部署包-YYYYmmdd-HHMMSS.zip` **拖进去上传**

> 包只有 **0.31 MB**，秒传。
> 也可以先在实例里开终端，用 `rz`/`scp` 传，但拖拽最省事。

### 2.2 解压并执行

在 JupyterLab 里开一个 **Terminal**，执行：

```bash
cd /root
unzip -o 漫剧部署包-*.zip -d /root/_deploy_tmp
bash /root/_deploy_tmp/deploy.sh
```

脚本会自动完成：
1. 定位 ComfyUI 根目录（各家镜像路径不同，脚本会自己找）
2. **备份**将被覆盖的文件到 `ComfyUI/_deploy_backup_<时间戳>/`
3. 放置自研节点 + 工作流 + 桌面端
4. 检查/安装依赖
5. 校验 Python 语法与工作流 JSON
6. 打印启动命令

如果脚本找不到 ComfyUI 目录，手动指定：

```bash
COMFY_OVERRIDE=/你的/ComfyUI/path bash /root/_deploy_tmp/deploy.sh
```

---

## 三、启动

### 3.1 启动 ComfyUI

```bash
cd <ComfyUI 目录>
python main.py --listen 0.0.0.0 --port 8188
```

> `--listen 0.0.0.0` 是必须的，否则仙宫云的端口映射访问不到。

### 3.2 启动漫剧桌面端（推荐）

```bash
cd <ComfyUI 目录>/drama_desktop
python app.py --port 8760 --no-browser
```

然后在仙宫云的**「自定义服务 / 端口映射」**里，把 **8760** 映射出去，用浏览器打开。

桌面端提供：剧本输入、分镜工作台、单镜重生成、进度条、一键全流程。

---

## 四、首次配置（在桌面端界面里填）

| 项 | 值 |
|---|---|
| 输出根目录 | `<ComfyUI>/output/漫剧` |
| ComfyUI 地址 | `http://127.0.0.1:8188` |
| 工作流 | `<ComfyUI>/user/default/workflows/漫剧/漫剧工作流-00端到端.json` |
| 文本解析模型 | 填你的 LLM 接口（区一「剧本→分镜表」用） |
| 云端 API Key | 用云端出图/出视频厂商时填 |

---

## 五、模型（关键）

**镜像里通常已预装常用模型**。先检查：

```bash
ls <ComfyUI>/models/checkpoints/
ls <ComfyUI>/models/text_encoders/
ls <ComfyUI>/models/vae/
```

### 本项目需要的三个模型

| 文件 | 放哪 | 大小 | 用途 |
|---|---|---|---|
| `animagine-xl-3.1.safetensors` | `models/checkpoints/` | 6.5 GB | 出图（SDXL 动漫风格） |
| `ltxv-2b-0.9.8-distilled.safetensors` | `models/checkpoints/` | 5.9 GB | 生视频（**一体包，含 VAE**） |
| `t5xxl_fp8_e4m3fn.safetensors` | `models/text_encoders/` | 4.6 GB | LTX 的 T5 文本编码器 |

**缺的话在实例里直接下**（仙宫云访问 HF 通常比本机快）：

```bash
cd <ComfyUI>/models
# 出图模型
wget -c -O checkpoints/animagine-xl-3.1.safetensors \
  https://hf-mirror.com/cagliostrolab/animagine-xl-3.1/resolve/main/animagine-xl-3.1.safetensors
# LTX 生视频（一体包）
wget -c -O checkpoints/ltxv-2b-0.9.8-distilled.safetensors \
  https://hf-mirror.com/Lightricks/LTX-Video/resolve/main/ltxv-2b-0.9.8-distilled.safetensors
# T5 编码器（fp8，必须这个版本）
wget -c -O text_encoders/t5xxl_fp8_e4m3fn.safetensors \
  https://hf-mirror.com/comfyanonymous/flux_text_encoders/resolve/main/t5xxl_fp8_e4m3fn.safetensors
```

> ⚠️ **T5 必须用 fp8 版（4.6GB）**。fp16 版是 18.6GB，会爆显存/内存。
> 这是本地实测踩过的坑。

---

## 六、GPU 上能快多少

| 任务 | 本地（纯 CPU） | 预期（RTX 4090D） |
|---|---|---|
| SDXL 出图 768×1368 / 12 步 | 22.9 分钟 | **10~20 秒** |
| SDXL 出图 512×912 / 8 步 | 7.3 分钟 | **5~10 秒** |
| LTX 生视频 512×512 / 9 帧 / 12 步 | 7 分钟 | **15~40 秒** |

> GPU 上可以放心用**高分辨率 + 高步数**（SDXL 建议 1.0~2.0MP），
> 画质比本地 CPU 的降配版本好得多。

---

## 七、排错

| 现象 | 原因与处理 |
|---|---|
| 桌面端打开是空白 | 端口映射没配；或没加 `--listen 0.0.0.0` |
| 「分镜表读不到或为空」 | 先点「▶ 执行：剧本 → 分镜表」（区一） |
| 出图报 channel mismatch | 选错模型了。生图下拉已过滤掉视频模型，别手填 LTX |
| LTX 报 `post_quant_conv` | VAE 用错了。**用一体包自带的 VAE**，不要单独加载 `ltxv_vae` |
| 视频画面是噪声 | `strength` 填了 1.0。必须是 **0.5** |
| 节点加载失败 | 看 ComfyUI 启动日志的 `IMPORT FAILED`；多半是缺 pip 包 |
| 想回滚 | `cp -rf <ComfyUI>/_deploy_backup_<时间戳>/. <ComfyUI>/` |

---

## 八、包里有什么

```
custom_nodes/comfyui_drama_pipeline/   自研节点（剧本拆镜/取镜/配音/字幕/合成）
custom_nodes/comfyui_novel_writer/     小说转剧本辅助节点
user/default/workflows/漫剧/            4 个工作流 JSON（端到端 + 分段）
drama_desktop/                         桌面端（Python 标准库，无第三方依赖）
  ├── app.py        编排 + HTTP 服务
  ├── wfcore.py     工作流核心（角色/覆写/剪枝）
  ├── comfy.py      ComfyUI 客户端
  ├── storyboard.py 分镜表读写
  ├── consistency.py 角色一致性校验
  └── ui/           前端（index.html / app.js / style.css）
deploy.sh                              一键部署脚本
README-部署说明.md                      本文件
```

**包里刻意不含**：用户数据（`data/` 含 API Key）、历史备份、`__pycache__`、模型文件。
