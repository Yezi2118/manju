# 场景图 E2E 冒烟

> 时间：2026-10-31 15:52 Asia/Shanghai  
> 对齐：定妆照 `/api/characters/sheets` → 场景图 `/api/scenes/sheets`

## 结果

- **状态**：已通（本机 API 冒烟）
- **通道**：settings.img_channel=remote（仙宫云 Comfy）
- **剧集**：旧花轿
- **落盘**：`refs/scene/`（与素材库 / 分镜卡 `ref_scene` 一致）
- **产物**：`E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧\旧花轿\refs\scene\沈府后巷小门.png`
- **耗时**：约 13.0s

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

{'note': 'apply from update_docs.py'}
