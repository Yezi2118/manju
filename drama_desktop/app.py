# -*- coding: utf-8 -*-
"""漫剧桌面端 · 后端（app）

纯标准库 http.server。职责：
  1. 把「工作流 + /object_info」变成一组友好参数（剧名/题材/画风/模型…）
  2. 接收剧本（粘贴或上传），调用 ComfyUI 跑工作流
  3. 一键全流程 / 分步执行，实时进度，产物一键打开

启动：python app.py [--port 8760] [--no-browser] [--data-dir PATH]

多实例：默认读写 <app>/data（settings.json / app.log / browser-profile）。
传 --data-dir PATH 可把可写状态指到独立目录，避免测试实例踩日常配置。
"""

from __future__ import annotations

import argparse
import base64
import csv
import io
import ipaddress
import json
import mimetypes
import os
import datetime
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wfcore
import doubao  # DOUBAO_ARK_CHANNEL_V1
import kling  # KLING_OFFICIAL_CHANNEL_V1
import jimeng  # JIMENG_OFFICIAL_CHANNEL_V1
import liblib  # LIBLIB_OFFICIAL_CHANNEL_V1
import qwen_image  # QWEN_IMAGE_21_CHANNEL_V1
import minimax_h3  # MINIMAX_H3_CHANNEL_V1
import qwen_tts  # QWEN3_TTS_CHANNEL_V1
import minimax_music  # MINIMAX_MUSIC3_CHANNEL_V1
import stylepacks
import curated_loras
import storyboard
try:
    import prompts_loader
except Exception:
    prompts_loader = None  # type: ignore

import consistency
import benchmark_helpers
import charsheet
import scenesheet
import refbind
from wfcore import WorkflowError
import script_extract
from comfy import ComfyClient, ComfyError, JobRunner
import shutil

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA_DIR = os.path.join(APP_DIR, "data")
DATA_DIR = DEFAULT_DATA_DIR
UI_DIR = os.path.join(APP_DIR, "ui")
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")


def configure_data_dir(path=None):
    """把可写实例状态（settings / app.log / browser-profile）指到独立目录。

    - path 为空 / None：保持默认 `<app>/data`（日常单实例路径不变）
    - path 非空：绝对化后作为 DATA_DIR，并重建 SETTINGS_PATH
    必须在创建 App() / 写日志 / 开浏览器之前调用。
    """
    global DATA_DIR, SETTINGS_PATH
    if path:
        DATA_DIR = os.path.abspath(os.path.expanduser(str(path)))
    else:
        DATA_DIR = DEFAULT_DATA_DIR
    SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
    os.makedirs(DATA_DIR, exist_ok=True)
    return DATA_DIR


def sanitize(name, limit=60):
    """剧名 → 安全的目录名（与节点侧 nodes.sanitize 完全同规则）。

    ⚠️ 之前 app.py 直接调用 `sanitize(...)` 但从未定义/导入 ——
       走 remote 通道、且 root 里找不到 "/output/" 时才会命中那一行，
       于是抛 NameError（实测「定妆照生成失败：name 'sanitize' is not defined」）。
    """
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', "", name or "")
    return name.replace("..", "").strip().strip(".")[:limit]

PROJECT_ROOT = os.path.dirname(APP_DIR)          # E:\ComfyUI-aki\ComfyUI-aki-v3.2
DEFAULT_WORKFLOW = os.path.join(
    PROJECT_ROOT, "ComfyUI", "user", "default", "workflows", "漫剧",
    "漫剧工作流-00端到端.json")

# 产物根目录的默认值（与工作流里的「★ 输出根目录」保持一致）
DEFAULT_OUT_ROOT = os.path.join(PROJECT_ROOT, "ComfyUI", "output", "漫剧")

DEFAULT_SETTINGS = {
    # ⭐ 生视频模型三件套：必须在这里登记，否则 save_settings 的白名单会
    #    **静默丢弃**用户的选择（界面显示已选、刷新后又变回空）。
    #    留空 = 不覆盖工作流里的值，所以默认就是空串。
    "vid_unet": "",
    "vid_clip": "",
    "vid_vae": "",
    # ⭐ 本地静转动引擎：1=Wan2.2-5B / 2=LTX 草稿。默认跟工作流一致（1）。
    "vid_local_engine": 1,
    "comfy_url": "http://127.0.0.1:8188",
    # 本机 ComfyUI 地址（配音/字幕/合成等强制本机阶段用）。
    # ⚠️ 以前只读不注册 ⇒ save_settings 静默丢弃，用户根本存不进去，
    #    这条「切到云服务器后本机阶段仍走本机」的保护等于没有开关。
    "comfy_url_local": "",
    "workflow": DEFAULT_WORKFLOW,
    "llm_base_url": "https://api.deepseek.com/v1",
    "llm_model": "deepseek-flash",
    "llm_api_key": "",
    "llm_temperature": 1.0,
    # P1-5：Vision / 多模态一致性抽检（OpenAI 兼容 /chat/completions + image_url）
    # 留空时：若 llm_model 本身是多模态可复用 llm_*；否则抽检接口优雅降级。
    "vision_base_url": "",
    "vision_model": "",
    "vision_api_key": "",
    "storyboard_mode": "Next Scene 链式分镜",
    "mock": False,
    "drama_name": "我的漫剧",
    "genre": "",
    # ↑ 留空 = 按剧本自动判断（_infer_genre_from_script）。
    #   以前默认「都市逆袭」：用户不选就静默按都市剧拆镜/定妆，
    #   古装剧本的造型会被带歪，且界面上完全看不出来。手选永远优先。
    "platform": "红果短剧",
    "shots": 24,
    "characters": "",
    "scenes": "",
    # 导入后确认摘要（小云雀风格；可编辑纯文本）
    "script_summary": "",
    # ⭐ 自定义题材 —— 「题材」下拉里手打的值落到这里。
    # ⚠️ 必须在 DEFAULT_SETTINGS 里：save_settings() 只放行这里的 key，
    #    漏掉就会被**静默丢弃**（实测：界面显示「赛博修仙」、磁盘里没有，
    #    跑区一时后端 resolve_genre 拿不到 ⇒ 退回默认「都市逆袭」）。
    #    这是 script 那个 bug 的同类，别再犯。
    "custom_genre": "",
    "style_preset": "国漫厚涂",
    "style_pack": "日系赛璐璐",
    "person_action_gate": "on",  # on=区二/出图恒检；auto=仅有参考/CN；off=关
    "i2v_engine": "wan22_5b",
    "ref_mode": "ipadapter",
    "style": "",
    "root": DEFAULT_OUT_ROOT,
    "image_local": False,      # False = 云端 API 出图；True = 本地 Checkpoint
    # ⭐ 出图通道（四选一，界面用单选呈现）：
    #      "cloud"   —— ComfyUI 云端厂商（Gemini/Krea/...，扣 Comfy 额度）
    #      "local"   —— 本地 Checkpoint（不花钱，但 CPU 上很慢）
    #      "direct"  —— 直连自己的 OpenAI 兼容中转（不扣 Comfy 额度）
    #      "remote"  —— 云服务器 ComfyUI（自己租的 GPU，不扣 Comfy 额度；
    #                   与 local 同一套 checkpoint 链路，只是 comfy_url 指向远端）
    #    保留为**显式字段**而不是从 image_local/img_direct_off 推导：
    #    两个布尔开关有 4 种组合，其中 1 种无意义，用户根本猜不出当前走哪条。
    #    ⚠️ 它只是「用户意图」；真正的通道仍由 img_channel() 结合配置可用性
    #       裁决（中转没填齐就不能选 direct），避免界面选了却跑不通。
    "img_channel": "cloud",
    "video_local": True,       # True  = 本地 LTX 静转动；False = 云端 Kling
    "img_model": "",
    "img_resolution": "2K",
    "img_thinking": "MINIMAL",
    "img_aspect": "",
    # 直连显式像素（如 1024x1536）；非空时覆盖 img_aspect 映射
    "img_direct_size": "",
    # GPT Image 官方参数（模型名为 gpt-image-* 时写入请求体）
    "img_api_quality": "high",       # low / medium / high / auto
    "img_api_background": "opaque",  # opaque / transparent / auto
    "img_api_output_format": "png",  # png / webp / jpeg
    "ckpt": "",
    # ⭐ 本地出图的两个提速杠杆（实测说明见 wfcore.ROLE_SPECS）。
    #    ⚠️⚠️ 默认 1.0 而不是 2.0/0.5：
    #      · 0.5（SD1.5 时代的经验值）在 SDXL 上会让**构图直接崩**
    #        —— 实测出成「门框 + 发光柱子」，和提示词毫无关系；
    #      · 2.0 画质最好但本机 CPU 采样约 3.6 小时/镜，不现实；
    #      · 1.0 = SDXL 原生 1024² 附近，画质与速度的平衡点。
    #    运行时还有 _sdxl_mp_floor 守卫兜底（用户手填 0.5 也会被抬回来）。
    "img_megapixels": 2.0,  # 2026-11-06：remote/GPU 默认 2.0≈1088x1928；本机 CPU 可在设置里降到 1.0
    "img_steps": 28,
    # ── Phase-1 一致性参数（Liblib 对齐；2026-11-03）────────────────
    # seed=-1 表示随机；一致性跨镜请用固定整数（如 20261103）。
    "img_seed": 20261103,
    "vid_seed": 20261103,
    "img_cfg": 5.0,
    "img_sampler": "dpmpp_2m",
    "negative_prompt": "",
    "i2i_denoise": 0.75,
    # 分镜默认生成方式（文生图/图生图/…）；「应用到全部镜」用
    "default_gen_mode": "t2i",
    # 与面板「默认方式」同义别名（防止旧脚本/文档用 shot_default_gen_mode）
    "shot_default_gen_mode": "t2i",
    # 分镜全局默认运镜 / 时长（秒）；「应用到全部镜」写 CSV+meta
    "default_camera": "推近",
    "default_seconds": 4,
    # 一致性锚点：拼进每镜正向提示词末尾（与 nodes.py DramaScriptToStoryboard 同名）
    "consistency_anchor": "保持人物主体一致性",
    "style_lora": "",
    "style_lora_strength": 0.7,
    "style_loras": [],
    "ipa_weight_char": 0.85,
    "ipa_weight_scene": 0.55,
    "randn_source": 0,  # 0=CPU（Liblib randnSource）；本地 Comfy 可忽略
    # ── Phase-2 ControlNet + 视频运动（Liblib §3.2；2026-11-03）──────
    "cn_enabled": False,
    "cn_type": "depth",          # canny|softedge|depth|openpose
    "cn_weight": 0.65,           # 按 type 教学默认；UI 可改
    "cn_end": 0.6,               # endingControlStep
    "cn_start": 0.0,
    "vid_fps": 24,
    "vid_num_frames": 0,         # 0=从 duration×fps 推导
    "motion_strength": 0.5,      # 映射孤儿 i2v cfg / 尽力传
    "camera_fixed": False,
    "vid_model": "",
    "vid_mode": "pro",
    "vid_duration": "5",
    "size": "竖屏 1080x1920",
    "voice_backend": "自动",
    "voice": "",
    "reuse_csv": True,         # 全流程时若已有分镜表.csv 就跳过区一

    # ⭐ 剧本原文 —— 区一的输入。
    #    ⚠️⚠️ 这个 key **必须**留在 DEFAULT_SETTINGS 里：save_settings() 与
    #    _handle_run() 都只放行 DEFAULT_SETTINGS 里的 key，漏掉就会被**静默丢弃**
    #    （实测踩到：用户上传剧本 → 字数显示正常 → 但一刷新/重启就变 0 字，
    #     「剧本 → 分镜表」点下去拿不到剧本 ⇒ 表现为「上传剧本无法生成分镜」）。
    #    它不是「工作流控件」，所以 params_to_values 里的 mp 映射把它发给
    #    DramaScriptToStoryboard 的 script 输入。
    "script": "",

    # ── ⭐ 云端 API 接口（生图 / 生视频 / 配音共用）──────────────────
    # ComfyUI 的 partner/* 节点（出图 6 家 + 图像编辑 3 家 + 生视频 5 家）
    # 把鉴权做成了 **Hidden 输入**，值从提交请求的 extra_data 读：
    #     extra_data["api_key_comfy_org"]    → X-API-KEY
    #     extra_data["auth_token_comfy_org"] → Authorization: Bearer
    # （实证：ComfyUI/execution.py:202-205）
    # 所以这里填一次，所有云端节点自动用上 —— 不用改工作流、不用逐节点填。
    "api_key": "",             # X-API-KEY 形式（多数厂商）
    "api_token": "",           # Bearer 形式（Comfy 账号 token）
    # 配音云端接口（预留）。留空则完全走 edge-tts / 系统 SAPI，行为不变。
    "tts_api_base": "",        # OpenAI 兼容端点，如 https://api.openai.com/v1
    "tts_api_key": "",
    "tts_model": "tts-1",
    "tts_voice": "alloy",

    # ── ⭐ OpenAI 兼容生图 / 生视频接口（预留，含第三方中转）──────────
    # 与上面「ComfyUI partner 节点」是**两条独立的路**：
    #   · api_key / api_token → 交给 ComfyUI 的 partner/* 节点（走 Comfy 官方通道）
    #   · 下面这几项          → 给「直连 OpenAI 兼容端点」预留（可填任何中转站）
    # 留空时行为完全不变：不会多发一个请求、不会改变任何已有路径。
    # ⚠️ base_url 支持两种写法，后端会归一：
    #      https://api.openai.com/v1        （标准，自动拼 /images/generations）
    #      https://api.openai.com            （缺 /v1，后端补上）
    #    第三方中转常要求自定义前缀，所以**不要**写死 /v1，原样透传。
    "img_api_base": "",        # OpenAI 兼容端点（生图），如 https://api.openai.com/v1
    "img_api_key": "",
    "img_api_model": "",       # 如 gpt-image-1 / dall-e-3 / 中转站自定义模型名
    # ⭐ 关掉直连：即使填齐了 img_api_*，也改用 ComfyUI 云端出图。
    #    给「中转站临时挂了、想先跑通」的场景一个明确出口 ——
    #    否则用户只能把配置删掉才能回到原链路，很容易忘。
    "img_direct_off": False,
    # ⭐ 中转失败时自动改用**本地**出图兜底。
    #    为什么只允许回落本地、不允许回落云端：本地只烧 CPU 不花钱，
    #    云端会真扣 Comfy 额度 —— 未经同意的扣费在这个项目里已经出过事故。
    #    默认关：出图方式被悄悄换掉会让人困惑，必须用户显式同意。
    "img_fallback_local": False,
    # ⚠️ 生视频直连（P1-6）：填齐 vid_api_* 且打开 vid_direct_enable 后，
    #    stage=vid_direct 才会走 OpenAI 兼容 HTTP（不经 Comfy partner）。
    #    默认关：避免「填了配置就被当成已启用」。厂商异步/轮询差异见报告。
    "vid_api_base": "",        # OpenAI 兼容端点（生视频）
    "vid_api_key": "",
    "vid_api_model": "",       # 如 sora-2 / 中转站自定义模型名
    "vid_direct_enable": False,  # 显式开关；True 且配置齐才 vid_direct=True
    # ⭐⭐ 仙宫云（GPU 算力租赁）控制台。
    #    用户填自己的「访问令牌」，工作流里就能直接看到实例列表、
    #    开机 / 关机 / 释放 GPU / 销毁，不用再开浏览器登录后台。
    #    ⚠️ 只存令牌，不存账号密码 —— 令牌可在仙宫云后台随时吊销，
    #       而账号密码泄露的后果要严重得多。
    "xgc_token": "",
    "xgc_base": "https://api.xiangongyun.com",
    # 上次选中的实例，重开页面时直接定位过去
    "xgc_instance_id": "",
    # -- Doubao / Volcengine ARK (DOUBAO_ARK_CHANNEL_V1) --
    "doubao_api_key": "",
    "doubao_base_url": "https://ark.cn-beijing.volces.com/api/v3",
    # ⚠️ 接入点 ID（ep-…）是**每个账号各自创建的**，绝不能写死成默认值：
    #    换台电脑就必然 404 / InvalidEndpoint.ClosedEndpoint，而且报错指不到
    #    「你该填自己的接入点」。留空 + 明确报错，比错的默认值好。
    "doubao_llm_model": "",
    "doubao_img_model": "",
    "doubao_vid_model": "",
    "doubao_dry_run": False,
    "llm_provider": "",
    # 文本分析通道（按需选择，不写死）：direct=OpenAI兼容中转 / doubao / deepseek / mock
    "txt_channel": "direct",
    "video_channel": "",
    # -- 可灵官方 Open Platform（KLING_OFFICIAL_CHANNEL_V1）--
    "kling_access_key": "",
    "kling_secret_key": "",
    "kling_api_key": "",  # 可选：直接 Bearer API Key
    "kling_base_url": "https://api.klingai.com",
    "kling_model": "kling-v1-6",
    "kling_mode": "std",  # std|pro
    "kling_duration": "5",  # 5|10
    "kling_dry_run": False,
    # -- 即梦官方 火山视觉（JIMENG_OFFICIAL_CHANNEL_V1）--
    "jimeng_access_key": "",
    "jimeng_secret_key": "",
    "jimeng_base_url": "https://visual.volcengineapi.com",
    "jimeng_region": "cn-north-1",
    "jimeng_service": "cv",
    "jimeng_img_req_key": "jimeng_t2i_v40",
    "jimeng_vid_req_key": "jimeng_ti2v_v30_pro",
    "jimeng_vid_frames": 121,
    "jimeng_vid_aspect_ratio": "16:9",
    "jimeng_dry_run": False,
    # -- LiblibAI 官方 OpenAPI（LIBLIB_OFFICIAL_CHANNEL_V1）--
    "liblib_access_key": "",
    "liblib_secret_key": "",
    "liblib_base_url": "https://openapi.liblibai.cloud",
    "liblib_template_uuid": "6f7c4652458d4802969f8d089cf5b91f",
    "liblib_dry_run": False,
    # -- Qwen-Image 2.1（QWEN_IMAGE_21_CHANNEL_V1，可选通道，不改默认 img_channel）--
    "qwen_img_api_key": "",
    "qwen_img_base_url": "https://dashscope.aliyuncs.com",
    "qwen_img_model": "qwen-image-2.1-turbo",
    "qwen_img_protocol": "dashscope",
    "qwen_img_local_endpoint": "",
    "qwen_img_prompt_extend": False,
    "qwen_img_dry_run": False,
    # -- MiniMax H3 视频（MINIMAX_H3_CHANNEL_V1，可选通道，不改默认 video_channel）--
    "minimax_api_key": "",
    "minimax_base_url": "https://api.minimax.cn",
    "minimax_h3_model": "MiniMax-H3",
    "minimax_h3_local_endpoint": "",
    "minimax_h3_resolution": "768P",
    "minimax_h3_dry_run": False,
    # -- Qwen3-TTS 音色克隆（QWEN3_TTS_CHANNEL_V1）--
    "tts_channel": "default",
    "qwen_tts_api_key": "",
    "qwen_tts_base_url": "https://dashscope.aliyuncs.com",
    "qwen_tts_model": "qwen3-tts-flash",
    "qwen_tts_vc_model": "qwen3-tts-vc-2026-01-22",
    "qwen_tts_voice": "Cherry",
    "qwen_tts_language": "Chinese",
    "qwen_tts_local_endpoint": "",
    "qwen_tts_local_model_dir": "",
    "qwen_tts_dry_run": False,
    # -- MiniMax Music3 背景音乐（MINIMAX_MUSIC3_CHANNEL_V1）--
    "music_channel": "",
    "minimax_music_api_key": "",
    "minimax_music_base_url": "https://api.minimax.io",
    "minimax_music_local_endpoint": "",
    "minimax_music_model": "music-3.0",
    "minimax_music_prefer": "local",
    "minimax_music_dry_run": False,
}

# ══════════════════════════════════════════════════════════════════════
# 执行阶段定义
#   targets 用「节点标题片段」定位（生成器写死的标题，比节点 id 稳）
#   loop=True 表示「一次一镜」，桌面端会按镜头数循环、每次改 index
# ══════════════════════════════════════════════════════════════════════
STAGES = [
    dict(key="zone0", name="区零 · 角色资产提示词",
         desc="定妆照 / 多视图 / 运镜提示词（纯文本，秒出）",
         producer_types=["DramaCharacterSheet", "DramaMultiView",
                         "DramaCameraSelect", "DramaCameraLoRA"],
         targets=["定妆照", "多视图", "运镜"], loop=False),
    dict(key="zone1", name="区一 · 剧本 → 分镜表",
         desc="调用文本模型把剧本拆成分镜表 CSV",
         producer_types=["DramaScriptToStoryboard"],
         targets=["分镜表预览"], loop=False),
    dict(key="zone2", name="区二 · 逐镜出图",
         desc="按分镜表逐镜生成画面（一次一镜，自动循环）",
         producer_types=["DramaStoryboardLoad", "SaveImage"],
         targets=["存图", "出图落盘"], loop=True),
    dict(key="i2v", name="静转动 · 出视频片段",
         desc="图→视频：video_local 时 Wan/LTX；否则经图生视频引擎（Kling/Seedance i2v）→静转动落盘",
         producer_types=["VHS_VideoCombine"],
         # ⚠️ 只写「静转动落盘」。原来还写了「视频落盘」，而它是
         #    「参考生视频落盘」的子串 ⇒ 两个落盘节点都被选中，
         #    静转动和参考生视频**两条链同时跑、同时计费**（实测多算一份钱）。
         #    「参考生视频」是另一条独立用法，不该混进静转动。
         # P1-6：扩展 i2v Switch 已接到本落盘；仍勿把「参考生视频落盘」写进 targets。
         targets=["静转动落盘"], loop=True),
    dict(key="t2v", name="文生视频 · 纯引擎落盘",
         desc="Flux3/Seedance/Grok → 文生视频落盘 clips/（需厂商额度；无额度会诚实失败）",
         producer_types=["VHS_VideoCombine"],
         # 标题必须用「文生视频落盘」全称：不可写「视频落盘」（会误中参考生视频落盘）
         targets=["文生视频落盘"], loop=True),
    dict(key="r2v", name="参考生视频 · 参考视频驱动",
         desc="Kling Omni / Seedance2 → 参考生视频落盘 refvid/（需每镜参考视频；需厂商额度）",
         producer_types=["VHS_VideoCombine"],
         # 标题必须用全称，避免与「静转动落盘」互相子串命中
         targets=["参考生视频落盘"], loop=True),
    dict(key="vid_direct", name="生视频直连 · OpenAI 兼容",
         desc="绕过 Comfy，直连 vid_api_* 中转（需显式开启 vid_direct_enable；异步厂商可能失败并说清原因）",
         producer_types=[],
         targets=[], loop=True),
    dict(key="voice", name="整集配音",
         desc="按分镜表台词批量合成语音",
         producer_types=["DramaVoiceAll"],
         targets=["配音状态"], loop=False),
    dict(key="srt", name="生成字幕",
         desc="按语音时长生成 字幕.srt",
         producer_types=["DramaBuildSRT"],
         targets=["字幕状态"], loop=False),
    dict(key="compose", name="合成成片",
         desc="画面 + 配音 + 字幕 → 成片.mp4",
         producer_types=["DramaComposeEpisode"],
         targets=["成片结果"], loop=False),
]


def resolve_stage_targets(stage, doc):
    """把阶段的「输出节点」解析成节点 id 列表（字符串）。

    优先按 **节点类型 + 连线拓扑** 定位，标题片段只作兜底。
    理由（实测教训）：生成工作流的另一个 agent 会给所有标题加 `STEPx-y` 前缀，
    并重命名语义部分（`定妆照 · 六段式文本` → `辅助A · 定妆照结果`、
    `★ 存图` → `STEP4-13 ★ 出图落盘 shots/`）。按标题定位会让 7 个阶段里
    的 4 个直接失联；而节点类型是稳定的，显示节点再沿连线一跳就能收到。
    """
    ids = []
    for t in stage.get("producer_types") or ():
        for n in doc.nodes:
            if n.get("type") == t and n.get("id") is not None:
                ids.append(n["id"])
    # ⭐ 同一类型有**多个功能不同的落盘节点**时，必须按标题再筛一道。
    #    实测事故：i2v 的 producer_types 是 VHS_VideoCombine，而工作流里有两个
    #    VHS —— 「静转动落盘(clips/)」与「参考生视频落盘(refvid/)」。
    #    两个都算进来 ⇒ 两条链一起跑、**同时计费**，用户白花一份钱。
    #    所以：给了 targets 且能匹配到，就只保留标题匹配的那些；
    #    一个都匹配不上时保持原样（宁可多跑，也不要漏掉整个阶段）。
    if ids and (stage.get("targets") or ()):
        picked = []
        for i in ids:
            node = doc.by_id.get(i) or {}
            title = str(node.get("title") or "")
            for frag in stage["targets"]:
                alts = frag if isinstance(frag, (list, tuple)) else [frag]
                if any(str(a) in title for a in alts):
                    picked.append(i)
                    break
        if picked:
            ids = picked
    if ids:
        # 补上「被本阶段生产者喂的」DramaShowText —— 用户要看的就是这个结果面板
        wanted = set(ids)
        for L in doc.links_by_id.values():
            if len(L) < 4:
                continue
            if L[1] in wanted and (doc.by_id.get(L[3]) or {}).get("type") == "DramaShowText":
                ids.append(L[3])
        return [str(i) for i in dict.fromkeys(ids)]

    # 兜底：老路子，按标题片段
    for frag in (stage.get("targets") or []):
        alts = frag if isinstance(frag, (list, tuple)) else [frag]
        try:
            n = doc.find(title_any=alts)
        except WorkflowError:
            continue
        if n and n.get("id") is not None:
            ids.append(n["id"])
    return [str(i) for i in dict.fromkeys(ids)]

STAGE_BY_KEY = {s["key"]: s for s in STAGES}
FULL_ORDER = ["zone0", "zone1", "zone2", "i2v", "voice", "srt", "compose"]

# ⭐ remote 通道只服务「出图类」阶段；配音/字幕/合成（以及区零/区一）
#    必须强制本机 root + 本机 Comfy。否则 params["root"] 被换成远端路径、
#    任务提交到云服务器：日志显示 done，但回传只拉图/视频 —— 本机无 wav/srt/mp4
#    （假成功）。见 _run_stage 里 use_remote 分支。
REMOTE_ELIGIBLE_STAGES = frozenset({"zone2", "i2v", "t2v", "r2v"})


def normalize_remote_comfy_url(url):
    """仙宫云 web_url 常给 host-80.container…；产品主路径优先 host-8188。

    本机环回地址原样返回。只做字符串归一，不探活、不开机。
    """
    u = str(url or "").strip().rstrip("/")
    if not u:
        return u
    low = u.lower()
    if "127.0.0.1" in low or "localhost" in low:
        return u
    # …-80.container.x-gpu.com → …-8188.container.x-gpu.com
    u2 = re.sub(r"(https?://[^\s/]+)-80(\.(?:container\.)?[^\s/]+)",
                r"\1-8188\2", u, flags=re.I)
    return u2



class StageStopped(Exception):
    """用户主动停止 —— 和「出错」区分开，界面上不该报红。"""


# ══════════════════════════════════════════════════════════════════════
# 小工具
# ══════════════════════════════════════════════════════════════════════

def decode_text(b: bytes):
    """中文小说常见编码兜底：utf-8 → utf-8-sig → gb18030 → latin-1。"""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "big5"):
        try:
            return b.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return b.decode("utf-8", "replace")


def prune_to_ancestors(prompt, targets):
    """只保留 targets 及其全部上游节点（ComfyUI 会自己判缓存）。"""
    keep = set()
    stack = [t for t in targets if t in prompt]
    while stack:
        nid = stack.pop()
        if nid in keep:
            continue
        keep.add(nid)
        for v in (prompt[nid].get("inputs") or {}).values():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) \
                    and v[0] in prompt:
                stack.append(v[0])
    return {k: v for k, v in prompt.items() if k in keep}


def count_csv_rows(path):
    """数分镜表的数据行（跳过表头）。文件不存在返回 None。"""
    if not path or not os.path.isfile(path):
        return None
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                rows = [r for r in csv.reader(f) if any((c or "").strip() for c in r)]
            return max(0, len(rows) - 1)
        except (UnicodeDecodeError, LookupError):
            continue
        except OSError:
            return None
    return None


def open_in_os(path):
    """用系统默认程序打开文件/文件夹。"""
    if not path or not os.path.exists(path):
        raise WorkflowError("路径不存在：%s" % path)
    if sys.platform.startswith("win"):
        os.startfile(path)                                  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def pick_directory(initial=""):
    """弹出系统文件夹选择框（本机桌面端）。取消返回空串。

    用 tkinter 即可，不引入额外依赖。HTTP 工作线程里调一次会短暂卡住该请求，
    这正是「等用户点完」的语义。无显示环境时返回错误说明。
    """
    init = str(initial or "").strip()
    if init and not os.path.isdir(init):
        # 尽量落到已有父目录，避免对话框开在无效路径
        parent = os.path.dirname(init.replace("/", os.sep))
        init = parent if parent and os.path.isdir(parent) else ""
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception as e:
        raise WorkflowError("本机无法打开文件夹对话框（tkinter 不可用）：%s" % e)
    root = None
    try:
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        kwargs = {"title": "选择输出根目录", "mustexist": True}
        if init:
            kwargs["initialdir"] = init
        chosen = filedialog.askdirectory(**kwargs) or ""
        return str(chosen).replace("\\", "/")
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


# ── 画风预设：直接从节点包 nodes.py 取，避免两处维护 ──────────────────
_STYLE_MAP_CACHE = None
_NODES_PY = os.path.join(PROJECT_ROOT, "ComfyUI", "custom_nodes",
                         "comfyui_drama_pipeline", "nodes.py")


def style_presets():
    """{预设名: 画风串}。读 nodes.py 的 STYLE_PRESETS（单一事实来源）。"""
    global _STYLE_MAP_CACHE
    if _STYLE_MAP_CACHE is not None:
        return _STYLE_MAP_CACHE
    out = {}
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("_drama_nodes_ro", _NODES_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out = dict(getattr(mod, "STYLE_PRESETS", {}) or {})
    except Exception:
        out = {}
    _STYLE_MAP_CACHE = out
    return out


# 运镜 / 台词节奏常量：同样从 nodes.py 读（单一事实来源，前端不硬编码）
_CAM_CACHE = None


def camera_vocab():
    """分镜表「运镜」列的合法取值（读 nodes.py 的 CAMERA_VOCAB）。"""
    global _CAM_CACHE
    if _CAM_CACHE is None:
        _CAM_CACHE = _read_nodes_const("CAMERA_VOCAB",
                                       ["推近", "拉远", "固定", "横移",
                                        "镜头推进", "镜头拉远", "镜头左右移动", "镜头上摇",
                                        "手持镜头", "跟随镜头", "环绕运镜"])
    return _CAM_CACHE


def pace_cps():
    """配音语速（字/秒）—— 用来给界面估算「一集多少秒」。"""
    global _CPS_CACHE
    if _CPS_CACHE is None:
        v = _read_nodes_const("DEFAULT_CPS", 4.5)
        try:
            v = float(v)
        except (TypeError, ValueError):
            v = 4.5
        _CPS_CACHE = v
    return _CPS_CACHE


def _input_choices(cls_name, field):
    """从 nodes.py 的节点类定义里取某个**枚举**输入的可选值。

    ⭐ 为什么需要：`platform` / `storyboard_mode` / `backend` 这些下拉
       是**内联**在 `INPUT_TYPES()` 里的列表字面量，没有模块级常量可读。
       ComfyUI 不在线时（云服务器 502 / 本机没启动）就取不到，
       下拉会变成空数组 —— 用户看着像「点不动」。
       这里直接 exec nodes.py 再调类的 `INPUT_TYPES()`，绕开 ComfyUI。
    失败返回 []（宁可空，也不要抛异常把 bootstrap 拖挂）。
    """
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("_drama_nodes_ro", _NODES_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls = getattr(mod, cls_name, None)
        if cls is None:
            return []
        spec_in = (cls.INPUT_TYPES() or {})
        for sec in ("required", "optional"):
            v = (spec_in.get(sec) or {}).get(field)
            if isinstance(v, (list, tuple)) and v:
                head = v[0]
                if isinstance(head, (list, tuple)):
                    return [str(x) for x in head]
        return []
    except Exception:
        return []


def _read_nodes_const(name, default):
    """从 nodes.py 只读地取一个模块级常量；失败返回 default。"""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("_drama_nodes_ro", _NODES_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        v = getattr(mod, name, None)
        return list(v) if isinstance(v, (list, tuple)) else (v if v is not None else default)
    except Exception:
        return default


_CPS_CACHE = None


# ══════════════════════════════════════════════════════════════════════
# 应用状态
# ══════════════════════════════════════════════════════════════════════

class App(object):
    def __init__(self):
        self.lock = threading.RLock()
        self.settings = self._load_settings()
        self._oi = None
        self._oi_at = 0.0
        # ⭐ 缓存绑定的地址 —— 切换 comfy_url 时必须让缓存失效，
        #    否则会把「另一台机器」的模型列表显示出来（实测踩过）。
        self._oi_url = ""
        # object_info_fast 的短 TTL 缓存（见该方法注释；只缓存成功结果）
        self._oi_fast = None
        self._oi_fast_at = 0.0
        # ⭐ 同 _oi_url：短缓存也必须绑定地址，否则切机后 10 秒内仍返回旧机器的数据。
        self._oi_fast_url = ""
        self._wf = None
        self._wf_mtime = 0.0
        self._wf_path = None
        self.job = None
        # ⭐ 任务互斥的**唯一权威标志**。`self.job` 只在「真正提交 Comfy 任务」
        #    的那几秒存在，分步/全流程走的是 `_drive` 线程 + `job_plan`，
        #    期间 `self.job` 恒为 None —— 只靠 job 判 busy 会让第二个
        #    /api/run 在整条流程运行期间都放行（两个线程同时消费同一份
        #    plan，双重计费 + 文件互相覆盖）。`_active` 由 start_plan 置位、
        #    由 `_drive` 的 finally 清除，_handle_stop 不动它。
        self._active = False
        self.job_queue = []          # [(stage_key, shot_index or None)]
        self.job_plan = []
        self.job_plan_total = 0
        # ⭐ 「镜头 k/n」的读数源：plan 里会循环的步骤数（区二 / 静转动各算一步）
        self.job_shots_total = 0
        self.job_mode = None
        self.job_params = {}
        self.job_errors = []
        # P1-2：逐步结果 + 最近一次失败步骤（供一键只重试失败镜）
        self.job_step_results = []
        self.last_failed_steps = []  # [{stage, shot, error, title}, ...]
        self.last_vision_failed_shots = []  # P1-5 Vision failed shot indices
        self.last_vision_report = {}
        self.pipeline_state = "idle"
        self.pipeline_log = []
        # 旁路任务登记（定妆照/场景图等同步接口，不走 pipeline 线程）——
        # 供「正在运行的任务」可视化：顶栏 pill / 进度抽屉 / /api/job.snapshot
        self.side_tasks = []

    # -- 设置 ----------------------------------------------------------
    def _load_settings(self):
        s = dict(DEFAULT_SETTINGS)
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                s.update(json.load(f) or {})
        except (OSError, ValueError):
            pass
        if not s.get("style"):
            s["style"] = ""
        # 空 root 视为未配置：回落到默认产物根，避免界面空白、剧集目录算错盘符。
        if not str(s.get("root") or "").strip():
            s["root"] = DEFAULT_OUT_ROOT
        # 剧集 CSV 自愈：root 指到空目录/错盘时，若默认产物根下确有该剧分镜表，纠回默认根并落盘提示。
        try:
            _name = str(s.get("drama_name") or "我的漫剧").strip() or "我的漫剧"
            _root = str(s.get("root") or DEFAULT_OUT_ROOT).replace("\\", "/").rstrip("/")
            _csv_now = "%s/%s/分镜表.csv" % (_root, _name)
            _csv_def = "%s/%s/分镜表.csv" % (
                str(DEFAULT_OUT_ROOT).replace("\\", "/").rstrip("/"), _name)
            if (not os.path.isfile(_csv_now)) and os.path.isfile(_csv_def):
                s["root"] = DEFAULT_OUT_ROOT
                try:
                    print("[episode_root_heal] root -> DEFAULT_OUT_ROOT; missing", _csv_now)
                except Exception:
                    pass
                try:
                    os.makedirs(DATA_DIR, exist_ok=True)
                    tmp = SETTINGS_PATH + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump(s, f, ensure_ascii=False, indent=2)
                    os.replace(tmp, SETTINGS_PATH)
                except Exception:
                    pass
        except Exception:
            pass
        # 通道卫生：启动时若官方通道缺 Key，回落并落盘，避免 UI 卡在 kling/jimeng/liblib
        try:
            _before = (str(s.get("img_channel") or ""), str(s.get("video_channel") or ""))
            _hygiene = sanitize_official_channels(s)
            _after = (str(s.get("img_channel") or ""), str(s.get("video_channel") or ""))
            if _hygiene and _before != _after:
                os.makedirs(DATA_DIR, exist_ok=True)
                tmp = SETTINGS_PATH + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(s, f, ensure_ascii=False, indent=2)
                os.replace(tmp, SETTINGS_PATH)
                for _w in _hygiene:
                    try:
                        print("[channel_hygiene]", _w)
                    except Exception:
                        pass
        except Exception:
            pass
        # DeepSeek 模型名 / remote 下云端 API 模型名自愈
        try:
            _mw = sanitize_llm_model(s) + sanitize_img_model_fields(s)
            if _mw:
                os.makedirs(DATA_DIR, exist_ok=True)
                tmp = SETTINGS_PATH + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(s, f, ensure_ascii=False, indent=2)
                os.replace(tmp, SETTINGS_PATH)
                for _w in _mw:
                    try:
                        print("[settings_sanitize]", _w)
                    except Exception:
                        pass
        except Exception:
            pass
        return s

    def save_settings(self, patch):
        with self.lock:
            for k, v in (patch or {}).items():
                # ⭐ 引擎厂商的键（img_vendor / t2v_v3_model …）**不在**
                #    DEFAULT_SETTINGS 里（它们是按工作流接线动态生成的），
                #    所以必须单独放行 —— 否则用户选了厂商、调了参数，
                #    刷新页面就全丢了（界面注释承诺「切回去还在」）。
                if (k in DEFAULT_SETTINGS or k in ("llm_base_url",)
                        or self._is_engine_key(k)):
                    self.settings[k] = v
            # ⭐ 出图通道落盘时必须**同步两个旧布尔开关**，否则配置自相矛盾：
            #    实测 `img_channel='cloud'` 但 `image_local` 还是 True ——
            #    界面显示云端、执行却按本地走（两个字段各说各话）。
            #    ⚠️ 放在合并**之后**统一裁决：请求里同时带 img_channel 与
            #       image_local 时，以显式的 img_channel 为准。
            _c = str((patch or {}).get("img_channel") or "").strip().lower()
            if _c in IMG_CHANNELS:
                # ⭐ remote（云服务器 ComfyUI）和 local 一样走 checkpoint 链路，
                #    所以 image_local 必须一起为 True；否则切到 remote 后
                #    工作流会走云端 Partner 分支（扣 Comfy 额度 + 读不到你的模型）。
                self.settings["image_local"] = (_c in ("local", "remote"))
                self.settings["img_direct_off"] = (_c != "direct")
                # ⭐⭐ 静转动同理：remote 下必须走 LTX 链路（video_local=True）。
                #    节点 18 的 False 分支是**云端 Kling，会真扣 Comfy 额度**。
                #    用户切到云服务器后，静转动却去跑付费 Kling ——
                #    这和「选了云服务器实际跑本机」是同一类割裂，方向相反。
                #    ⚠️ 只在**切到 remote 时**打开；切走不自动关，
                #       不替用户做减法（他可能本来就想用 Kling）。
                if _c == "remote":
                    self.settings["video_local"] = True
            _vc = str((patch or {}).get("video_channel") or "").strip().lower()
            if _vc in VIDEO_CHANNELS:
                self.settings["video_channel"] = _vc
                if _vc in ("local", "remote"):
                    self.settings["video_local"] = True
                elif _vc in ("cloud", "kling", "jimeng", "doubao", "vid_direct"):
                    self.settings["video_local"] = False
            # 文本分析通道：按需选择（中转/豆包/DeepSeek/空跑），切通道时同步 llm_* 模板，不静默改道
            _tc = str((patch or {}).get("txt_channel")
                      or (patch or {}).get("llm_provider") or "").strip().lower()
            if _tc in TXT_CHANNELS:
                apply_txt_channel_template(self.settings, _tc)
            # 风格包落盘：托管 LoRA/ckpt/i2v 随 style_pack 同步（用户自填非托管 LoRA 名会保留）
            if ("style_pack" in (patch or {}) or "custom_genre" in (patch or {})
                    or "genre" in (patch or {})):
                try:
                    self.settings.update(stylepacks.apply_pack_to_params(self.settings))
                except Exception:
                    pass
            # 通道卫生：官方通道缺 Key 时显式回落（不静默卡死）
            try:
                self._channel_hygiene_warns = sanitize_official_channels(self.settings)
            except Exception:
                self._channel_hygiene_warns = []
            try:
                _sm = sanitize_llm_model(self.settings) + sanitize_img_model_fields(self.settings)
                if _sm:
                    self._channel_hygiene_warns = list(self._channel_hygiene_warns or []) + _sm
            except Exception:
                pass
            # 远端地址归一必须在落盘前
            if "comfy_url" in (patch or {}) or str(self.settings.get("img_channel") or "").lower() == "remote":
                try:
                    _cu = normalize_remote_comfy_url(self.settings.get("comfy_url"))
                    if _cu and _cu != str(self.settings.get("comfy_url") or "").strip().rstrip("/"):
                        self.settings["comfy_url"] = _cu
                except Exception:
                    pass
            os.makedirs(DATA_DIR, exist_ok=True)
            tmp = SETTINGS_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, ensure_ascii=False, indent=2)
            os.replace(tmp, SETTINGS_PATH)
            # ⭐ 地址变了 ⇒ 立刻作废 object_info 缓存。
            #    虽然缓存本身也校验 url（见 object_info），但这里主动清一次，
            #    能让「保存后马上刷新」也拿到新机器的数据，不用等 TTL。
            _new_url = str(self.settings.get("comfy_url") or "").strip()
            if _new_url and _new_url != self._oi_url:
                self._oi = None
                self._oi_at = 0.0
                self._oi_fast = None
                self._oi_fast_at = 0.0
        return self.settings

    # -- ComfyUI -------------------------------------------------------
    def client(self, params=None):
        """ComfyUI 客户端。

        ⚠️ 传 `params` 时用**任务快照里的地址**，否则用当前设置。
           任务跑的过程中用户可能改 comfy_url —— 用当前设置会导致
           「提交到 A 机器、回传从 B 机器拉」这种错位。
        """
        url = str((params or {}).get("comfy_url")
                  or self.settings.get("comfy_url")
                  or "http://127.0.0.1:8188")
        return ComfyClient(url)


    def local_comfy_url(self):
        """本机 ComfyUI 地址（配音/字幕/合成等强制本机阶段用）。

        settings 里通常只有一个 comfy_url：切到 remote 后它指向云服务器。
        本机阶段不能跟着用那个地址，否则产物落在远端、回传又不拉 wav/srt/mp4。
        优先显式的 comfy_url_local；否则若当前 comfy_url 已是本机环回就用它；
        再否则回落到 127.0.0.1:8188。
        """
        explicit = str(self.settings.get("comfy_url_local") or "").strip()
        if explicit:
            return explicit
        cur = str(self.settings.get("comfy_url") or "").strip()
        low = cur.lower()
        if cur and ("127.0.0.1" in low or "localhost" in low):
            return cur
        return "http://127.0.0.1:8188"
    def object_info(self, force=False, url=None):
        """取 ComfyUI 的 object_info（带 10 分钟缓存）。

        ⚠️⚠️ 缓存必须绑定 `comfy_url`：切换出图通道（本机 ⇄ 云服务器）后，
           如果还返回旧地址的缓存，界面就会显示**另一台机器**的模型列表。
           实测踩到：切到云服务器后 ckpt 下拉是空的（本机没有 checkpoint），
           用户以为远端没装模型，其实远端有 —— 只是缓存没失效。
        """
        url = (url or self.settings.get("comfy_url") or "http://127.0.0.1:8188")
        with self.lock:
            if (not force and self._oi and (time.time() - self._oi_at) < 600
                    and self._oi_url == url):
                return self._oi
        oi = ComfyClient(url).object_info()
        with self.lock:
            self._oi, self._oi_at, self._oi_url = oi, time.time(), url
        return oi

    # -- 工作流 --------------------------------------------------------
    def workflow(self):
        path = self.settings.get("workflow") or DEFAULT_WORKFLOW
        with self.lock:
            if self._wf is not None and self._wf_path == path:
                try:
                    mt = os.path.getmtime(path)
                except OSError:
                    mt = 0
                if mt == self._wf_mtime:
                    return self._wf, self._wf_mtime
        data = wfcore.load_workflow(path)
        doc = wfcore.WorkflowDoc(data)
        try:
            mt = os.path.getmtime(path)
        except OSError:
            mt = 0
        with self.lock:
            self._wf, self._wf_mtime, self._wf_path = doc, mt, path
        return doc, mt

    # -- 远端路径映射 ---------------------------------------------------
    #: 云服务器 ComfyUI 的安装根目录（仙宫云 ComfyUI 镜像固定在 /root/ComfyUI）。
    #  ⚠️ 这个值必须和远端真实安装位置一致。实测证据：
    #     把本机 `E:\...\output\漫剧` 原样发过去，远端在
    #     `/root/ComfyUI/E:\ComfyUI-aki\...\output\漫剧` 建出了一个畸形目录
    #     （Windows 盘符被当成文件夹名），产物全散在那里，本机永远找不到。
    REMOTE_COMFY_ROOT = "/root/ComfyUI"

    def remote_output_root(self, params):
        """本机 root → 远端 ComfyUI 的 output 根目录。

        ⚠️ 只换根、**保留剧名层级**：远端 SaveImage 拿这个值拼
           `filename_prefix`，落到 `/root/ComfyUI/output/漫剧/<剧名>/...`，
           正好等于本机 `output/漫剧/<剧名>/...` 的相对结构，
           回传时按 subfolder 拼回去就能对齐。
        """
        root = str(params.get("root") or "").replace("\\", "/").rstrip("/")
        # 取 root 里 "output" 之后的部分（通常就是「漫剧」这一级）
        tail = ""
        low = root.lower()
        i = low.rfind("/output/")
        if i >= 0:
            tail = root[i + len("/output/"):]
        elif low.endswith("/output"):
            tail = ""
        return ("%s/output/%s" % (self.REMOTE_COMFY_ROOT, tail)).rstrip("/")

    def remote_input_root(self, params):
        """本机 input 根 → 远端 ComfyUI 的 input 根目录。"""
        return "%s/input" % self.REMOTE_COMFY_ROOT

    def remote_csv_path(self, params):
        """本机 `分镜表.csv` → 远端 Linux 上同一份文件的路径。

        ⚠️ 为什么必须单独有这个方法（实测踩到，别再省）──────────────
        分镜表是**本机磁盘上的文件**，远端要读它只有两条路：
          ① 远端磁盘上恰好有同一份（仙宫云镜像会挂载同一 output 目录时成立）；
          ② 先上传到远端 input，再把 csv_path 指过去。
        这里按 ① 处理：路径按 `output/漫剧/<剧名>/分镜表.csv` 的相对结构映射，
        与 `remote_output_root` 保持完全一致 —— 两处算法必须同源，
        否则 root 指向 A 目录、csv 指向 B 目录，远端照样读不到。

        读不到时的表现是「出图随机」，所以这里宁可把路径写死也不能留本机盘符。
        """
        csvp = str(self.csv_path(params) or "").replace("\\", "/")
        # 取 "output/" 之后的部分（漫剧/<剧名>/分镜表.csv）
        low = csvp.lower()
        i = low.rfind("/output/")
        tail = csvp[i + len("/output/"):] if i >= 0 else ""
        if not tail:
            # 兜底：用剧名拼，至少不会把 Windows 盘符发过去
            tail = "%s/%s/分镜表.csv" % (
                str(params.get("root") or "").replace("\\", "/").rstrip("/").split("/")[-1] or "漫剧",
                sanitize(params.get("drama_name") or "未命名"))
        return "%s/output/%s" % (self.REMOTE_COMFY_ROOT, tail)

    def sync_csv_to_remote(self, params, timeout=120):
        """把**本机**分镜表.csv 推到远端 output 目录（remote 通道专用）。

        ⚠️⚠️ 为什么必须（实测踩到，「图完全不按提示词生成」的第二个根因）──
        远端磁盘上那份 `output/漫剧/<剧名>/分镜表.csv` 是**很久以前的旧文件**：
        实测远端读到的是「Rain at night, an old bridal sedan chair… 雨夜后巷…」
        （中英混杂的早期版本），而本机工作台上用户刚改好的那份根本没上去。
        `remote_csv_path()` 只是**拼了个路径**，从来没把文件传过去。
        于是：
          用户在界面改了提示词 → 点生成 → 远端读旧 CSV → 出图还是老画面
        表现和「翻译没生效」「缓存没清」完全一样，极难定位。

        做法：用 ComfyUI 的 `/upload/image`（它按 `subfolder` 落盘到
        `output/` 或 `input/`），把本机 CSV 覆盖上去。
        ⚠️ 上传失败**不阻断**：远端可能已经有同内容的一份，
           真读不到时下游会报「分镜表读不到」，比直接崩更好定位。
        返回 True/False 表示是否同步成功。
        """
        try:
            # P0-C：params.root 在 remote 下已是 Linux 路径，必须用本机 root 读 CSV
            try:
                _ls = self._load_settings()
            except Exception:
                _ls = dict(self.settings or {})
            _lp = {
                "root": _ls.get("root") or self.settings.get("root") or DEFAULT_OUT_ROOT,
                "drama_name": (params or {}).get("drama_name")
                              or _ls.get("drama_name")
                              or self.settings.get("drama_name"),
            }
            src = self.csv_path(_lp)
            if not os.path.isfile(src):
                return False
            dst = self.remote_csv_path(params)
            # /upload/image 的 subfolder 相对 ComfyUI 根；type=output 落到 output/
            marker = "/output/"
            i = dst.find(marker)
            if i < 0:
                return False
            sub = dst[i + len(marker):].rsplit("/", 1)[0]      # 漫剧/<剧名>
            name = dst.rsplit("/", 1)[-1]                       # 分镜表.csv
            with open(src, "rb") as f:
                data = f.read()
            boundary = "----drama" + uuid.uuid4().hex
            body = []
            for k, v in (("type", "output"), ("subfolder", sub),
                         ("overwrite", "true")):
                body.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                             % (boundary, k, v)).encode("utf-8"))
            body.append(("--%s\r\nContent-Disposition: form-data; name=\"image\"; "
                         "filename=\"%s\"\r\nContent-Type: text/csv\r\n\r\n"
                         % (boundary, name)).encode("utf-8"))
            body.append(data)
            body.append(("\r\n--%s--\r\n" % boundary).encode("utf-8"))
            payload = b"".join(body)
            url = "%s/upload/image" % str(params.get("comfy_url") or "").rstrip("/")
            if not url.startswith("http"):
                return False
            req = urllib.request.Request(url, data=payload, headers={
                "Content-Type": "multipart/form-data; boundary=%s" % boundary,
                "User-Agent": "drama/1.0",
            }, method="POST")
            with _urlopen_via_proxy_fallback(req, timeout=timeout, url=url) as r:
                ok = 200 <= r.status < 300
            self._log("分镜表已同步到远端：%s" % dst, "info")
            return ok
        except Exception as e:
            self._log("分镜表同步失败（远端可能读到旧表）：%s" % str(e)[:120], "warn")
            return False

    def build_prompt(self, params):
        """工作流 → API prompt（含覆写）。返回 (prompt, doc, roles, report, errors)。"""
        # ⚠️ 任务可能强制本机 comfy_url（remote 下的 voice/srt/compose），
        #    object_info 必须跟这次要提交的机器一致。
        _oi_url = str((params or {}).get("comfy_url") or "").strip() or None
        oi = self.object_info(url=_oi_url)
        doc, _ = self.workflow()
        prompt, report = wfcore.to_api_prompt(doc, oi)
        # 必须带上 object_info：出图厂商的角色是**按接线动态生成**的，
        # 少了它就只剩 ROLE_SPECS 里那批静态角色 → 厂商参数会被当成
        # 「工作流里没有对应节点」而整批跳过（界面看着正常、其实没写进去）。
        roles = wfcore.resolve_roles(doc, object_info=oi)
        # ⭐ 出图通道统一裁决：把 image_local 归一到「通道」上。
        #    否则用户在界面选了「云端」，但旧配置里 image_local 还是 True，
        #    ComfyUI 的接口① 开关就会走本地 —— 界面与执行不一致。
        params = dict(params or {})
        _ch, _why = img_channel(params)
        # ⭐ remote（云服务器 ComfyUI）走的也是**本地那套 checkpoint 节点链路**，
        #    只是 comfy_url 指向远端。所以开关必须和 local 一样打开，
        #    否则会切到云端 Partner 分支 —— 那条链要 Comfy 额度、也不读你机器上的模型。
        params["image_local"] = (_ch in ("local", "remote"))
        # A档多风格：按 genre/style_pack 落到 ckpt / i2v_engine / LoRA 旁路字段
        try:
            params = stylepacks.apply_pack_to_params(params)
        except Exception as _sp_e:
            self._log("stylepacks 解析失败：%s" % str(_sp_e)[:120], "warn")

        # ⭐⭐ remote 通道：把**本机 Windows 路径**换写成远端 Linux 路径。
        #    ── 为什么必须（实测踩到）──────────────────────────────────
        #    工作流里 `root` 会作为字面量注入到 #15/#16 两个
        #    PrimitiveStringMultiline，下游 SaveImage / VHS_VideoCombine
        #    拿它拼 filename_prefix。本机填的是
        #    `E:\ComfyUI-aki\...\output\漫剧`，而远端是 Linux ——
        #    `E:\` 这个盘符在那边不存在，写盘要么失败、要么落到
        #    `/root/ComfyUI/E:\...` 这种畸形目录，产物再也找不回来。
        #    出图（SaveImage）受影响、静转动（VHS）同样受影响。
        if _ch == "remote":
            params = dict(params)
            params["root"] = self.remote_output_root(params)
            params["_remote_input_root"] = self.remote_input_root(params)
        vals = self.params_to_values(params)
        # ⚠️ inject="consistency" 的角色（ControlNet 开关/权重）不走通用覆写：
        #    它们和 `cn_weight` 共用 `ControlNetApply.strength`，按顺序写会互相
        #    覆盖（bool 还会把 strength 写成 True/False）。这类参数由
        #    `apply_consistency_params` 统一按类型换算权重后注入，这里跳过。
        _consistency_keys = {s.get("key") for s in wfcore.ROLE_SPECS
                             if s.get("inject") == "consistency"}
        _bypass = {k: v for k, v in vals.items() if k in _consistency_keys}
        vals = {k: v for k, v in vals.items() if k not in _consistency_keys}
        applied, skipped, conflicts = wfcore.apply_overrides(
            doc, prompt, roles, vals, oi)
        for _k in _bypass:
            skipped[_k] = "由一致性参数注入（apply_consistency_params），不走通用覆写"
        for _c in conflicts:
            try:
                self._log("参数冲突：节点 %s 的 %s 被 %s 同时写入，后写的会覆盖"
                          % (_c["node_id"], _c["widget"], " / ".join(_c["keys"])),
                          "warn")
            except Exception:
                pass
        # A档：把风格包的 LoRA / IP-Adapter 权重写进 API prompt（有键才写）
        try:
            _pack = stylepacks.get_pack(params)
            for nid, node in list(prompt.items()):
                ct = (node or {}).get("class_type") or ""
                ins = (node or {}).get("inputs") or {}
                if ct == "LoraLoader":
                    loras = _pack.get("loras") or []
                    if loras:
                        want = str(loras[0].get("name") or "")
                        # 仅当目标名已在 object_info 可选列表、或用户显式 style_lora 时覆写
                        style_lora = str(params.get("style_lora") or want)
                        if style_lora:
                            ins["lora_name"] = style_lora
                            _raw_st = params.get("style_lora_strength")
                            if _raw_st is None or _raw_st == "":
                                _raw_st = loras[0].get("strength")
                            st = float(0.7 if _raw_st is None or _raw_st == "" else _raw_st)
                            ins["strength_model"] = st
                            ins["strength_clip"] = st
                if ct == "easy ipadapterApply":
                    title = ""
                    # 无法从 API prompt 读 title；按权重启发式：先角色后场景
                    pass
            # 按节点出现顺序给两个 easy ipadapterApply 赋权重
            ipa_nodes = [nid for nid, n in prompt.items()
                         if (n or {}).get("class_type") == "easy ipadapterApply"]
            def _fnum(*cands, default=0.0):
                for c in cands:
                    if c is None or c == "":
                        continue
                    try:
                        return float(c)
                    except (TypeError, ValueError):
                        continue
                return float(default)
            if len(ipa_nodes) >= 1:
                prompt[ipa_nodes[0]].setdefault("inputs", {})["weight"] = _fnum(
                    params.get("ipa_weight_char"), params.get("_ipa_weight_char"),
                    (_pack.get("ipadapter") or {}).get("weight_char"), default=0.85)
                prompt[ipa_nodes[0]]["inputs"]["preset"] = params.get("_ipa_easy_preset") or "PLUS (high strength)"
            if len(ipa_nodes) >= 2:
                prompt[ipa_nodes[1]].setdefault("inputs", {})["weight"] = _fnum(
                    params.get("ipa_weight_scene"), params.get("_ipa_weight_scene"),
                    (_pack.get("ipadapter") or {}).get("weight_scene"), default=0.55)
                prompt[ipa_nodes[1]]["inputs"]["preset"] = params.get("_ipa_easy_preset") or "PLUS (high strength)"
            # i2v 引擎：工作流里「本地静转动引擎」ImpactSwitch 默认 select=1=Wan。
            # 仅当显式 i2v_engine=ltx 且 prune 后仍能唯一锁定该开关时才改 select=2。
            eng = str(params.get("i2v_engine") or "wan22_5b").lower()
            if eng in ("ltx", "legacy"):
                # 找 UNETLoader(wan) → ... → ImpactSwitch 的那颗：若 input1 链路含 Wan22/UNET wan
                wan_ids = {nid for nid, n in prompt.items()
                           if (n or {}).get("class_type") in ("UNETLoader", "Wan22ImageToVideoLatent", "ModelSamplingSD3")
                           and "wan" in str(((n or {}).get("inputs") or {}).get("unet_name")
                                            or ((n or {}).get("inputs") or {}).get("vae_name")
                                            or "").lower()}
                # 简化：若图中存在 Wan22ImageToVideoLatent，则把同时吃两条 IMAGE 的本地开关 select→2
                for nid, node in prompt.items():
                    if (node or {}).get("class_type") != "ImpactSwitch":
                        continue
                    ins = node.get("inputs") or {}
                    # 仅当该 switch 的 input1/input2 都是连线（list）时可能是帧选择器
                    i1, i2 = ins.get("input1"), ins.get("input2")
                    if not (isinstance(i1, list) and isinstance(i2, list)):
                        continue
                    # 避免误伤 Kling/Seedance 等 VIDEO 开关：检查源节点是否 VAEDecode
                    src1 = prompt.get(str(i1[0])) or prompt.get(i1[0]) or {}
                    src2 = prompt.get(str(i2[0])) or prompt.get(i2[0]) or {}
                    if (src1.get("class_type") == "VAEDecode" and src2.get("class_type") == "VAEDecode"):
                        ins["select"] = 2
        except Exception as _e:
            try: self._log("A档风格注入跳过：%s" % str(_e)[:140], "warn")
            except Exception: pass

        # ⭐ 一致性单源注入（本地 + 仙宫云 remote 共用）：KSampler/Neg/LoRA/IPA/CN
        try:
            apply_consistency_params(prompt, params, shot_meta=None, app=self)
        except Exception as _cons_e:
            try: self._log("一致性单源注入跳过：%s" % str(_cons_e)[:140], "warn")
            except Exception: pass

        # Phase-2：视频运动参数尽力写入 Wan/i2v 相关节点
        try:
            _vid_motion_inject_into_prompt(self, prompt, params)
        except Exception as _vm_e:
            try: self._log("视频运动注入跳过：%s" % str(_vm_e)[:140], "warn")
            except Exception: pass

        errors = wfcore.validate_prompt(prompt, oi, report["allowed_inputs"])
        return prompt, doc, roles, report, errors, applied, skipped

    # 允许「显式清空」的字段：其余空字符串一律视为「不修改」
    # （空字符串冲掉工作流里的合法下拉值，是实测踩过的坑）
    ALLOW_EMPTY = {"characters", "scenes", "custom_genre", "genre", "llm_api_key", "style",
                   "consistency_anchor", "default_camera",
                   "api_key", "api_token", "tts_api_base", "tts_api_key",
                   "tts_model", "tts_voice",
                   # ⭐ OpenAI 兼容预留位：用户必须能**清空**它们。
                   #    base_url / key / model 留空是合法状态（= 不用这条路）。
                   #    ⚠️ 漏在这里的后果：用户点了清空、界面显示已空，
                   #       但后端静默保留了旧 Key —— 和 script 那次同类。
                   "img_api_base", "img_api_key", "img_api_model",
                   "vid_api_base", "vid_api_key", "vid_api_model",
                   "vision_base_url", "vision_model", "vision_api_key",
                   "doubao_api_key", "doubao_base_url",
                   "doubao_llm_model", "doubao_img_model",
                   "doubao_vid_model", "llm_provider",
                   "video_channel",
                   "kling_access_key", "kling_secret_key", "kling_api_key",
                   "jimeng_access_key", "jimeng_secret_key",
                   "jimeng_base_url", "jimeng_img_req_key", "jimeng_vid_req_key",
                   "liblib_access_key", "liblib_secret_key",
                   "liblib_base_url", "liblib_template_uuid",
                   "comfy_url_local", "qwen_img_api_key", "qwen_img_base_url", "qwen_img_model",
                   "qwen_img_protocol", "qwen_img_local_endpoint",
                   "minimax_api_key", "minimax_base_url", "minimax_h3_model",
                   "minimax_h3_local_endpoint", "minimax_h3_resolution",
                   "tts_channel", "qwen_tts_api_key", "qwen_tts_base_url",
                   "qwen_tts_model", "qwen_tts_vc_model", "qwen_tts_voice",
                   "qwen_tts_language", "qwen_tts_local_endpoint", "qwen_tts_local_model_dir",
                   "music_channel", "minimax_music_api_key", "minimax_music_base_url",
                   "minimax_music_local_endpoint", "minimax_music_model", "minimax_music_prefer",
                   "kling_base_url", "kling_model", "kling_mode", "kling_duration",
                   # Phase-1 一致性：可清空负向 / LoRA / sampler
                   "negative_prompt", "style_lora", "img_sampler",
                   # Phase-2
                   "cn_type"}

    # ⭐ 引擎厂商的键名：`<prefix>_vendor` 与 `<prefix>_v{n}_{参数}`。
    #    前缀**从 wfcore.ENGINE_GROUPS 派生**，不写死 —— 生成器加一组引擎，
    #    这里自动跟着放行，不会再出现「某组选了不生效」。
    @staticmethod
    def _engine_prefixes():
        try:
            return tuple(g.get("prefix") for g in wfcore.ENGINE_GROUPS if g.get("prefix"))
        except Exception:
            return ("img", "t2v", "i2v", "edit")

    @classmethod
    def _is_engine_key(cls, k):
        """k 是否属于某组引擎的选择器或参数键（img_vendor / t2v_v2_model …）。"""
        if not isinstance(k, str) or "_" not in k:
            return False
        for pre in cls._engine_prefixes():
            if k == pre + "_vendor" or k.startswith(pre + "_v"):
                return True
        return False

    def params_to_values(self, p):
        """把界面参数翻译成 {role_key: value}。"""
        p = p or {}
        # ⭐ SDXL 像素量守卫：见 _sdxl_mp_floor 的实测说明。
        #    放在**最前面**，因为下面 v 里 img_megapixels 一旦写进去就直接生效，
        #    之后再改 params 已经晚了（ComfyUI 按最终值建空潜空间）。
        _mp_fix = _clamp_img_megapixels(p)
        if _mp_fix is not None:
            p = dict(p)
            p["img_megapixels"] = _mp_fix
            with self.lock:
                self.pipeline_log.append({
                    "level": "warn",
                    "text": "本地出图像素量 %.2fMP 低于 SDXL 安全下限，已自动抬到 %.2fMP"
                            "（低于此值构图会崩，画面与提示词对不上）"
                            % (float(self.settings.get("img_megapixels") or 0), _mp_fix),
                })
        v = {}
        mp = {
            "script": "script", "drama_name": "drama_name", "genre": "genre",
            "platform": "platform", "shots": "shots", "characters": "characters",
            "scenes": "scenes",
            "custom_genre": "custom_genre",
            "style_preset": "style_preset", "style": "style",
            "llm_base_url": "llm_base_url", "llm_model": "llm_model",
            "llm_api_key": "llm_api_key", "llm_temperature": "llm_temperature",
            # ⭐ OpenAI 兼容生图 / 生视频（预留）。这几项**不是**工作流控件，
            #    所以 params_to_values 里不必真的映射成角色；放这里是为了让
            #    collect() 发上来的值能被白名单接受、参与后续直连调用。
            #    ⚠️ 留空时下面 `val == ""` 分支会跳过（不在 ALLOW_EMPTY 里），
            #    不会把工作流里的合法值冲掉。
            "img_api_base": "img_api_base", "img_api_key": "img_api_key",
            "img_api_model": "img_api_model",
            "vid_api_base": "vid_api_base", "vid_api_key": "vid_api_key",
            "vid_api_model": "vid_api_model",
            "storyboard_mode": "storyboard_mode", "mock": "mock",
            "root": "root", "size": "size",
            "voice_backend": "voice_backend", "voice": "voice",
            "img_model": "img_model", "img_resolution": "img_resolution",
            "img_thinking": "img_thinking", "img_aspect": "img_aspect",
            "ckpt": "ckpt", "vid_model": "vid_model", "vid_mode": "vid_mode",
            # ⭐ 生视频模型三件套：用户可配，不再写死在工作流里
            "vid_unet": "vid_unet", "vid_clip": "vid_clip", "vid_vae": "vid_vae",
            # ⭐ 本地静转动走哪条链路（1=Wan / 2=LTX）：同样写死过，现在可切
            "vid_local_engine": "vid_local_engine",
            "img_megapixels": "img_megapixels", "img_steps": "img_steps",
            "img_seed": "img_seed", "img_cfg": "img_cfg",
            "img_sampler": "img_sampler", "i2i_denoise": "i2i_denoise",
            "negative_prompt": "negative_prompt",
            "style_lora": "style_lora", "style_lora_strength": "style_lora_strength",
            "ipa_weight_char": "ipa_weight_char", "ipa_weight_scene": "ipa_weight_scene",
            "vid_seed": "vid_seed", "randn_source": "randn_source",
                   "cn_enabled": "cn_enabled", "cn_type": "cn_type",
                   "cn_weight": "cn_weight", "cn_end": "cn_end", "cn_start": "cn_start",
                   "vid_fps": "vid_fps", "vid_num_frames": "vid_num_frames",
                   "motion_strength": "motion_strength", "camera_fixed": "camera_fixed",
            "vid_duration": "vid_duration",
            "consistency_anchor": "consistency_anchor",
            "default_gen_mode": "default_gen_mode",
            "shot_default_gen_mode": "shot_default_gen_mode",
            "default_camera": "default_camera",
            "default_seconds": "default_seconds",
        }
        for src, dst in mp.items():
            if src not in p or p[src] is None:
                continue
            val = p[src]
            if isinstance(val, str) and val == "" and src not in self.ALLOW_EMPTY:
                continue
            v[dst] = val
        # ⭐ 题材留空 = 按剧本自动判断。
        #    以前留空会直接不写值，工作流里那个下拉就保留写死的「都市逆袭」，
        #    古装剧本的拆镜气质和定妆造型全被带偏，而且界面看不出错。
        #    用户手选的题材永远优先，这里只补空。
        if not str(v.get("genre") or "").strip():
            _auto_genre = _infer_genre_from_script(p.get("script"))
            if _auto_genre:
                v["genre"] = _auto_genre
        # ⭐ 引擎厂商（4 组）：出图 img / 文生视频 t2v / 图生视频 i2v / 图像编辑 edit。
        #   每组 = `<prefix>_vendor`（选哪家）+ `<prefix>_v{n}_{参数}`（那家的参数）。
        #   键名直接就是角色名，因为角色是按工作流接线生成的，没法预先列在 mp 里。
        #   界面只发「当前选中那家」的参数，其余几家的值存在 settings.json 里，
        #   切回去还在。
        #   ⚠️ 早期这里只放行 `img_v*`，导致 t2v / i2v / edit 三组**选了不生效**
        #      （参数被静默丢弃、开关 select 恒为 1）。按前缀白名单放行全部四组。
        for k, val in p.items():
            if not self._is_engine_key(k):
                continue
            if val is None:
                continue
            if isinstance(val, str) and val == "":
                continue
            v[k] = val
        # 布尔开关（True = 走本地）
        if "image_local" in p:
            v["image_local"] = bool(p["image_local"])
        # ⭐ 出图通道（四选一）：只接受四个合法值，非法值直接忽略
        #    （宁可用旧值，也不要把一个错字符串写进配置）。
        if "img_channel" in p:
            _c = str(p.get("img_channel") or "").strip().lower()
            if _c in IMG_CHANNELS:
                v["img_channel"] = _c
                # 同步旧开关，保证只认旧字段的老代码也走对路。
                # ⚠️⚠️ remote 必须和 local 一样算「本地链路」——
                #    这里漏过一次（写成 _c == "local"），后果是：
                #    界面选了「云服务器 ComfyUI」、节点 17 的开关却仍是云端，
                #    于是实际跑 Krea 云端节点 → `Unauthorized: Please login first`。
                #    这类「选了 A 实际跑 B」不报配置错，只报上游鉴权失败，极难自查。
                v["image_local"] = (_c in ("local", "remote"))
                v["img_direct_off"] = (_c != "direct")
        if "video_local" in p:
            v["video_local"] = bool(p["video_local"])
        if "video_channel" in p:
            _vc = str(p.get("video_channel") or "").strip().lower()
            if _vc in VIDEO_CHANNELS:
                v["video_channel"] = _vc
                if _vc in ("local", "remote"):
                    v["video_local"] = True
                elif _vc == "cloud":
                    v["video_local"] = False
        for _dk in ("doubao_api_key", "doubao_base_url", "doubao_llm_model",
                    "doubao_img_model", "doubao_vid_model", "doubao_dry_run",
                    "llm_provider"):
            if _dk in p and p[_dk] is not None:
                v[_dk] = p[_dk]
        # ⭐⭐ 静转动也要跟「出图通道」联动（否则云服务器只管出图、不管生视频）。
        #    节点 18 只有两条路：
        #       True  → 节点 85 本地 LTX（checkpoint 链路，跑在 comfy_url 那台机器）
        #       False → 节点 84 云端 Kling（**扣 Comfy 额度**）
        #    选了「④ 云服务器 ComfyUI」却让 video_local=False 的话，
        #    静转动会绕过你租的 4090、去跑付费的云端 Kling ——
        #    和「选了云服务器实际跑本机」是同一类错，只是方向相反。
        #    ✅ remote 通道下强制 True：远端镜像里已有
        #       ltxv-2b-0.9.8-distilled.safetensors，LTX 能直接跑。
        #    ⚠️ direct 通道不强制：直连中转只管出图，静转动仍按用户选择。
        _c2 = str(p.get("img_channel") or self.settings.get("img_channel") or "").strip().lower()
        if _c2 == "remote":
            v["video_local"] = True
        if "shot_index" in p and p["shot_index"]:
            v["shot_index"] = int(p["shot_index"])
        # ⭐ 单镜重跑：cache_bust 是「本镜内容指纹」，写进工作流后
        #    会参与 ComfyUI 缓存签名 ⇒ 强制该镜重算（详见 wfcore 的说明）。
        if p.get("cache_bust"):
            v["cache_bust"] = str(p["cache_bust"])
        # ⭐ 本镜提示词的英文版：本地 SD 的 CLIP 只认英文，中文会被切成
        #    字节碎片（实测 55 个乱码 token），所以本地出图前先翻译。
        #    空值不写 —— 留空时节点行为完全不变（直连/云端不需要翻译）。
        if p.get("pos_en"):
            v["pos_en"] = str(p["pos_en"])
        # ⭐ 逐镜参考素材（一致性）：由 ref_pick_spec() 组装后透传。
        #    定妆照 → ref_pick，场景图 → ref_pick_scene，两路独立。
        for _mk, _sub, role_key in self.REF_KINDS:
            if p.get(role_key):
                v[role_key] = str(p[role_key])
        # ⭐ 配音只重配指定镜（only_shots="3" / "3,5,7"）
        if p.get("only_shots"):
            v["only_shots"] = str(p["only_shots"])
        # ⭐ 配音内容指纹：强制配音节点在「台词改了 / 产物被删」时重跑。
        #    它必须参与缓存签名，否则节点会缓存命中、根本不执行（实测踩到）。
        if p.get("voice_token"):
            v["voice_token"] = str(p["voice_token"])
        # ⭐ 配音云端接口（预留）：透传给 DramaVoiceAll 的 tts_* 输入。
        #    这几个是**非连线**输入（工作流里没写），必须显式写值才生效。
        for src, dst in (("tts_api_base", "tts_base_url"),
                         ("tts_api_key", "tts_api_key"),
                         ("tts_model", "tts_model"),
                         ("tts_voice", "tts_voice")):
            val = p.get(src)
            if val is None or (isinstance(val, str) and not val.strip()):
                continue
            v[dst] = str(val).strip()
        return v

    def _billing_nodes_in_workflow(self):
        """**当前工作流里**实际用到的计费节点个数（不是全部可用类型）。

        ⚠️ 为什么不能用 `len(wfcore.billing_nodes(object_info))`：
           那个函数返回的是「所有可用的云端节点类型」，实测 **233** 个；
           而这份工作流只有 8 个云端节点。界面显示 233 会让用户以为
           「随便跑一下就要花 233 次钱」，警告就完全失去意义了。
        """
        try:
            doc, _mt = self.workflow()
            used = set()
            for n in getattr(doc, "nodes", None) or []:
                ct = str((n or {}).get("type") or "")
                if ct:
                    used.add(ct)
            billing = wfcore.billing_nodes(self.object_info_fast())
            return len(used & set(billing))
        except Exception:
            return 0

    # -- 云端 API 鉴权（生图 / 生视频 / 配音共用）------------------------
    def comfy_extra_data(self, params=None):
        """构造提交给 ComfyUI 的 extra_data —— 云端节点的鉴权入口。

        ⭐ 为什么是这个位置：partner/* 节点的 `api_key_comfy_org` /
        `auth_token_comfy_org` 是 **Hidden 输入**，ComfyUI 不从工作流里读，
        而是从提交请求的 extra_data 读（execution.py:202-205 实证）。
        所以只要在这里注入一次，出图、图像编辑、生视频的**全部**云端节点
        都会自动带上鉴权头 —— 既不用改工作流，也不用逐节点填 Key。

        返回 {} 时（没填 Key）行为与改动前完全一致：ComfyUI 侧拿不到 Key，
        云端节点会照旧报「未登录」，不会静默改变任何行为。
        """
        p = params if params is not None else self.settings
        out = {}
        key = str(p.get("api_key") or "").strip()
        tok = str(p.get("api_token") or "").strip()
        if key:
            out["api_key_comfy_org"] = key
        if tok:
            out["auth_token_comfy_org"] = tok
        return out

    def object_info_fast(self):
        """给**首屏**用的 object_info：短超时、不重试、失败返回 {}。

        ⭐ 为什么需要单独一个：`ComfyClient.object_info()` 默认重试 4 次 × 90 秒
           超时 —— ComfyUI 没起时要等 78 秒才失败，而 bootstrap 是首屏唯一
           数据源 ⇒ 界面白屏（实测踩到）。首屏只需要「有没有 ComfyUI」这个
           信息，慢一点没意义，快失败才对。
        ⚠️ 故意不走 `self.object_info()`：那个带 600 秒缓存，会把「连不上」
           这件事也缓存住，用户重启 ComfyUI 后界面还是空的。
        ⚠️⚠️ 这里**必须**把 timeout 传下去。`ComfyClient._request()` 里是
           `timeout = timeout or self.timeout` —— 只构造短超时的 client
           而不传 timeout 是**无效**的（会被实例默认值覆盖回 90 秒）。
           早期写成 `object_info(retries=1, timeout=6)`（那时该方法还没有
           timeout 形参）会抛 TypeError，被下面的 `except Exception` 吞掉
           ⇒ **永远返回 {}** ⇒ 所有预设下拉（题材/平台/画风/音色/尺寸/ckpt…）
           全空，且静默无提示。改完务必用 `App().presets()` 实测非空。

        ⭐⭐ 短 TTL 缓存（10 秒）—— 单次 `bootstrap()` 会调本方法 **5 次**
           （presets / current_values / missing_roles / check_workflow / billing_nodes），
           而完整 `/object_info` 有 1493 个节点、热态 ~0.45 秒、冷态 ~2.7 秒。
           不加缓存时单次 bootstrap 实测 **2.6 秒**，冷启会到十几秒，
           逼近前端 30 秒超时 ⇒ 「下拉偶发为空」甚至首屏报错。
           TTL 取 10 秒：足够覆盖一次 bootstrap 的 5 次调用（彼此间隔毫秒级），
           又短到用户重启 ComfyUI 后十几秒内就能自愈 —— 不会像
           `self.object_info()` 的 600 秒缓存那样把「连不上」也缓存住。
           ⚠️ 只缓存**成功**结果：失败返回 {} 时不写缓存，否则会把
           「ComfyUI 没起」钉住 10 秒，反而更糟。
        """
        now = time.time()
        url = self.settings.get("comfy_url") or "http://127.0.0.1:8188"
        with self.lock:
            if (self._oi_fast and (now - self._oi_fast_at) < 10
                    and self._oi_fast_url == url):
                return self._oi_fast
        # ⚠️ 云端实例关机时 settings.comfy_url 会 503，而本机 8188 通常还活着。
        #    只试一次就返回 {} 会让**所有**预设下拉全空（音色/尺寸/题材…），
        #    用户看不出原因。这里再试一次本机地址，让首屏至少能用。
        urls = [url]
        local = self.local_comfy_url()
        if local and local != url:
            urls.append(local)
        for u in urls:
            try:
                oi = ComfyClient(u).object_info(retries=1, timeout=6)
            except Exception:
                continue
            if oi:
                with self.lock:
                    self._oi_fast, self._oi_fast_at = oi, now
                    self._oi_fast_url = url
                return oi
        return {}

    def cloud_ready(self, params=None):
        """云端接口是否已配置（界面据此提示「未配置 Key」）。"""
        p = params if params is not None else self.settings
        return bool(str(p.get("api_key") or "").strip()
                    or str(p.get("api_token") or "").strip())

    # -- 预设（直接从 /object_info 抽，避免两处维护）--------------------
    def presets(self):
        # ⚠️ 用 fast 版：ComfyUI 没起时 `object_info()` 要重试 4 次、
        #    耗时 60+ 秒才失败，而 bootstrap 是首屏唯一数据源 ⇒ 用户白等。
        #    连不上时预设本来就是空的（外面有 try + warn 兜底），
        #    重试不会改变结果，只会拖慢首屏。
        oi = self.object_info_fast()
        out = {"styles": [], "genres": [], "platforms": [], "voices": [],
               "sizes": [], "img_models": [], "vid_models": [], "ckpts": [],
               "storyboard_modes": [], "voice_backends": [],
               "img_resolutions": [], "img_thinkings": [], "img_aspects": [],
               "vid_modes": [], "vid_durations": [], "vendors": [],
               "engine_groups": []}

        def combo(cls, name):
            spec = (oi.get(cls) or {}).get("input", {})
            for sec in ("required", "optional"):
                s = (spec.get(sec) or {}).get(name)
                if isinstance(s, (list, tuple)) and s:
                    t = s[0]
                    if isinstance(t, list):
                        return list(t)
                    opts = s[1] if len(s) > 1 and isinstance(s[1], dict) else {}
                    if isinstance(opts.get("options"), list):
                        return list(opts["options"])
            return []

        out["styles"] = combo("DramaScriptToStoryboard", "style_preset")
        out["genres"] = combo("DramaScriptToStoryboard", "genre")
        out["platforms"] = combo("DramaScriptToStoryboard", "platform")
        out["storyboard_modes"] = combo("DramaScriptToStoryboard", "storyboard_mode")
        out["voices"] = combo("DramaVoiceAll", "voice")
        out["voice_backends"] = combo("DramaVoiceAll", "backend")
        out["sizes"] = combo("DramaComposeEpisode", "size")
        # ComfyUI 未连接时 object_info 为空 → sizes=[] → 前端成片尺寸下拉点不动。
        # 枚举写死在 nodes.COMPOSE_SIZE_CHOICES，离线也必须可选。
        if not out["sizes"]:
            out["sizes"] = list(_read_nodes_const("COMPOSE_SIZE_CHOICES", []) or [])
        # 即便在线，也并上 nodes.py 最新枚举（Comfy 未重启时 object_info 可能缺新档）。
        _node_sizes = list(_read_nodes_const("COMPOSE_SIZE_CHOICES", []) or [])
        if _node_sizes:
            seen = set(out["sizes"])
            for x in _node_sizes:
                if x not in seen:
                    out["sizes"].append(x)
                    seen.add(x)

        # ⭐⭐ ComfyUI 连不上时的静态兜底。
        #    ── 为什么必须有（真实踩到）────────────────────────────────
        #    这些下拉的取值本来就是**写死在 nodes.py 里的枚举常量**
        #    （DRAMA_GENRE_CHOICES / STYLE_PRESET_CHOICES / …），
        #    问 ComfyUI 只是为了「单一事实来源」，不是真的需要它在线。
        #    但原来的实现只走 /object_info：云服务器一挂（502）或 ComfyUI
        #    没启动，所有预设就变成空数组 ——
        #    于是「题材」下拉**一个选项都没有**，用户根本选不到
        #    「✎ 自定义」，自然也就填不了自定义题材（他只会觉得「点不动」）。
        #    下拉空了还不报错，是最难自查的一类故障。
        #    修法：拿不到在线枚举时，直接从 nodes.py 读同一个常量。
        if not out["genres"]:
            out["genres"] = list(_read_nodes_const("DRAMA_GENRE_CHOICES", []) or [])
        if not out["styles"]:
            out["styles"] = list(_read_nodes_const("STYLE_PRESET_CHOICES", []) or [])
        # ⚠️ 下面三个是**内联**在 INPUT_TYPES 里的枚举（不是模块级常量），
        #    所以走 `_input_choices()` 直接从节点类的定义里取，而不是读常量名。
        for key, cls, field in (
                ("platforms", "DramaScriptToStoryboard", "platform"),
                ("storyboard_modes", "DramaScriptToStoryboard", "storyboard_mode"),
                ("voice_backends", "DramaVoiceAll", "backend")):
            if not out[key]:
                out[key] = _input_choices(cls, field)

        out["ckpts"] = combo("CheckpointLoaderSimple", "ckpt_name")
        # ⭐ 给「生图模型」下拉一份**带标注 + 已过滤**的列表。
        #    为什么必须过滤：ComfyUI 把**所有** checkpoint 都列在同一个下拉里，
        #    而本机还有 LTX 视频模型（128 通道，不能出图）。用户误选会直接失败，
        #    且报错信息（channel mismatch）完全看不出是选错了模型。
        out["ckpt_opts"] = self._ckpt_options(out["ckpts"])
        # ⭐ 生视频模型三件套的下拉：同样取自 ComfyUI 的**真实文件列表**，
        #    这样界面上永远只列磁盘里真有的模型，选不出 bad_combo。
        try:
            out["unet_opts"] = combo("UNETLoader", "unet_name")
            out["clip_opts"] = combo("CLIPLoader", "clip_name")
            out["vae_opts"] = combo("VAELoader", "vae_name")
        except Exception:
            out["unet_opts"] = out["clip_opts"] = out["vae_opts"] = []
        try:
            out["style_packs"] = stylepacks.pack_choices()
            out["style_pack_detail"] = {
                k: {
                    "ckpt": v.get("ckpt"),
                    "lora": ((v.get("loras") or [{}])[0].get("name") if v.get("loras") else ""),
                    "lora_strength": ((v.get("loras") or [{}])[0].get("strength") if v.get("loras") else 0.7),
                    "trigger": (
                        v.get("trigger")
                        or ((v.get("loras") or [{}])[0].get("trigger") if v.get("loras") else "")
                        or ""
                    ),
                    "loras": v.get("loras"),
                    "i2v_engine": v.get("i2v_engine"),
                    "visual_tags": v.get("visual_tags") or v.get("genre_hints"),
                    "negative": v.get("negative"),
                    "note": v.get("note"),
                }
                for k, v in stylepacks.STYLE_PACKS.items()
            }
        except Exception:
            out["style_packs"] = []
            out["style_pack_detail"] = {}

        # curated excellent LoRAs for Resources page
        try:
            out["curated_loras"] = curated_loras.curated_loras()
        except Exception:
            out["curated_loras"] = []

        # 动态下拉（Gemini 的 model / Kling 的 model_name）在 options[].key 里
        def dynamic(cls, name):
            spec = (oi.get(cls) or {}).get("input", {})
            for sec in ("required", "optional"):
                s = (spec.get(sec) or {}).get(name)
                if isinstance(s, (list, tuple)) and len(s) > 1 \
                        and isinstance(s[1], dict):
                    opts = s[1].get("options")
                    if isinstance(opts, list):
                        keys = [o.get("key") for o in opts if isinstance(o, dict)]
                        return [k for k in keys if k]
            return []

        out["img_models"] = dynamic("GeminiNanoBanana2V2", "model")
        out["vid_models"] = combo("KlingImage2VideoNode", "model_name")
        out["vid_modes"] = combo("KlingImage2VideoNode", "mode")
        out["vid_durations"] = combo("KlingImage2VideoNode", "duration")

        # Gemini 选中档位下的子选项（比例/分辨率/思考档）
        try:
            opt = (oi["GeminiNanoBanana2V2"]["input"]["required"]["model"][1]
                   ["options"][0]["inputs"])
            for sec in ("required", "optional"):
                for nm, sv in (opt.get(sec) or {}).items():
                    if nm == "aspect_ratio":
                        out["img_aspects"] = list(sv[1].get("options") or [])
                    elif nm == "resolution":
                        out["img_resolutions"] = list(sv[1].get("options") or [])
                    elif nm == "thinking_level":
                        out["img_thinkings"] = list(sv[1].get("options") or [])
        except (KeyError, IndexError, TypeError, AttributeError):
            pass

        # 引擎清单 + 每家的参数（按工作流接线生成，见 wfcore.engine_roles）
        # ⭐ 分组：出图（img）/ 文生视频（t2v）/ 图生视频（i2v）/ 图像编辑（edit）。
        #   成员全靠「接线拓扑 + 上游输出类型」在运行时发现 ⇒ 生成器加/删一家引擎，
        #   面板自动跟着变，桌面端里没有写死任何厂商名单。
        try:
            doc, _ = self.workflow()
            _roles, groups = wfcore.engine_roles(doc, oi)
            if groups:
                out["engine_groups"] = groups
                # 兼容旧字段：第一个 IMAGE 组就是原来的「出图厂商」
                for g in groups:
                    if g.get("prefix") == "img":
                        out["vendors"] = g["vendors"]
                        out["vendor_switch"] = {
                            "key": g["switch_key"],
                            "node_id": g["switch_node_id"],
                        }
                        break
        except Exception:
            pass
        return out

    # -- 成本护栏（P0-1）------------------------------------------------
    def cost_report(self, body):
        """按**实际要跑的阶段**算成本，给界面弹确认用。

        ⭐ 关键：先 `prune_to_ancestors` 裁到该阶段真正会用到的节点，再算钱 ——
        否则会把「同一时刻不会执行」的其它引擎也算进去（谎报 14 个）。
        zone0 / zone1 / voice / compose 这类**零成本**阶段应报 0。
        """
        key = (body or {}).get("stage") or ""
        shots = (body or {}).get("shots") or 0
        try:
            shots = int(shots)
        except (TypeError, ValueError):
            shots = 0

        params = dict(self.settings)
        params.update((body or {}).get("params") or {})

        if key == "zone2":
            want = str(params.get("img_channel") or "").strip().lower()
            _ch, _why = img_channel(params)
            # 用户选了直连中转站：即使模型名未齐也不得去探 Comfy（否则成本查询会对着已关机云机挂起，单镜点击像没反应）
            if want == "direct" or _ch == "direct":
                return {
                    "count": 0, "times": 1, "billing": [], "stage": key,
                    "scoped_nodes": 0, "direct": True, "channel": "direct",
                    "note": "区二走直连中转站，不消耗 Comfy 额度",
                    "img_channel_reason": _why or "",
                }
            if _ch in ("local", "remote"):
                return {
                    "count": 0, "times": 1, "billing": [], "stage": key,
                    "scoped_nodes": 0, "direct": False, "channel": _ch,
                    "note": ("区二走云服务器 ComfyUI，不消耗 Comfy 额度"
                             "（按你租的 GPU 开机时长计费）"
                             if _ch == "remote" else
                             "区二走本地 Checkpoint，不消耗 Comfy 额度（占用本机算力）"),
                }

        if key in ("zone0", "zone1", "voice", "srt", "compose", "export"):
            return {
                "count": 0, "times": 1, "billing": [], "stage": key or "(none)",
                "scoped_nodes": 0, "direct": False, "channel": "n/a",
                "note": "该阶段不消耗 Comfy 额度",
            }

        try:
            doc, _ = self.workflow()
            prompt, _doc, _roles, _rep, errors, _a, _s = self.build_prompt(params)
        except ComfyError as e:
            return {
                "ok": False, "offline": True, "count": 0, "times": 1,
                "billing": [], "stage": key or "(全流程)", "scoped_nodes": 0,
                "note": "ComfyUI 不可用，无法估算节点成本（实例可能关机）",
                "error": str(e),
            }

        stage = STAGE_BY_KEY.get(key)

        try:
            if key and key not in REMOTE_ELIGIBLE_STAGES:
                oi = self.object_info(url=self.local_comfy_url())
            else:
                oi = self.object_info()
        except ComfyError as e:
            return {
                "ok": False, "offline": True, "count": 0, "times": 1,
                "billing": [], "stage": key or "(全流程)", "scoped_nodes": 0,
                "note": "ComfyUI 不可用，无法估算节点成本（实例可能关机）",
                "error": str(e),
            }


        if stage:
            targets = resolve_stage_targets(stage, doc)
            sub = prune_to_ancestors(prompt, targets) if targets else {}
            # ⭐ i2v 若有已存图片，提交前会把首帧改成「读磁盘」，
            #    出图链整条不会执行 ⇒ 这里按同样的接线剪一次。
            if key == "i2v" and shots and _has_shot_image(
                    self.episode_dir(params)):
                sub = _cut_i2v_first_frame(sub)
                # ⚠️ 剪掉连线还不够：出图链的节点仍留在 dict 里，
                #    `cost_report` 会照样把它们算成「会执行」——
                #    有图时护栏仍然报出图厂商的钱（实测差一整条 Gemini 链）。
                #    剪完连线必须再沿 targets 剪一次可达性，孤儿链才真正消失。
                sub = prune_to_ancestors(sub, targets) if targets else sub
            sub = _prune_inactive_branches(sub, targets)
        else:
            # 全流程：只把 FULL_ORDER 里真正会跑的阶段的输出并起来，
            # 再沿「被选中的 switch 分支」剪一次。否则 t2v / r2v 这类
            # 不在全流程里的引擎也会被算进「会执行」。
            targets = []
            for _k in FULL_ORDER:
                _st = STAGE_BY_KEY.get(_k)
                if _st:
                    targets.extend(resolve_stage_targets(_st, doc))
            targets = list(dict.fromkeys(targets))
            sub = _prune_inactive_branches(
                prune_to_ancestors(prompt, targets) if targets else prompt,
                targets)
        if not sub:
            sub = {}

        rep = wfcore.cost_report(sub, oi, shot_count=shots, stage=key or None)
        rep["stage"] = key or "(全流程)"
        rep["scoped_nodes"] = len(sub)
        return rep

    # -- 分镜表路径 / 镜头数 -------------------------------------------
    def csv_path(self, params):
        p = params or self.settings
        root = (p.get("root") or DEFAULT_OUT_ROOT).replace("\\", "/").rstrip("/")
        name = (p.get("drama_name") or "我的漫剧").strip()
        return "%s/%s/分镜表.csv" % (root, name)

    def episode_dir(self, params):
        p = params or self.settings
        root = (p.get("root") or DEFAULT_OUT_ROOT).replace("\\", "/").rstrip("/")
        # ⭐ 剧名必须**按节点的 sanitize 规则**清理，否则两边算出不同目录：
        #    · 节点侧 nodes.sanitize 会删掉 \ / : * ? " < > | 并去掉 ".."；
        #    · 桌面端若原样拼接，「a/b」会变成两级目录 —— 桌面端读 a/b/分镜表.csv，
        #      节点写 a/b（同一处）看似一致，但「剧名带斜杠」时 os.makedirs
        #      会真的建出嵌套目录，产物散落在意料之外的位置。
        #    两边用同一套规则是唯一安全的做法。
        name = _safe_dir_name(p.get("drama_name") or "我的漫剧")
        return "%s/%s" % (root, name)

    def shot_count(self, params):
        n = count_csv_rows(self.csv_path(params))
        return n if n and n > 0 else 0

    # -- 分镜级操作（本项目新增：分镜可编辑 + 单镜重生成）----------------
    def shot_fingerprint(self, params, shot):
        """第 `shot` 镜的内容指纹 —— 写进 cache_bust 用来强制该镜重算。

        指纹**只由这一镜的内容决定**，所以：
          · 改了第 3 镜 → 只有第 3 镜指纹变 → 只有它重跑；
          · 其余镜指纹不变 → 缓存命中，不重跑、不花钱。
        """
        try:
            # ⚠️ 用**本机路径**读：remote 通道下 params["root"] 已被换成
            #    /root/ComfyUI/... ，本机读不到 ⇒ 返回 "" ⇒ cache_bust 失效
            #    ⇒ 改了提示词再点重生成，ComfyUI 仍命中缓存、画面完全不动。
            rows = storyboard.read_shots(self.csv_path(None))
        except storyboard.StoryboardError:
            return ""
        i = int(shot) - 1
        if i < 0 or i >= len(rows):
            return ""
        r = rows[i]
        raw = "\x1f".join(str(r.get(k, "") or "") for k in storyboard.COLUMNS)
        h = 0
        for ch in raw:
            h = (h * 131 + ord(ch)) & 0xFFFFFFFFFFFFFFFF
        return "%016x" % h

    def voice_fingerprint(self, params=None, shots=None):
        """配音的内容指纹 —— 强制 DramaVoiceAll 重跑（它没有逐镜字面量）。

        ⭐ 为什么必须单独有一个：配音节点的 `csv_path` / `out_dir` 都是
        **连线输入**，只贡献祖先签名。所以「改了台词」「删了某镜的 wav
        想重配」这两件事，节点签名都不会变 ⇒ 缓存命中 ⇒ 节点不执行 ⇒
        产物永远不更新。实测踩到：日志「命中缓存：9 个节点 / done_nodes: 0」，
        输出却报「跳过(已有) 1」，看着成功、其实啥都没干。

        指纹构成 = 「要配的那几镜的台词」＋「这几镜现有产物的有无/大小/时间」。
        这样：
          · 台词改了 → 指纹变 → 重跑；
          · 产物被删了 → 指纹变 → 重跑（把文件补回来）；
          · 什么都没动 → 指纹不变 → 保持缓存（不重复花钱花时间）。
        """
        p = params or self.settings
        try:
            rows = storyboard.read_shots(self.csv_path(p))
        except Exception:
            return ""
        ep = self.episode_dir(p)
        try:
            art = storyboard.scan_artifacts(ep, rows)
        except Exception:
            art = {}
        want = None
        if shots:
            want = set()
            for s in shots:
                try:
                    want.add(int(s))
                except (TypeError, ValueError):
                    pass
        parts = []
        for i, r in enumerate(rows, 1):
            if want is not None and i not in want:
                continue
            line = str(r.get("台词", "") or "").strip()
            if not line:
                continue
            sid = r.get("_sid") or str(i)
            a = art.get(sid) or {}
            vp = a.get("voice") or ""
            stamp = ""
            if vp and os.path.isfile(vp):
                try:
                    st = os.stat(vp)
                    stamp = "%d-%d" % (st.st_size, st.st_mtime_ns)
                except OSError:
                    stamp = "err"
            parts.append("%d:%s:%s" % (i, line, stamp))
        if not parts:
            return ""
        h = 0
        for ch in "\x1e".join(parts):
            h = (h * 131 + ord(ch)) & 0xFFFFFFFFFFFFFFFF
        token = "%016x" % h
        # ⭐ 「显式指定镜号」= 用户明确要求重生成这几镜 ⇒ 必须每次真触发重算。
        #    仅靠「台词＋产物状态」的确定性指纹不够：同一镜连续点两次
        #    「重生成」，或「删产物→配好→再删→再点」这种状态回归，指纹不变
        #    ⇒ ComfyUI 缓存命中 ⇒ 节点根本不执行，却报「成功」。
        #    实测踩到：第二次运行日志「命中缓存：9 个节点 / done_nodes: 0」，
        #    输出却说「成 1」，而 wav 根本没重新落盘（静默失效）。
        #    这里追加一次性随机后缀，保证每次显式重跑都刷新签名。
        #    整集自动跑（want is None）不加随机数 —— 保持幂等，避免无谓重算。
        if want is not None:
            token += "-" + ("%08x" % (int(time.time_ns()) & 0xFFFFFFFF))
        return token

    # ⭐ 三路参考素材：定妆照（character）/ 场景图（scene）/ 参考视频（video）。
    #    元数据键名 / refs 子目录 / 角色键 三者一一对应，加一路只需在这里加一行。
    REF_KINDS = (("ref_image", "character", "ref_pick"),
                 ("ref_scene", "scene", "ref_pick_scene"),
                 ("ref_video", "video", "ref_pick_video"))

    def ref_pick_spec(self, params=None, kind="ref_image"):
        """把每镜的参考素材拼成 DramaStoryboardLoad 认的字符串。

        格式："3=镜003_ref.png;5=xxx.png"（分号分隔）。
        ⭐ 同一镜**多张**用 `|` 分隔："3=陆砚舟.png|苏晚.png" —— 一个场景多个人物。
        来源是旁挂元数据 shots_meta.json 里每镜的 ref_image / ref_scene / ref_video
        字段（由分镜工作台上传后写入；值可以是 str 或 list）。

        ⭐ 为什么必须走这条路：工作流里只有一个全局 LoadImage，
        所有镜共用一张参考图 —— 而「角色一致性」要求不同角色/不同镜
        能用各自的正脸图。这里把「逐镜选图」做进取镜节点，一处生效。
        没有一镜配了参考素材 ⇒ 返回 "" ⇒ 完全保持原行为。

        kind: "ref_image"=定妆照（默认）/ "ref_scene"=场景图 / "ref_video"=参考视频。
        """
        params = params or self.settings
        csvp = self.csv_path(params)
        try:
            meta = storyboard.read_meta(csvp)
        except Exception:
            return ""
        if not meta:
            return ""
        try:
            rows = storyboard.read_shots(csvp)
        except storyboard.StoryboardError:
            return ""
        parts = []
        for i, r in enumerate(rows, 1):
            sid = r.get("_sid") or str(i)
            val = (meta.get(sid) or {}).get(kind)
            # ⭐ 值可能是 str（单个）或 list（多个角色）—— 统一成名字列表
            if isinstance(val, (list, tuple)):
                names = [str(x).strip() for x in val if str(x).strip()]
            else:
                names = [str(val or "").strip()]
            names = [n for n in names if n]
            if names:
                parts.append("%d=%s" % (i, "|".join(names)))
        return ";".join(parts)

    # -- 角色一致性 · 生成后校验（P2-1）-------------------------------
    def consistency_report(self, params=None):
        """对当前剧集做一致性校验。**纯只读**，不碰任何产物。

        ⭐ 定位：这是「生成后」的把关环节。参考图链路保证「该喂的喂了」，
        但喂了不等于模型照做 —— 这一步把「哪几镜可能漂了」指出来，
        让用户知道该看哪几张，而不是逐张肉眼比。

        没有任何产物 / 没配参考图 / 环境缺 Pillow 时都**不报错**，
        而是返回 available=False + 原因，界面照常显示，不影响主流程。
        """
        p = params or self.settings
        csvp = self.csv_path(p)
        ep = self.episode_dir(p)
        try:
            rows = storyboard.read_shots(csvp)
        except Exception as e:
            return {"ok": False, "available": False,
                    "reason": "读不到分镜表：%s" % e,
                    "shots": [], "summary": {"verdict": "skip", "checked": 0}}
        try:
            meta = storyboard.read_meta(csvp)
        except Exception:
            meta = {}
        try:
            art = storyboard.scan_artifacts(ep, rows)
        except Exception:
            art = {}
        rep = consistency.check_episode(ep, rows, meta, artifacts=art)
        rep["csv"] = csvp
        return rep


    # -- P1-5：Vision 一致性抽检 + 可选重试 ------------------------
    def consistency_vision_report(self, body=None):
        """生成后 Vision/多模态抽检。不改产物。

        body:
          shots: all | [1,2,…]
          kind: character | scene | both
          mock / mock_results: 离线冒烟（不触网）
          max_shots: 单次上限（默认 12）
        未配置 Vision 时 available=False + 清晰 reason（仍 ok 结构可给 UI）。
        """
        body = body or {}
        p = dict(self.settings)
        # 允许临时覆盖（不落盘）
        for k in ("vision_base_url", "vision_model", "vision_api_key",
                  "llm_base_url", "llm_model", "llm_api_key"):
            if k in body and body.get(k) is not None:
                p[k] = body.get(k)

        csvp = self.csv_path(p)
        ep = self.episode_dir(p)
        try:
            rows = storyboard.read_shots(csvp)
        except Exception as e:
            return {"ok": False, "available": False,
                    "reason": "读不到分镜表：%s" % e,
                    "shots": [], "failed_shots": [],
                    "summary": {"verdict": "skip", "checked": 0}}
        try:
            meta = storyboard.read_meta(csvp)
        except Exception:
            meta = {}
        try:
            art = storyboard.scan_artifacts(ep, rows)
        except Exception:
            art = {}

        kind = str(body.get("kind") or "character").strip() or "character"
        shots_filter = body.get("shots", "all")
        max_shots = body.get("max_shots", 12)
        try:
            max_shots = int(max_shots)
        except Exception:
            max_shots = 12

        mock_flag = bool(body.get("mock"))
        mock_results = body.get("mock_results")
        if mock_flag and mock_results is None:
            # 默认：凡有图的镜判 pass，便于接线冒烟
            mock_results = {}

        prov = consistency.resolve_vision_settings(p)
        chat_fn = None
        provider_info = {
            "ok": prov.get("ok"),
            "source": prov.get("source"),
            "model": prov.get("model") or "",
            "base": prov.get("base") or "",
            "reason": prov.get("reason") or "",
        }

        if mock_results is not None or mock_flag:
            # 离线：不要求真实 Vision
            if mock_results == {} or mock_results is True:
                # 自动按行造 mock：偶数 fail 便于测 retry
                auto = {}
                want = shots_filter
                for i, _r in enumerate(rows, 1):
                    if want not in (None, "", "all", "*") and isinstance(want, (list, tuple)):
                        try:
                            if int(i) not in set(int(x) for x in want):
                                continue
                        except Exception:
                            pass
                    auto[str(i)] = {
                        "pass": (i % 2 == 1),
                        "score": 0.9 if i % 2 == 1 else 0.35,
                        "reasons": ["mock 通过"] if i % 2 == 1 else ["mock：外形不一致"],
                    }
                mock_results = auto
            chat_fn = None
            provider_info = {"ok": True, "source": "mock", "model": "mock",
                             "base": "", "reason": ""}
        elif not prov.get("ok"):
            return {
                "ok": True,
                "available": False,
                "reason": prov.get("reason") or "Vision 未配置",
                "provider": provider_info,
                "mode": "vision",
                "shots": [],
                "failed_shots": [],
                "summary": {
                    "verdict": "skip", "checked": 0, "headline": "Vision 未配置",
                    "disclaimer": "请在「文本模型」页填写 vision_base_url / vision_model / vision_api_key；"
                                  "或使用支持图像的多模态 llm_model。",
                },
                "csv": csvp,
            }
        else:
            def chat_fn(messages, _p=p, _prov=prov):
                return self._vision_chat(_prov, messages, params=_p)

        try:
            rep = consistency.check_episode_vision(
                ep, rows, meta, artifacts=art,
                chat_fn=chat_fn,
                shots_filter=shots_filter,
                kind=kind,
                mock_results=mock_results if (mock_results is not None or mock_flag) else None,
                max_shots=max_shots,
            )
        except Exception as e:
            return {"ok": False, "available": False,
                    "reason": "Vision 抽检异常：%s" % e,
                    "provider": provider_info,
                    "shots": [], "failed_shots": [],
                    "summary": {"verdict": "skip", "checked": 0}}

        rep["csv"] = csvp
        rep["provider"] = provider_info
        # 缓存最近一次 Vision 失败镜，便于 UI / retry 钩子
        try:
            with self.lock:
                self.last_vision_failed_shots = list(rep.get("failed_shots") or [])
                self.last_vision_report = {
                    "headline": (rep.get("summary") or {}).get("headline"),
                    "failed_shots": list(rep.get("failed_shots") or []),
                    "verdict": (rep.get("summary") or {}).get("verdict"),
                }
        except Exception:
            pass
        return rep

    def _vision_chat(self, prov, messages, params=None, timeout=120):
        """OpenAI 兼容多模态 chat.completions → 文本。"""
        base = _norm_api_base((prov or {}).get("base") or "")
        key = str((prov or {}).get("key") or "").strip()
        model = str((prov or {}).get("model") or "").strip()
        if not (base and key and model):
            raise WorkflowError("Vision 未配置完整（base/key/model）")
        body = {
            "model": model,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": 600,
            "stream": False,
        }
        req = urllib.request.Request(
            base + "/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + key,
                     "User-Agent": "drama-desktop/1.0"})
        try:
            with _urlopen_via_proxy_fallback(req, timeout=timeout, url=base) as r:
                raw = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode("utf-8", "replace")[:300]
            except Exception:
                pass
            raise WorkflowError("Vision HTTP %d：%s" % (e.code, detail or e.reason))
        except Exception as e:
            raise WorkflowError("Vision 调用失败：%s" % e)
        out = _parse_chat_text(raw)
        if not out:
            raise WorkflowError("Vision 返回空内容")
        return out

    def consistency_retry_failed(self, body=None):
        """把 Vision 未通过镜喂给 P1-2 retry_failed（默认 stage=zone2）。

        body.shots 优先；否则用最近一次 Vision 抽检的 failed_shots。
        """
        body = body or {}
        stage = str(body.get("stage") or "zone2").strip() or "zone2"
        shots = body.get("shots")
        if not shots:
            with self.lock:
                shots = list(getattr(self, "last_vision_failed_shots", None) or [])
        ids = []
        for x in (shots or []):
            try:
                ids.append(int(x))
            except Exception:
                continue
        # 去重保序
        seen = set()
        ids2 = []
        for i in ids:
            if i not in seen:
                seen.add(i)
                ids2.append(i)
        ids = ids2
        if not ids:
            raise WorkflowError(
                "没有可重试的 Vision 未通过镜。\n"
                "→ 先跑 Vision 抽检，或在请求里传 shots: [镜号,…]。")
        seeded = [{
            "stage": stage,
            "shot": i,
            "error": "vision_consistency_fail",
            "title": "Vision未通过（第 %d 镜）" % i,
        } for i in ids]
        with self.lock:
            self.last_failed_steps = seeded
        # 复用 P1-2
        return self.handle_run({
            "mode": "retry_failed",
            "stage": stage,
            "params": body.get("params") or {},
        })

    def nts_report(self, params=None):
        """⭐ 剧情结构体检（NTS）：情绪曲线 + 角色出场。

        学习竞品 StoryHub 的 `nts/emotion_curve`、`nts/character/relation_graph`。
        **纯只读**，不碰任何产物；没有任何情绪数据时返回 available=False
        并给出「怎么产生数据」的提示，界面照常显示。

        为什么在「生成画面之前」做：短剧的成败在情绪节奏，不在画面质量。
        等出完 20 张图才发现节奏是平的，返工成本是这里的几十倍。
        """
        p = params or self.settings
        csvp = self.csv_path(p)
        try:
            rows = storyboard.read_shots(csvp)
        except Exception as e:
            return {"ok": False, "available": False,
                    "reason": "读不到分镜表：%s" % e,
                    "emotion": {"ok": False, "points": [], "issues": [],
                                "summary": "暂无数据"},
                    "people": {"people": []}, "missing": []}
        emo = storyboard.emotion_diagnosis(rows)
        ppl = storyboard.people_index(rows)
        try:
            missing = storyboard.people_missing(rows, p.get("characters"))
        except Exception:
            missing = []
        return {"ok": True,
                "available": bool(emo.get("points")),
                "csv": csvp,
                "emotion": emo,
                "people": ppl,
                "missing": missing}

    def shots_payload(self, params=None):
        """分镜列表 + 每镜产物状态 + 旁挂元数据（给界面用）。"""
        params = params or self.settings
        csvp = self.csv_path(params)
        rows = storyboard.read_shots(csvp)
        meta = storyboard.read_meta(csvp)
        try:
            art = storyboard.scan_artifacts(self.episode_dir(params), rows)
        except Exception:
            art = {}
        out = []
        for i, r in enumerate(rows, 1):
            sid = r.get("_sid") or str(i)
            a = art.get(sid) or {}
            m = meta.get(sid) or {}
            # ⭐ 定妆照归一化成 list（磁盘上可能是 list / "a|b" 字符串 / 单文件名）
            #    界面按「一个角色一个槽」渲染，统一成数组省掉前端的形态判断。
            raw_ref = m.get("ref_image")
            if isinstance(raw_ref, (list, tuple)):
                refs = [str(x) for x in raw_ref if str(x or "").strip()]
            elif raw_ref:
                refs = [x.strip() for x in str(raw_ref).split("|") if x.strip()]
            else:
                refs = []
            out.append({
                "sid": sid, "index": i,
                "shot_no": r.get("镜号", str(i)),
                "prompt": r.get("画面提示词", ""),
                "dialogue": r.get("台词", ""),
                "seconds": (m.get("seconds") if m.get("seconds") is not None else r.get("时长", 4.0)),
                "camera": (m.get("camera") or r.get("运镜") or "推近"),
                # ⭐ 剧情结构（NTS）：情绪强度 + 本镜关键人物。
                #    由拆镜节点写进 shots_meta.json，read_shots 已合并进行里。
                "emotion": r.get("emotion"),
                "people": r.get("people") or [],
                "gen_mode": (m.get("gen_mode")
                            or (self.settings or {}).get("default_gen_mode")
                            or (self.settings or {}).get("shot_default_gen_mode")
                            or "t2i"),
                "engine": m.get("engine") or "",
                # Phase C：镜级直连覆盖（空=用全局）
                "img_aspect": m.get("img_aspect") or "",
                "img_direct_size": m.get("img_direct_size") or "",
                "img_api_model": m.get("img_api_model") or "",
                # Phase-1 镜级一致性覆盖
                "seed": m.get("seed"),
                "img_cfg": m.get("img_cfg"),
                "i2i_denoise": m.get("i2i_denoise"),
                "negative_prompt": m.get("negative_prompt") or "",
                # Phase-2 可选镜级
                "cn_type": m.get("cn_type") or "",
                "cn_weight": m.get("cn_weight"),
                "cn_end": m.get("cn_end"),
                "vid_duration": m.get("vid_duration"),
                "motion_strength": m.get("motion_strength"),
                "ref_image": refs,
                "ref_scene": m.get("ref_scene") or "",
                "ref_video": m.get("ref_video") or "",
                # 对标小云雀/即梦：镜级妆造套装（·时空）
                "look_era": m.get("look_era") or "",
                # P1-1：资产批准态（批量 zone2/i2v 门闸）
                "asset_status": m.get("asset_status") or "",
                # ⭐⭐ 状态以**磁盘实际产物**为准，元数据只作补充。
                #    ── 实测踩到（「生图显示全部完成、但看不到图片」）──────
                #    shots_meta.json 里 `status` 一旦写成 "empty"（拆镜时就是这样），
                #    下面这个 `or` 就**永远**短路到 "empty" ——
                #    即使 `scan_artifacts` 明明扫到了 镜001.png、has_image=True。
                #    结果：图片在磁盘上、artifact.image 也有路径，
                #    但界面按 status 渲染 ⇒ 分镜卡显示「未生成」、
                #    预览区一张都不显示。用户以为「跑了但没出图」。
                #    修法：有图就是 done；只有没有产物时才参考元数据里的状态。
                "status": ("done" if a.get("has_image") or a.get("has_video")
                           else (m.get("status") or "empty")),
                "artifact": {
                    "image": a.get("image"), "video": a.get("video"),
                    "voice": a.get("voice"), "versions": a.get("versions") or [],
                    "has_image": bool(a.get("has_image")),
                    "has_video": bool(a.get("has_video")),
                    "has_voice": bool(a.get("has_voice")),
                },
                "prompt_short": storyboard.prompt_too_short(r.get("画面提示词", "")),
            })
        short = [s for s in out if s.get("prompt_short")]
        return {"ok": True, "csv": csvp, "episode_dir": self.episode_dir(params),
                "count": len(out), "shots": out,
                "short_prompts": [{"sid": s["sid"], "len": len(str(s.get("prompt") or "")),
                                   "prompt": str(s.get("prompt") or "")[:40]} for s in short],
                "meta_orphan_hint": None}

    def save_shots(self, body):
        """保存分镜列表（整表覆盖写）。顺带更新旁挂元数据。"""
        params = dict(self.settings)
        params.update((body or {}).get("params") or {})
        csvp = self.csv_path(params)
        rows = (body or {}).get("shots")
        if not isinstance(rows, list):
            raise WorkflowError("shots 必须是数组")
        clean = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            clean.append({
                "镜号": r.get("shot_no") or r.get("镜号") or "",
                "画面提示词": r.get("prompt") or r.get("画面提示词") or "",
                "台词": r.get("dialogue") or r.get("台词") or "",
                "时长": r.get("seconds") if r.get("seconds") is not None else r.get("时长"),
                "运镜": r.get("camera") or r.get("运镜") or "推近",
            })
        res = storyboard.write_shots(csvp, clean, backup=True)

        # 旁挂元数据：按**位置号**存「生成方式 / 参考素材 / 状态 / 情绪 / 人物」
        # ⭐ 为什么键是位置号而不是前端传来的 sid：
        #    read_shots 的 _renumber 把 _sid 定成位置号（镜号会被重排成 1..N）。
        #    若这里用前端 sid 当键，一旦镜序变化（删镜/重排）两边就对不上，
        #    meta 静默失联 —— 定妆照/生成方式/情绪全部读不出来（实测踩到）。
        #    整表覆盖写之后，位置本身就是权威标识。
        meta = storyboard.read_meta(csvp)
        new_meta = {}
        for i, r in enumerate(rows, 1):
            if not isinstance(r, dict):
                continue
            sid = str(i)
            old_sid = str(r.get("sid") or "")
            keep = {}
            sent_any = False
            for k in ("gen_mode", "engine", "ref_image", "ref_scene",
                      "ref_video", "status", "emotion", "people",
                      "look_era",
                      "asset_status",
                      # Phase C：镜级直连覆盖（仅 meta，不动 CSV 五列）
                      "img_aspect", "img_direct_size", "img_api_model",
                      # Phase-1 镜级一致性
                      "seed", "img_cfg", "i2i_denoise", "negative_prompt",
                      # Phase-2 可选镜级
                      "cn_type", "cn_weight", "cn_end",
                      "vid_duration", "motion_strength"):
                if k not in r:
                    continue
                sent_any = True
                # ⭐ 显式清空（"" / [] / None）= 删除该键，不要回退旧值 ——
                #    否则用户删掉多张定妆照后保存，旧值又被写回来（删不掉）。
                if r[k] in (None, "", []):
                    # asset_status 例外：空串不能当「清除批准」。
                    # persistShots 总会带上 asset_status: s.asset_status || ''，
                    # 若界面仍是 0/9 或闭包是旧 shots，一次保存就会把
                    # approve_all_assets 刚写入的 approved 抹掉，门闸永远过不了。
                    # 要清除请显式写 unapproved / pending / cleared。
                    if k == "asset_status":
                        prev = meta.get(sid) or (meta.get(old_sid) if old_sid else None) or {}
                        prev_st = (prev or {}).get("asset_status") if isinstance(prev, dict) else None
                        if prev_st and str(prev_st).strip().lower() not in (
                            "unapproved", "pending", "cleared", "none", "no", "0", "false",
                        ):
                            keep[k] = prev_st
                    continue
                # ⭐ 定妆照磁盘上统一存 list（界面传 "a|b|c" 字符串）
                if k == "ref_image":
                    v = r[k]
                    if isinstance(v, (list, tuple)):
                        names = [str(x).strip() for x in v if str(x or "").strip()]
                    else:
                        names = [x.strip() for x in str(v).split("|") if x.strip()]
                    if names:
                        keep[k] = names
                    continue
                keep[k] = r[k]
            # 只有「前端完全没提这些字段」时才回退到旧值（向后兼容旧前端）
            # ⭐ 旧键（前端 sid）也要试 —— 历史 meta 是按旧规则写的，
            #    不回退会把这些字段丢掉。
            if not sent_any:
                prev = meta.get(sid) or (meta.get(old_sid) if old_sid else None)
                if isinstance(prev, dict):
                    keep = prev
            if keep:
                new_meta[sid] = keep
        if new_meta:
            storyboard.write_meta(csvp, new_meta)
        shorts = storyboard.short_prompt_report(
            [{"画面提示词": c.get("画面提示词"), "镜号": c.get("镜号"), "_sid": str(i)}
             for i, c in enumerate(clean, 1)])
        return {"ok": True, "count": res["count"], "backup": res["backup"],
                "csv": csvp, "short_prompts": shorts,
                "warn": ("有 %d 镜画面提示词过短，出图前请补全" % len(shorts)) if shorts else ""}


    def promote_shot_take(self, body=None):
        """定点重拍：把某版本提升为正式产物（旧正式版归档 _vN）。"""
        body = body or {}
        params = dict(self.settings)
        params.update(body.get("params") or {})
        ep = self.episode_dir(params)
        shot = int(body.get("shot") or body.get("index") or 0)
        if shot <= 0:
            raise WorkflowError("shot 必须是正整数镜号")
        kind = str(body.get("kind") or "image").strip().lower() or "image"
        if kind not in ("image", "video"):
            raise WorkflowError("kind 仅支持 image|video")
        ver = str(body.get("file") or body.get("version_file") or "").strip()
        if not ver:
            raise WorkflowError("缺少 version file")
        res = benchmark_helpers.promote_take(ep, shot, ver, kind=kind)
        res["episode_dir"] = ep
        res["shot"] = shot
        res["kind"] = kind
        return res

    def reconcile_shots_ssot(self, body=None):
        """CSV 为 SSOT：修剪 meta 孤儿、复位 generating、同步 settings.shots。

        不删磁盘 shots/ 孤儿文件（只报告）；不开机仙宫云。
        """
        body = body or {}
        params = dict(self.settings)
        params.update(body.get("params") or {})
        csvp = self.csv_path(params)
        rep = storyboard.reconcile_episode_ssot(csvp)
        try:
            n = int(rep.get("csv_shots") or 0)
        except (TypeError, ValueError):
            n = 0
        synced = False
        if n > 0:
            try:
                cur = int(self.settings.get("shots") or 0)
            except (TypeError, ValueError):
                cur = 0
            if cur != n:
                self.save_settings({"shots": n})
                synced = True
                rep = dict(rep)
                rep["shots_setting_sync"] = {"was": cur, "now": n}
                rep["shots_setting_synced"] = True
        rep["ok"] = True
        rep["episode_dir"] = self.episode_dir(params)
        rep["csv"] = csvp
        if not synced and "shots_setting_synced" not in rep:
            rep["shots_setting_synced"] = False
        return rep

    def export_episode_pack(self, body=None):
        """按镜号整理导出包（对标剪映衔接）。"""
        body = body or {}
        params = dict(self.settings)
        params.update(body.get("params") or {})
        # 导出前对齐 SSOT：修剪 meta 孤儿；导出本身只打 CSV 镜号
        try:
            csvp = self.csv_path(params)
            rec = storyboard.reconcile_episode_ssot(csvp)
            if rec.get("shots_setting_sync") is None and rec.get("csv_shots"):
                try:
                    cur = int(self.settings.get("shots") or 0)
                except (TypeError, ValueError):
                    cur = 0
                if cur and cur != int(rec["csv_shots"]):
                    self.save_settings({"shots": int(rec["csv_shots"])})
                    rec = dict(rec)
                    rec["shots_setting_synced"] = True
        except Exception as e:
            rec = {"ok": False, "error": str(e)}
        ep = self.episode_dir(params)
        payload = self.shots_payload(params)
        shots = payload.get("shots") or []
        dest = str(body.get("dest") or "").strip() or None
        out = benchmark_helpers.export_episode_pack(ep, shots, dest_zip=dest)
        if isinstance(out, dict):
            out["reconcile"] = rec
            try:
                out["short_prompts"] = storyboard.short_prompt_report(
                    storyboard.read_shots(self.csv_path(params)))
            except Exception:
                pass
        return out

    def assets_impact(self, body=None):
        """资产影响面：哪些镜引用了当前角色/场景设定（改定妆后提示重出）。"""
        body = body or {}
        params = dict(self.settings)
        params.update(body.get("params") or {})
        chars = body.get("characters")
        scenes = body.get("scenes")
        if chars is None:
            chars = params.get("characters") or self.settings.get("characters") or ""
        if scenes is None:
            scenes = params.get("scenes") or self.settings.get("scenes") or ""
        payload = self.shots_payload(params)
        shots = payload.get("shots") or []
        # 合并 meta.scene
        csvp = self.csv_path(params)
        meta = storyboard.read_meta(csvp)
        enriched = []
        for i, s in enumerate(shots, 1):
            m = meta.get(str(i)) or {}
            row = dict(s)
            if m.get("scene") and not row.get("scene"):
                row["scene"] = m.get("scene")
            enriched.append(row)
        impact = benchmark_helpers.compute_asset_impact(str(chars or ""), str(scenes or ""), enriched)
        impact["ok"] = True
        impact["episode_dir"] = self.episode_dir(params)
        return impact

    def inject_looks_into_shots(self, body=None):
        """按镜级 look_era 把妆造描述注入提示词并落盘（出图前可调用）。"""
        body = body or {}
        params = dict(self.settings)
        params.update(body.get("params") or {})
        chars = str(params.get("characters") or self.settings.get("characters") or "")
        payload = self.shots_payload(params)
        shots = payload.get("shots") or []
        changed = 0
        for s in shots:
            era = str(s.get("look_era") or "").strip()
            if not era:
                continue
            desc = benchmark_helpers.resolve_look_desc(chars, s.get("people") or [], era)
            if not desc:
                continue
            newp = benchmark_helpers.inject_look_into_prompt(s.get("prompt") or "", desc, era)
            if newp != (s.get("prompt") or ""):
                s["prompt"] = newp
                changed += 1
        if changed:
            self.save_shots({"params": params, "shots": shots})
        return {"ok": True, "changed": changed, "count": len(shots)}

    def apply_look_for_shot(self, params, shot):
        """单镜出图前：若有 look_era，注入妆造描述到该镜提示词并落盘。"""
        try:
            si = int(shot)
        except (TypeError, ValueError):
            return False
        if si <= 0:
            return False
        csvp = self.csv_path(params)
        rows = storyboard.read_shots(csvp)
        if si > len(rows):
            return False
        meta = storyboard.read_meta(csvp)
        m = meta.get(str(si)) or {}
        era = str(m.get("look_era") or "").strip()
        if not era:
            return False
        chars = str(params.get("characters") or self.settings.get("characters") or "")
        people = m.get("people") or rows[si - 1].get("people") or []
        desc = benchmark_helpers.resolve_look_desc(chars, people, era)
        if not desc:
            return False
        old = str(rows[si - 1].get("画面提示词") or "")
        newp = benchmark_helpers.inject_look_into_prompt(old, desc, era)
        if newp == old:
            return False
        rows[si - 1]["画面提示词"] = newp
        storyboard.write_shots(csvp, rows, backup=False)
        try:
            self._log("镜 %d 已注入妆造「%s」" % (si, era), "info")
        except Exception:
            pass
        return True

    def apply_continuity_motion(self, params, shot):
        """i2v：把上一镜画面提示词收成动作过渡附加词，写入本镜提示词（幂等）。"""
        try:
            si = int(shot)
        except (TypeError, ValueError):
            return False
        if si <= 1:
            return False
        csvp = self.csv_path(params)
        rows = storyboard.read_shots(csvp)
        if si > len(rows):
            return False
        prev = str(rows[si - 2].get("画面提示词") or "")
        cur = str(rows[si - 1].get("画面提示词") or "")
        addon = benchmark_helpers.build_continuity_motion_addon(prev, cur)
        if not addon:
            return False
        if "承接上一镜尾态" in cur:
            return False
        newp = (cur.rstrip("。.;；") + "。" + addon) if cur else addon
        rows[si - 1]["画面提示词"] = newp
        storyboard.write_shots(csvp, rows, backup=False)
        try:
            self._log("镜 %d 已附加镜间连贯动作词" % si, "info")
        except Exception:
            pass
        return True


    def approve_all_assets(self, body=None):
        """一键将本集全部分镜 asset_status 标为 approved（先备份 shots_meta）。

        门闸仍保留；仅方便测试/批量 zone2 前解锁。status 默认 approved。
        """
        body = body or {}
        params = dict(self.settings)
        params.update(body.get("params") or {})
        csvp = self.csv_path(params)
        status = str(body.get("status") or "approved").strip().lower() or "approved"
        rows = storyboard.read_shots(csvp) or []
        meta = storyboard.read_meta(csvp) or {}
        bak = None
        try:
            bak = storyboard.backup_meta(csvp)
        except Exception:
            bak = None
        new_meta = dict(meta) if isinstance(meta, dict) else {}
        n = max(len(rows), len([k for k in new_meta.keys() if str(k).isdigit()]), 0)
        # 以 CSV 行数为准；若仅有 meta 也覆盖其数字键
        if not n and new_meta:
            try:
                n = max(int(k) for k in new_meta.keys() if str(k).isdigit())
            except ValueError:
                n = 0
        if not n and rows:
            n = len(rows)
        if not n:
            # 仍允许空表返回 ok
            return {"ok": True, "count": 0, "approved": 0, "backup": bak,
                    "csv": csvp, "meta": storyboard.meta_path(csvp)}
        for i in range(1, n + 1):
            sid = str(i)
            slot = dict(new_meta.get(sid) or {})
            slot["asset_status"] = status
            new_meta[sid] = slot
        storyboard.write_meta(csvp, new_meta, backup=False)
        return {
            "ok": True,
            "count": n,
            "approved": n,
            "backup": bak,
            "csv": csvp,
            "meta": storyboard.meta_path(csvp),
        }

    def apply_shot_globals(self, body):
        """把全局出图参数写入每镜 shots_meta（一键应用）；时长可同步写 CSV；运镜不在此写入。

        body:
          mode: "all" | "unset_only"
          values: 可选覆盖；缺省从当前 settings + body.params 取
            gen_mode / img_aspect / img_direct_size / img_api_model
            seed (← img_seed) / img_cfg / i2i_denoise
            seconds (← default_seconds)；运镜不在此写入（仅镜卡/CSV 单镜）
        返回 {ok, mode, updated, total, fields, backup, csv_updated}。
        """
        body = body or {}
        mode = str(body.get("mode") or "all").strip().lower()
        if mode not in ("all", "unset_only"):
            raise WorkflowError("mode 必须是 all 或 unset_only")
        params = dict(self.settings)
        params.update(body.get("params") or {})
        if params.get("shot_default_gen_mode") and not params.get("default_gen_mode"):
            params["default_gen_mode"] = params.get("shot_default_gen_mode")
        if params.get("default_gen_mode"):
            params["shot_default_gen_mode"] = params.get("default_gen_mode")
        csvp = self.csv_path(params)
        if not csvp or not os.path.isfile(csvp):
            raise WorkflowError("还没有分镜表，请先拆镜")
        vals_in = body.get("values") if isinstance(body.get("values"), dict) else {}

        def _pick(key, *alts):
            if key in vals_in:
                return vals_in.get(key)
            for a in alts:
                if a in vals_in:
                    return vals_in.get(a)
            return None

        gm = _pick("gen_mode")
        if gm is None or str(gm).strip() == "":
            gm = params.get("default_gen_mode") or params.get("shot_default_gen_mode") or "t2i"
        gm = str(gm).strip().lower() or "t2i"
        aspect = str((_pick("img_aspect") if _pick("img_aspect") is not None else (params.get("img_aspect") or "")) or "").strip()
        dsize = str((_pick("img_direct_size") if _pick("img_direct_size") is not None else (params.get("img_direct_size") or "")) or "").strip()
        model = str((_pick("img_api_model") if _pick("img_api_model") is not None else (params.get("img_api_model") or "")) or "").strip()
        seed_raw = _pick("seed", "img_seed")
        if seed_raw is None:
            seed_raw = params.get("img_seed")
        cfg_raw = _pick("img_cfg")
        if cfg_raw is None:
            cfg_raw = params.get("img_cfg")
        den_raw = _pick("i2i_denoise")
        if den_raw is None:
            den_raw = params.get("i2i_denoise")
        steps_raw = _pick("img_steps")
        if steps_raw is None:
            steps_raw = params.get("img_steps")
        samp_raw = _pick("img_sampler")
        if samp_raw is None:
            samp_raw = params.get("img_sampler")
        # 运镜仅在每镜设置；「应用到全部」不再写 camera / CSV「运镜」
        sec_raw = _pick("seconds", "default_seconds")
        if sec_raw is None:
            sec_raw = params.get("default_seconds")

        def _num_or_none(v):
            if v is None or v == "" or (isinstance(v, str) and not str(v).strip()):
                return None
            try:
                n = float(v)
                if abs(n - int(n)) < 1e-9:
                    return int(n)
                return n
            except (TypeError, ValueError):
                return None

        seed_v = _num_or_none(seed_raw)
        cfg_v = _num_or_none(cfg_raw)
        den_v = _num_or_none(den_raw)
        steps_v = _num_or_none(steps_raw)
        samp_v = str(samp_raw or "").strip() or None
        # 面板旧显示名 → Comfy ID
        _samp_alias = {
            "Euler": "euler", "Euler a": "euler_ancestral",
            "DPM++ 2M": "dpmpp_2m", "DPM++ 2M Karras": "dpmpp_2m_sde",
            "DPM++ SDE": "dpmpp_sde", "DDIM": "ddim", "UniPC": "uni_pc",
        }
        if samp_v in _samp_alias:
            samp_v = _samp_alias[samp_v]
        sec_v = _num_or_none(sec_raw)
        if sec_v is None:
            sec_v = 4

        meta = storyboard.read_meta(csvp) or {}
        if not isinstance(meta, dict):
            meta = {}
        rows = storyboard.read_shots(csvp) or []
        total = len(rows)
        if total <= 0:
            raise WorkflowError("分镜表为空")

        def _unset(slot, key):
            if not isinstance(slot, dict):
                return True
            if key not in slot:
                return True
            v = slot.get(key)
            if v is None or v == "" or v == []:
                return True
            return False

        def _csv_sec_unset(row):
            try:
                n = float((row or {}).get("时长") or 0)
            except (TypeError, ValueError):
                return True
            return n <= 0 or abs(n - 4.0) < 1e-6

        updated = 0
        csv_touched = 0
        fields_touched = set()
        new_meta = dict(meta)
        new_rows = []
        for i, row in enumerate(rows, 1):
            sid = str(i)
            slot = dict(new_meta.get(sid) or {})
            changed = False
            row2 = dict(row or {})

            def _set(key, value):
                nonlocal changed
                if mode == "unset_only" and not _unset(slot, key):
                    return
                if value is None or value == "":
                    if key in slot:
                        del slot[key]
                        changed = True
                        fields_touched.add(key)
                    return
                if slot.get(key) != value:
                    slot[key] = value
                    changed = True
                    fields_touched.add(key)

            _set("gen_mode", gm)
            _set("img_aspect", aspect)
            _set("img_direct_size", dsize)
            _set("img_api_model", model)
            if seed_v is None:
                if mode == "all" or _unset(slot, "seed"):
                    if "seed" in slot:
                        del slot["seed"]; changed = True; fields_touched.add("seed")
            else:
                _set("seed", seed_v)
            if cfg_v is None:
                if mode == "all" or _unset(slot, "img_cfg"):
                    if "img_cfg" in slot:
                        del slot["img_cfg"]; changed = True; fields_touched.add("img_cfg")
            else:
                _set("img_cfg", cfg_v)
            if den_v is None:
                if mode == "all" or _unset(slot, "i2i_denoise"):
                    if "i2i_denoise" in slot:
                        del slot["i2i_denoise"]; changed = True; fields_touched.add("i2i_denoise")
            else:
                _set("i2i_denoise", den_v)
            if steps_v is None:
                if mode == "all" or _unset(slot, "img_steps"):
                    if "img_steps" in slot:
                        del slot["img_steps"]; changed = True; fields_touched.add("img_steps")
            else:
                _set("img_steps", steps_v)
            if not samp_v:
                if mode == "all" or _unset(slot, "img_sampler"):
                    if "img_sampler" in slot:
                        del slot["img_sampler"]; changed = True; fields_touched.add("img_sampler")
            else:
                _set("img_sampler", samp_v)

            apply_sec = (mode == "all") or (_csv_sec_unset(row2) and _unset(slot, "seconds"))
            if apply_sec:
                try:
                    cur = float(row2.get("时长") or 0)
                except (TypeError, ValueError):
                    cur = None
                if cur != float(sec_v):
                    row2["时长"] = sec_v
                    csv_touched += 1
                if slot.get("seconds") != sec_v:
                    slot["seconds"] = sec_v
                    changed = True
                fields_touched.add("seconds")

            new_rows.append(row2)
            if changed:
                if slot:
                    new_meta[sid] = slot
                elif sid in new_meta:
                    del new_meta[sid]
                updated += 1

        bak = None
        meta_path = os.path.join(os.path.dirname(csvp), storyboard.META_NAME)
        if os.path.isfile(meta_path):
            bak = meta_path + ".bak-apply-globals-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            try:
                shutil.copy2(meta_path, bak)
            except OSError:
                bak = None
        try:
            storyboard.write_shots(csvp, new_rows, backup=True)
        except Exception as e:
            raise WorkflowError("写分镜表运镜/时长失败：%s" % e)
        storyboard.write_meta(csvp, new_meta)
        try:
            self.settings["default_seconds"] = sec_v
            self.settings["default_gen_mode"] = gm
            self.settings["shot_default_gen_mode"] = gm
        except Exception:
            pass
        return {
            "ok": True,
            "mode": mode,
            "updated": updated,
            "total": total,
            "fields": sorted(fields_touched),
            "backup": bak,
            "csv": csvp,
            "csv_updated": csv_touched,
            "values": {
                "gen_mode": gm,
                "img_aspect": aspect,
                "img_direct_size": dsize,
                "img_api_model": model,
                "seed": seed_v,
                "img_cfg": cfg_v,
                "img_steps": steps_v,
                "img_sampler": samp_v,
                "i2i_denoise": den_v,
                "seconds": sec_v,
            },
        }


    def current_values(self):
        """{role_key: 工作流里现在的值}。"""
        out = {}
        try:
            # ⭐ fast 版：首屏不该为「连不上」等 15 秒（4 次重试）
            oi = self.object_info_fast()
            doc, _ = self.workflow()
            roles = wfcore.resolve_roles(doc, object_info=oi)
            for key, r in roles.items():
                node = doc.by_id.get(r["node_id"])
                if not node:
                    continue
                val = wfcore.read_widget(node, r["widget"], oi)
                if val is not wfcore.MISSING:
                    out[key] = val
        except Exception:
            pass
        return out

    def missing_roles(self):
        """工作流里找不到的控件 —— 必须让界面知道，不能静默。

        最危险的是「出图/静转动 本地⇄云端」两个开关：找不到就意味着用户
        在界面上的选择根本不会写进工作流，而工作流默认走云端 → 真花钱。

        注意：optional/inject（如 ControlNet）走 settings_driven_roles，
        不进本列表 —— 它们由 apply_consistency_params 旁路注入，不是危急缺控件。
        """
        try:
            doc, _ = self.workflow()
            rep = {}
            wfcore.resolve_roles(doc, report=rep, object_info=self.object_info_fast())
            return [{"key": k, "label": lbl,
                     "type": (m or {}).get("type"),
                     "want": (m or {}).get("title_any") or (m or {}).get("title_contains")}
                    for k, lbl, m in rep.get("missing", [])]
        except Exception:
            return []

    def settings_driven_roles(self):
        """由「一致性参数」旁路注入的控件（工作流可无对应节点）。

        界面用非吓人状态展示：「由一致性参数注入」—— 改 MediaPage 一处，
        下次 build_prompt（本地/云端同一路径）会打进全部匹配节点。
        """
        try:
            doc, _ = self.workflow()
            rep = {}
            wfcore.resolve_roles(doc, report=rep, object_info=self.object_info_fast())
            out = []
            for item in rep.get("settings_driven", []) or []:
                # (key, label, match, inject)
                k = item[0] if len(item) > 0 else ""
                lbl = item[1] if len(item) > 1 else k
                m = item[2] if len(item) > 2 else {}
                inj = item[3] if len(item) > 3 else "consistency"
                out.append({
                    "key": k, "label": lbl,
                    "type": (m or {}).get("type"),
                    "inject": inj,
                    "status": "由一致性参数注入",
                })
            return out
        except Exception:
            return []

    # -- 任务调度 ------------------------------------------------------
    def busy(self):
        """是否有任务在跑。

        ⚠️ 必须同时看 `_active`：分步/全流程走 `_drive` 线程，`self.job`
           在整条流程里都是 None，只看 job 会让互斥在整条流程里失效。
        """
        if self._active:
            return True
        return self.job is not None and \
            self.job.snapshot()["state"] in ("starting", "running")

    def current_step(self):
        with self.lock:
            if self.job_plan:
                return self.job_plan[0]
            return None

    def _collapse_i2v_batch(self, plan, params):
        """把 ≥2 个 (i2v, 镜号) 步骤折叠成一个 (i2v, "batch") —— 走 /v2/video_batch。

        条件：视频通道 = minimax_h3 且配了本地/隧道端点，且未显式关闭
        （settings.i2v_batch_enable=0 关闭）。折叠后 12 镜一次显存交接，
        GPU 镜间零等待 —— 这是「一集 1 小时」目标的最大杠杆。
        """
        try:
            if str((params or {}).get("i2v_batch_enable") or "1").strip().lower() in ("0", "false", "off", "no"):
                return plan
            if str((minimax_h3.cfg(params or {})).get("local_endpoint") or "").strip() == "":
                return plan
            idx = [i for i, (k, s) in enumerate(plan)
                   if k == "i2v" and isinstance(s, int)]
            if len(idx) < 2:
                return plan
            first, last = idx[0], idx[-1]
            n = len(idx)
            new_plan = list(plan[:first]) + [("i2v", "batch")] + list(plan[last + 1:])
            with self.lock:
                self.pipeline_log.append({
                    "level": "info",
                    "text": "i2v 批量折叠：%d 镜合并为一次云机批量任务（/v2/video_batch）" % n,
                })
            return new_plan
        except Exception:
            return plan

    def start_plan(self, plan, mode, params):
        """plan = [(stage_key, shot_index or None), ...]

        ⚠️ 「检查 + 置位」必须在**同一把锁**里完成：`_handle_run` 开头那次
           `busy()` 检查到 `start_plan` 之间隔着参数校验、门闸、网络请求，
           两个请求可以同时通过检查再各起一个线程。互斥的最终裁决在这里。
        """
        plan = self._collapse_i2v_batch(plan, params)
        with self.lock:
            if self._active or (self.job is not None and
                                self.job.snapshot()["state"] in
                                ("starting", "running")):
                raise WorkflowError("已有任务在跑，请先等它结束或点「停止」")
            self._active = True
            self.job_plan = list(plan)
            self.job_plan_total = len(plan)
            self.job_shots_total = sum(
                1 for k, _s in plan if (STAGE_BY_KEY.get(k) or {}).get("loop"))
            self.job_mode = mode
            # 前端 collect() 若缺/空了官方通道密钥，不能覆盖 settings 里已有的 Key，
            # 否则 img_channel() 会把用户选的 doubao/即梦/Liblib/direct 回落到 Comfy。
            merged = dict(self.settings or {})
            incoming = dict(params or {})
            _keep_if_blank = (
                "doubao_api_key", "doubao_base_url", "doubao_img_model",
                "img_api_key", "img_api_base", "img_api_model",
                "jimeng_access_key", "jimeng_secret_key",
                "liblib_access_key", "liblib_secret_key",
                "api_key", "api_token", "llm_api_key", "vid_api_key",
            )
            for _k, _v in incoming.items():
                if _k in _keep_if_blank and _v in (None, "") and merged.get(_k):
                    continue
                merged[_k] = _v
            self.job_params = merged
            self.job_errors = []
            self.job_step_results = []
            self.pipeline_state = "running"
            self.pipeline_log = []
            self.job = None
        t = threading.Thread(target=self._drive, daemon=True)
        t.start()
        return True

    def _drive(self):
        """串行执行 plan 里的每一步。

        P1-2 强化隔离：
        - 带镜号的步骤（zone2/i2v 等）失败时**继续后续镜**，不整单中止；
        - 无镜号的阶段失败仍中止（区一/合成等全局步）；
        - 逐步写入 job_step_results；结束后刷新 last_failed_steps，
          供 mode=retry_failed 一键只重试失败镜（成功镜不动、不重计费）。
        """
        try:
            while True:
                with self.lock:
                    if not self.job_plan:
                        break
                    stage_key, shot = self.job_plan[0]
                stage = STAGE_BY_KEY.get(stage_key)
                if stage is None:
                    with self.lock:
                        self.job_plan.pop(0)
                    continue
                title = stage["name"] + ("（第 %d 镜）" % shot if shot else "")
                with self.lock:
                    self.pipeline_log.append({"level": "info", "text": "→ %s" % title})
                try:
                    self._run_stage(stage, shot, title)
                except StageStopped:
                    with self.lock:
                        self.pipeline_state = "stopped"
                        self.pipeline_log.append({"level": "warn",
                                                  "text": "⏹ 已停止"})
                    return
                except Exception as e:
                    with self.lock:
                        self.job_errors.append("%s：%s" % (title, e))
                        self.pipeline_log.append({"level": "error",
                                                  "text": "✗ %s：%s" % (title, e)})
                        self.job_step_results.append({
                            "stage": stage_key,
                            "shot": shot,
                            "status": "error",
                            "error": str(e),
                            "title": title,
                        })
                        if self.job_plan:
                            self.job_plan.pop(0)
                    # 镜级失败：继续；全局阶段失败：中止
                    if shot is None:
                        break
                    continue
                with self.lock:
                    self.job_step_results.append({
                        "stage": stage_key,
                        "shot": shot,
                        "status": "ok",
                        "error": "",
                        "title": title,
                    })
                    if self.job_plan:
                        self.job_plan.pop(0)
            with self.lock:
                failed = [r for r in self.job_step_results
                          if r.get("status") == "error"]
                self.last_failed_steps = [{
                    "stage": r.get("stage"),
                    "shot": r.get("shot"),
                    "error": r.get("error") or "",
                    "title": r.get("title") or "",
                } for r in failed]
                n_fail = len(failed)
                # ⚠️ 用户点过「停止」时不要把状态改回 done/error：
                #    _handle_stop 已经把 pipeline_state 置成 stopped，
                #    这里覆盖会让界面显示「全部完成」，而实际是中断的。
                if self.pipeline_state != "stopped":
                    self.pipeline_state = "error" if n_fail else "done"
                if n_fail:
                    self.pipeline_log.append({
                        "level": "error",
                        "text": "完成（%d 步失败，可一键只重试失败镜）" % n_fail,
                    })
                else:
                    self.pipeline_log.append({"level": "ok", "text": "全部完成"})
        except Exception:
            with self.lock:
                self.pipeline_state = "error"
                self.pipeline_log.append({"level": "error",
                                          "text": traceback.format_exc()[-800:]})
        finally:
            # ⚠️ 互斥标志**必须**在这里清：无论正常跑完、异常、还是被
            #    StageStopped 提前 return，都得放开，否则一次崩溃会把
            #    整个应用锁死成「已有任务在跑」。
            with self.lock:
                self._active = False

    # -- 阶段解耦：把 csv_path 从「连到区一节点」改成字面量 ----------------
    def local_image_res(self):
        """本地出图节点（ResolutionSelector）的原始参数，原样下发给界面。

        ⭐ 为什么必须下发：前端要显示「预计输出多少像素」，就必须和节点
        用**同一个公式**。节点的算法是 `total = megapixels × 1024²`
        （不是 10⁶）+ `round(x / multiple) × multiple` —— 前端曾经按
        `sqrt(mp × 10⁶ × 9/16)` 硬算，显示 1064×1888，而实际出的是
        1088×1928。**界面显示错的尺寸 = 界面在骗人**，所以比例和 multiple
        也一起下发，而不是前端写死 9:16 / 8。
        """
        try:
            oi = self.object_info_fast()
            doc, _ = self.workflow()
            node = doc.find(ntype="ResolutionSelector", required=True)
            out = {}
            for k in ("aspect_ratio", "megapixels", "multiple"):
                v = wfcore.read_widget(node, k, oi)
                if v is not wfcore.MISSING:
                    out[k] = v
            return out
        except Exception:
            return {}

    #: 视频模型文件名特征 —— 出现在「生图模型」下拉里就是坑
    VIDEO_CKPT_HINTS = ("ltxv", "ltx-", "wan", "hunyuan", "svd", "minimax",
                        "cosmos", "mochi", "animatediff")
    #: 已知的生图模型风格标注（前缀匹配，命中就给推荐标记）
    CKPT_NOTES = (
        ("animagine", "SDXL · 动漫（二次元/赛璐璐）"),
        ("pony", "SDXL · 动漫"),
        ("illustrious", "SDXL · 动漫"),
        ("noob", "SDXL · 动漫"),
        ("sd_xl", "SDXL · 通用"),
        ("dreamshaper", "SDXL/SD1.5 · 通用"),
        # ⭐ 写实模型：民国/谍战/悬疑这类**真人质感**题材必须用它。
        #    animagine 这类动漫模型画「雨夜青砖巷、旧花轿、旗袍马褂」时，
        #    会退化成装饰性色块（实测：一张门框 + 一根发光柱子）。
        ("juggernaut", "SDXL · 写实/电影感（真人题材推荐）"),
        ("realvis", "SDXL · 写实"),
        ("epicrealism", "SDXL · 写实"),
        ("anything", "SD1.5 · 二次元插画"),
        ("counterfeit", "SD1.5 · 二次元"),
        ("meinamix", "SD1.5 · 二次元"),
    )

    def _ckpt_options(self, names):
        """把 checkpoint 列表整理成 [{value, label, kind}] 供界面渲染。

        kind: `image`（可出图）/ `video`（视频模型，生图下拉里应隐藏）。
        **不做静默丢弃** —— 返回全部项并标 kind，由前端决定怎么显示；
        这样「用户明确知道有哪些模型」和「别让他选错」两件事都成立。
        """
        out = []
        for n in (names or []):
            low = str(n).lower()
            is_video = any(h in low for h in self.VIDEO_CKPT_HINTS)
            note = ""
            if not is_video:
                for pre, txt in self.CKPT_NOTES:
                    if pre in low:
                        note = txt
                        break
            out.append({
                "value": n,
                "label": ("%s ｜ %s" % (n, note)) if note else
                         ("%s ｜ ⚠ 视频模型（不能出图）" % n if is_video else n),
                "kind": "video" if is_video else "image",
            })
        return out

    def detach_zone1_dependency(self, prompt, params):
        """把 prompt 里所有 `csv_path` 的**连线输入**换成字面量路径。

        ⭐ 为什么必须做（实测踩到，别再删）──────────────────────────────
        工作流里 `取镜 / 配音 / 字幕 / 合成` 的 `csv_path` 全都连在
        「区一 · 剧本 → 分镜表」（DramaScriptToStoryboard）的输出上。
        桌面端按阶段剪枝（prune_to_ancestors）时会**把区一节点当上游一起带进来**，
        后果有三个：

        1. 跑「区二」会**顺手把区一也重跑一遍** —— 大模型再烧一次钱，而且会用
           剧本**覆盖** `分镜表.csv`，把用户在分镜工作台里手改的提示词/台词
           **全部冲掉**（违反「单镜重跑不得触碰其他产物」）；
        2. 区一一旦失败（返回空 csv_path），ComfyUI 会把这个「正常返回的失败结果」
           **缓存**下来 ⇒ 之后每次跑区二都拿到空串，稳定报
           「❌ 分镜表读不到或为空」，怎么重跑都还是它；
        3. 用户在工作台改完分镜再跑区二，读到的其实是「按剧本重新拆的那份」，
           而不是他改过的那份 —— 所见非所跑。

        改成字面量后：阶段之间只通过**磁盘上的分镜表.csv** 耦合，区一节点不再
        出现在非区一阶段的图里（剪枝时自然被丢掉）。读的就是工作台正在编辑的
        那一份，所见即所跑。返回是否发生了改动（供调用方决定要不要重新校验）。
        """
        csvp = self.csv_path(params)
        # ⭐⭐ remote 通道：CSV 路径也必须换成远端 Linux 路径。
        #    ── 为什么（实测踩到「图完全不按提示词生成」）──────────────
        #    `_run_stage` 里只把 `root` 换成了 `/root/ComfyUI/...`，
        #    但这里写进 `csv_path` 的仍是 `E:/ComfyUI-aki/.../分镜表.csv`。
        #    远端是 Linux，没有 E: 盘 ⇒ `DramaStoryboardLoad` 读不到分镜表
        #    ⇒ 它输出的 positive 提示词是**空串** ⇒ 出图完全随机。
        #    表现极具欺骗性：任务 success、日志「全部完成」、产物也回传了，
        #    但画面和提示词毫无关系（实测：雨夜花轿出成了一根塔）。
        #    这条路径和 `root` 一样属于「跨机器字面量」，必须同源改写。
        is_remote = bool(str(params.get("_remote_input_root") or "")) or \
            str(params.get("img_channel") or "") == "remote"
        if is_remote:
            csvp = self.remote_csv_path(params)
        n = 0
        for node in (prompt or {}).values():
            inputs = node.get("inputs")
            if not isinstance(inputs, dict):
                continue
            for k in list(inputs.keys()):
                val = inputs[k]
                # ⚠️⚠️ 两种形态都要处理（这里漏了字面量，是「图不按提示词生成」的真根因）
                #    ── 实测踩到 ─────────────────────────────────────────
                #    第一次跑时 csv_path 是**连线** ['21', 1]，下面的 list 分支能替换；
                #    但替换后它变成**字面量**字符串。之后每次跑区二再进来，
                #    `isinstance(val, list)` 不成立 ⇒ 整个循环什么也不做 ⇒
                #    发给远端的还是 Windows 路径 E:/... ⇒ 远端读不到分镜表
                #    ⇒ positive 空串 ⇒ 出图变成 ComfyUI 的默认随机图。
                #    所以：**字面量也要按 remote 重写**。
                if k != "csv_path":
                    continue
                if isinstance(val, list) and len(val) == 2 \
                        and isinstance(val[0], str) and isinstance(val[1], int):
                    inputs[k] = csvp
                    n += 1
                elif is_remote and isinstance(val, str) and val.strip():
                    # 已经是字面量：只在 remote 通道下换成远端路径
                    if val.replace("\\", "/") != csvp.replace("\\", "/"):
                        inputs[k] = csvp
                        n += 1

        # ⭐⭐ 把「区零」的纯文本生成器也从上游摘掉。
        #    ── 为什么（实测踩到：跑区二会连带跑区零和区一）──────────────
        #    #30 DramaStoryboardLoad 的 camera_override ← #76 DramaCameraSelect、
        #    lora ← #77 DramaCameraLoRA，两个都属于区零。
        #    `prune_to_ancestors` 顺着连线把它们（以及它们的整条上游）收进执行图，
        #    于是点「区二」时 ComfyUI 的执行清单里混着 zone0/zone1 的节点。
        #    后果：进度里冒出「▶ 区零 · 角色资产提示词」「▶ 区一 · 剧本 → 分镜表」，
        #    用户以为点错了阶段；更糟的是区一节点一旦被带上，
        #    就会用剧本**重新拆镜并覆盖**用户手改过的分镜表。
        #
        #    做法：把这两根连线换成**字面量**（取节点的当前参数值）。
        #    语义完全不变 —— 这两个节点本来就是把控件值原样拼成字符串，
        #    桌面端在 `params` 里也有同样的值；换成字面量后
        #    ComfyUI 执行图里就只剩本阶段真正需要的节点。
        ZERO_KEYS = ("camera_override", "lora")
        for node in (prompt or {}).values():
            inputs = node.get("inputs")
            if not isinstance(inputs, dict):
                continue
            for k in ZERO_KEYS:
                val = inputs.get(k)
                if not (isinstance(val, list) and len(val) == 2
                        and isinstance(val[0], str)):
                    continue
                src = (prompt or {}).get(val[0]) or {}
                if src.get("class_type") not in ("DramaCameraSelect",
                                                 "DramaCameraLoRA"):
                    continue
                # 该节点自身也是「纯文本」：直接把它的输出值算出来
                lit = self._zone0_literal(src, k, params)
                inputs[k] = lit
                n += 1
        return n

    def _zone0_literal(self, node, slot, params):
        """把区零的纯文本节点求值成字面量（供上面摘连线用）。

        ⚠️ 求值失败、或用户在下拉里选了「——」（未选择）时一律返回空串：
           这两个输入在 DramaStoryboardLoad 里**留空 = 完全保持原行为**
           （camera_override 空则用分镜表的运镜列，lora 空则不拼 LoRA 串）。
           实测坑：区零的下拉默认值是 `'——'` / `'—— 不使用'`，
           原样塞进去会让每一镜的运镜都变成「——」。
        """
        EMPTY = ("", "——", "—— 不使用", "-", "无", "none", "None")
        try:
            inputs = node.get("inputs") or {}
            ct = node.get("class_type")
            if ct == "DramaCameraSelect":
                v = str(inputs.get("camera_move") or "").strip()
            elif ct == "DramaCameraLoRA":
                v = str(inputs.get("camera_lora") or "").strip()
            else:
                return ""
            return "" if v in EMPTY else v
        except Exception:
            return ""

    def _drop_placeholder_refs(self, prompt):
        """把指向 ComfyUI 示例图（`example.png`）的参考图连线摘掉。

        ⭐ 为什么必须做（实测证据）──────────────────────────────────
        工作流里 #31「角色参考图」/ #32「场景参考图」两个 LoadImage 的默认值
        都是 `example.png` —— ComfyUI 自带的那张「黑框里一根发光柱子」的测试图。
        它们接进 DramaStoryboardLoad 的 ref_image / ref_scene，
        而节点在「本镜没指定参考图」时是**原样透传**上游。

        于是用户没上传定妆照时，每一镜都把这张示例图喂给出图模型。
        参考图的权重远高于文字提示词，实测结果：
          提示词 = 「雨夜沈府后巷，一顶旧花轿…」
          出图   = 黑框 + 发光柱子 + 天空（与 example.png 几乎像素级相同）
        这就是「图片不按提示词生成」的直接原因。

        做法：把 ref_image / ref_scene / ref_video 这类**参考图连线**删掉。
        ComfyUI 的节点对缺失的可选 IMAGE 输入会走默认（None），
        相当于「这次不给参考图」，这才是正确语义。
        只删连线、不动节点本身：万一用户真的把 example.png 当定妆照用，
        节点还在，他自己在界面里换张图即可。

        返回被摘掉的连线数（供日志）。
        """
        # 只有「参考类」输入才摘。positive/style 等绝不能碰。
        REF_KEYS = ("ref_image", "ref_scene", "ref_video")
        # 判定「占位图」的文件名：ComfyUI 自带的示例图
        PLACEHOLDERS = {"example.png", "example.jpg", "example.jpeg",
                        "example.webp", "example_00001_.png"}
        placeholder_ids = set()
        for nid, node in (prompt or {}).items():
            if node.get("class_type") != "LoadImage":
                continue
            img = str((node.get("inputs") or {}).get("image") or "").strip().lower()
            if img in PLACEHOLDERS:
                placeholder_ids.add(nid)
        if not placeholder_ids:
            return 0
        dropped = 0
        for node in (prompt or {}).values():
            inputs = node.get("inputs")
            if not isinstance(inputs, dict):
                continue
            for k in list(inputs.keys()):
                if k not in REF_KEYS:
                    continue
                val = inputs[k]
                if (isinstance(val, list) and len(val) == 2
                        and isinstance(val[0], str)
                        and val[0] in placeholder_ids):
                    del inputs[k]
                    dropped += 1
        return dropped

    def _use_existing_shot_for_i2v(self, prompt, params, shot):
        """把 i2v 的首帧从「重新出图」改成「读已存图片」。

        ⭐ 为什么必须做（这是用户报的第二个问题的根因）：
        工作流里 `Kling.start_frame ← ImageScale ← 出图开关 ← 云端厂商`，
        **没有「读已有图片」这条分支**。于是每次跑 i2v 都会**重新出一次图**
        —— 用户明明已经出过图了，还要再扣一次 Comfy 云端出图的钱，
        而且会把他在工作台里选好的画面覆盖掉。

        做法：在提交前把 Kling 的 `start_frame` 指向一个临时 `LoadImage`，
        读 `shots/镜NNN.*`。找不到图就返回 False，让调用方按原逻辑处理
        （宁可不改，也不要造出一个读不到文件的图）。

        ⚠️ LoadImage 只认 ComfyUI 自己的 input 目录，所以把图**复制**进去
           再引用文件名，而不是直接写绝对路径（实测绝对路径会被拒）。
        """
        if not shot:
            return False
        # ⚠️ 必须用本机剧集目录：remote 下 params.root 已是 /root/ComfyUI/...，
        #    本机 listdir 会失败 ⇒ 误判无首帧 ⇒ 远端重新出图。
        try:
            local_settings = self._load_settings()
        except Exception:
            local_settings = dict(self.settings or {})
        local_params = {
            "root": local_settings.get("root") or self.settings.get("root") or DEFAULT_OUT_ROOT,
            "drama_name": (params or {}).get("drama_name")
                          or local_settings.get("drama_name")
                          or self.settings.get("drama_name"),
        }
        ep = self.episode_dir(local_params)
        sd = os.path.join(ep, "shots")
        src = ""
        try:
            names = sorted(os.listdir(sd))
        except OSError:
            return False
        for f in names:
            base, ext = os.path.splitext(f)
            if ext.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                continue
            if ("%03d" % int(shot)) in base:
                src = os.path.join(sd, f)
                break
        if not src or not os.path.isfile(src):
            return False

        dst_name = "_drama_i2v_%03d%s" % (int(shot), os.path.splitext(src)[1].lower())
        use_remote = str((params or {}).get("img_channel")
                         or local_settings.get("img_channel")
                         or "").lower() == "remote"
        if use_remote:
            # 上传到远端 Comfy input，LoadImage 才能读到
            try:
                dst_name = self._upload_input_to_remote(src, dst_name)
                # 上传后立刻刷 object_info，否则 LoadImage 下拉仍是旧列表，
                # validate 会报「_drama_i2v_00N.png 不在下拉选项里」（镜2 实测）。
                try:
                    self.object_info(force=True, url=str((params or {}).get("comfy_url") or self.settings.get("comfy_url") or "").strip() or None)
                except Exception as _e:
                    self._log("i2v 上传后刷新 object_info 失败：%s" % str(_e)[:120], "warn")
            except Exception as e:
                self._log("i2v 首帧上传远端失败：%s" % str(e)[:140], "warn")
                return False
        else:
            try:
                import folder_paths
                indir = folder_paths.get_input_directory()
            except Exception:
                indir = os.path.join(os.path.dirname(os.path.dirname(
                    os.path.abspath(__file__))), "ComfyUI", "input")
            os.makedirs(indir, exist_ok=True)
            dst = os.path.join(indir, dst_name)
            try:
                import shutil
                if not (os.path.isfile(dst) and os.path.getsize(dst) == os.path.getsize(src)):
                    shutil.copy2(src, dst)
            except OSError:
                return False

        # 接线：Kling start_frame 以及常见 LTX/LoadImage 首帧入口
        # ⚠️ 迭代时不能往 prompt 里塞新键（会 RuntimeError: dictionary changed size）
        changed = 0
        to_add = {}
        for nid, node in list((prompt or {}).items()):
            ct = str(node.get("class_type") or "")
            ins = node.get("inputs")
            if not isinstance(ins, dict):
                continue
            lid = "_i2v_src_%s" % nid
            if ("KlingImage2Video" in ct or "Kling" in ct) and "start_frame" in ins:
                to_add[lid] = {"class_type": "LoadImage",
                               "inputs": {"image": dst_name}}
                ins["start_frame"] = [lid, 0]
                changed += 1
                continue
            # ⚠️ 本地 Wan 引擎的首帧入口叫 `start_image`，和 Kling 的
            #    `start_frame` 不是一个名字。原来只认 Kling/LTX，于是
            #    「接口②=本地 Wan」这条默认路径**从来不会复用已存图片**，
            #    每次 i2v 都重新跑一遍云端出图（重复扣费 + 覆盖用户选好的画面）。
            if ("Wan22ImageToVideoLatent" in ct or "WanImageToVideo" in ct) \
                    and "start_image" in ins:
                to_add[lid] = {"class_type": "LoadImage",
                               "inputs": {"image": dst_name}}
                ins["start_image"] = [lid, 0]
                changed += 1
                continue
            # LTX 链路常见：某个 LoadImage 已被标成 i2v 首帧，或节点名含首帧
            if ct == "LoadImage":
                # 不盲目改所有 LoadImage；只改空/example/占位
                cur = str(ins.get("image") or "")
                if (not cur) or cur.lower() in ("example.png", "example.jpg") or cur.startswith("_drama_i2v_"):
                    ins["image"] = dst_name
                    changed += 1
            # LTXVImgToVideo.image ← DramaStoryboardLoad.shot_image（节点30:10）
            # 已由取镜读 shots_dir；remote 下再把首帧塞进 input 并挂到 LTX 更稳
            if "LTXVImgToVideo" in ct and "image" in ins:
                to_add[lid] = {"class_type": "LoadImage",
                               "inputs": {"image": dst_name}}
                ins["image"] = [lid, 0]
                changed += 1
        if to_add:
            prompt.update(to_add)
        # LTX 主路径：取镜 shot_image 读盘；只要 shots 有图就算成功（即使没改到 Kling）
        if changed == 0 and os.path.isfile(src):
            return True
        return changed > 0




    def ensure_shot_gen_mode_defaults(self, params=None):
        """zone1 / 拆镜后：缺 gen_mode 的镜写入 settings.default_gen_mode。"""
        params = dict(self.settings if params is None else {**dict(self.settings), **(params or {})})
        gm = str(params.get("default_gen_mode") or params.get("shot_default_gen_mode") or "t2i").strip().lower() or "t2i"
        try:
            self.settings["default_gen_mode"] = gm
            self.settings["shot_default_gen_mode"] = gm
        except Exception:
            pass
        csvp = self.csv_path(params)
        if not csvp or not os.path.isfile(csvp):
            return {"ok": False, "filled": 0}
        rows = storyboard.read_shots(csvp) or []
        meta = storyboard.read_meta(csvp) or {}
        if not isinstance(meta, dict):
            meta = {}
        filled = 0
        new_meta = dict(meta)
        for i in range(1, len(rows) + 1):
            sid = str(i)
            slot = dict(new_meta.get(sid) or {})
            cur = str(slot.get("gen_mode") or "").strip()
            if cur:
                continue
            slot["gen_mode"] = gm
            new_meta[sid] = slot
            filled += 1
        if filled:
            storyboard.write_meta(csvp, new_meta)
            try:
                self._log("新镜继承默认方式 gen_mode=%s（补 %d 镜）" % (gm, filled), "info")
            except Exception:
                pass
        return {"ok": True, "filled": filled, "gen_mode": gm}


    def ensure_shot_people(self, params=None, overwrite=False):
        """P0-F：按角色设定名单 + 提示词撞名，把 shots_meta.people 补齐。

        zone1 结束后 / autobind 前调用。不改 CSV 五列；走 storyboard.write_people。
        """
        params = params or self.settings
        try:
            local = self._load_settings()
        except Exception:
            local = dict(self.settings or {})
        lp = dict(params or {})
        lp["root"] = local.get("root") or self.settings.get("root") or DEFAULT_OUT_ROOT
        lp["drama_name"] = (lp.get("drama_name") or local.get("drama_name")
                            or self.settings.get("drama_name"))
        csvp = self.csv_path(lp)
        chars = lp.get("characters") or local.get("characters") or ""
        stats = storyboard.write_people(
            csvp, characters_text=chars, overwrite=bool(overwrite))
        self._log(
            "补全出场人物 people：写入 %d/%d 镜｜撞名补 %d｜已有保留 %d｜空镜 %d｜名单=%s"
            % (stats.get("written") or 0, stats.get("shots") or 0,
               stats.get("filled") or 0, stats.get("kept") or 0,
               stats.get("empty") or 0,
               "、".join(stats.get("names") or []) or "无"),
            "ok" if (stats.get("written") or stats.get("filled")) else "info")
        return stats

    def ensure_shot_scenes(self, params=None, overwrite=False):
        """P1-3：按场景设定名单 + 提示词撞名，补 shots_meta.scene / props。

        zone1 结束后 / autobind 前调用。不改 CSV 五列；走 storyboard.write_scene_props。
        """
        params = params or self.settings
        try:
            local = self._load_settings()
        except Exception:
            local = dict(self.settings or {})
        lp = dict(params or {})
        lp["root"] = local.get("root") or self.settings.get("root") or DEFAULT_OUT_ROOT
        lp["drama_name"] = (lp.get("drama_name") or local.get("drama_name")
                            or self.settings.get("drama_name"))
        csvp = self.csv_path(lp)
        scenes = lp.get("scenes") or local.get("scenes") or ""
        stats = storyboard.write_scene_props(
            csvp, scenes_text=scenes, overwrite=bool(overwrite))
        self._log(
            "补全场景/道具：scene %d｜props %d｜名单=%s｜道具样例=%s"
            % (stats.get("written_scene") or 0, stats.get("written_props") or 0,
               "、".join(stats.get("names") or []) or "无",
               "、".join(
                   [p for c in (stats.get("catalog") or [])[:3]
                    for p in (c.get("props") or [])][:6]) or "无"),
            "ok" if (stats.get("written_scene") or stats.get("written_props")) else "info")
        return stats


    def auto_bind_shot_refs(self, params=None, overwrite=False):
        """出场角色/场景 → 自动写入 shots_meta.ref_image / ref_scene（P0-1）。"""
        params = params or self.settings
        try:
            local = self._load_settings()
        except Exception:
            local = dict(self.settings or {})
        lp = dict(params or {})
        lp["root"] = local.get("root") or self.settings.get("root") or DEFAULT_OUT_ROOT
        lp["drama_name"] = (lp.get("drama_name") or local.get("drama_name")
                            or self.settings.get("drama_name"))
        csvp = self.csv_path(lp)
        ep = self.episode_dir(lp)
        # P0-F：autobind 入口先稳定 people（refbind 内也会再写一次，幂等）
        try:
            self.ensure_shot_people(lp, overwrite=False)
        except Exception as e:
            self._log("autobind 前补 people 跳过：%s" % str(e)[:120], "warn")
        # P1-3：autobind 前补 scene/props（有场景设定时）
        try:
            if str(lp.get("scenes") or local.get("scenes") or "").strip():
                self.ensure_shot_scenes(lp, overwrite=False)
        except Exception as e:
            self._log("autobind 前补 scene 跳过：%s" % str(e)[:120], "warn")
        stats = refbind.auto_bind_refs(
            csvp, ep,
            characters_text=lp.get("characters") or local.get("characters") or "",
            scenes_text=lp.get("scenes") or local.get("scenes") or "",
            overwrite=bool(overwrite),
            repair_mismatch=True,
        )
        self._log(
            "自动绑定参考：定妆 %d/%d｜场景 %d/%d｜资产 character=%s scene=%s%s"
            % (stats.get("bound_char") or 0, stats.get("shots") or 0,
               stats.get("bound_scene") or 0, stats.get("shots") or 0,
               "、".join(stats.get("char_files") or []) or "无",
               "、".join(stats.get("scene_files") or []) or "无",
               "（已写 meta）" if stats.get("changed") else "（无变更）"),
            "ok" if (stats.get("bound_char") or stats.get("bound_scene")) else "info")
        return stats

    def assert_zone2_refs(self, params=None, shot=None):
        """有资产时禁止空参考槽跑 zone2（P0-2）。"""
        params = params or self.settings
        try:
            local = self._load_settings()
        except Exception:
            local = dict(self.settings or {})
        lp = dict(params or {})
        lp["root"] = local.get("root") or self.settings.get("root") or DEFAULT_OUT_ROOT
        lp["drama_name"] = (lp.get("drama_name") or local.get("drama_name")
                            or self.settings.get("drama_name"))
        try:
            return refbind.zone2_ref_gate(self.csv_path(lp), self.episode_dir(lp), shot=shot)
        except refbind.RefGateError as e:
            raise WorkflowError(str(e))

    def assert_asset_approval(self, params=None, shot_ids=None, stage="zone2"):
        """P1-1：批量 zone2/i2v 前检查 shots_meta.asset_status。

        单镜（len==1）旁路；批量未批准则 WorkflowError。
        """
        try:
            return refbind.asset_approval_gate(
                self.csv_path(params), shot_ids or [], stage=stage or "zone2")
        except refbind.AssetGateError as e:
            raise WorkflowError(str(e))

    def assert_direct_img_ready(self, params=None):
        """用户选了直连中转站但未配齐时，禁止改走 Comfy。"""
        s = params or self.settings or {}
        want = str(s.get("img_channel") or "").strip().lower()
        if want != "direct":
            return {"ok": True, "skipped": True}
        if _img_direct_ready(s):
            return {"ok": True}
        _ch, why = img_channel(s)
        raise WorkflowError(why or (
            "直连中转站未配置完整（需同时填写接口地址、Key、模型名），未回落到 Comfy / 仙宫云。"
            "请到系统设置 → 模型配置，在「生图 · OpenAI 兼容接口」补上模型名并保存。"
        ))

    def assert_batch_asset_sheets(self, params=None, shot_ids=None, stage="zone2"):
        """批量出图前先检查定妆/无人场景图；缺资产时不要先报批准门闸。

        单镜旁路；无角色/场景文本且无参考图时视为提示词直出，不拦截。
        """
        ids = [s for s in (shot_ids or []) if s is not None]
        if len(ids) <= 1:
            return {"ok": True, "bypassed": True}
        ready = self.assets_readiness({"params": params or {}, "require_sheets": True})
        prompts_only = (
            not ready.get("characters_text")
            and not ready.get("scenes_text")
            and not (ready.get("char_files") or [])
            and not (ready.get("scene_files") or [])
        )
        if prompts_only:
            return {"ok": True, "prompts_only": True}
        if ready.get("ready"):
            return {"ok": True, "ready": True}
        blockers = ready.get("blockers") or ["还没有定妆照或无人场景图"]
        raise WorkflowError(
            "资产未齐门闸：批量「%s」被拒绝——%s。\n"
            "→ 请到「系统设置 → 剧本与设定」先生成定妆照和无人场景图，再回来出图。\n"
            "→ 不要只点「全部标记资产已批准」：参考图还没有时，批准了也会被拦住。"
            % (stage or "zone2", "；".join(str(x) for x in blockers))
        )


    def sync_refs_to_remote(self, params, shot=None, timeout=180):
        """把本镜/本集参考图推到远端 output/.../refs/... 并 /view 校验（P0-3）。"""
        try:
            local = self._load_settings()
        except Exception:
            local = dict(self.settings or {})
        lp = dict(params or {})
        lp["root"] = local.get("root") or self.settings.get("root") or DEFAULT_OUT_ROOT
        lp["drama_name"] = (lp.get("drama_name") or local.get("drama_name")
                            or self.settings.get("drama_name"))
        csvp = self.csv_path(lp)
        ep = self.episode_dir(lp)
        paths = refbind.collect_ref_local_paths(csvp, ep, shot=shot)
        if not paths:
            self._log("[remote] 本镜无需同步参考图", "info")
            return {"ok": True, "uploaded": 0, "paths": []}
        base = str(lp.get("comfy_url") or local.get("comfy_url")
                   or self.settings.get("comfy_url") or "").rstrip("/")
        if not base.startswith("http"):
            raise WorkflowError("remote 参考同步失败：comfy_url 无效")
        uploaded = []
        for local_path in paths:
            rel = os.path.relpath(local_path, lp["root"]).replace("\\", "/")
            parts = rel.split("/")
            if len(parts) < 2:
                self._log("[remote] 跳过无法映射的参考：%s" % local_path, "warn")
                continue
            name = parts[-1]
            sub = "/".join(parts[:-1])
            remote_root = self.remote_output_root(lp)
            marker = "/output/"
            i = remote_root.find(marker)
            out_tail = remote_root[i + len(marker):].rstrip("/") if i >= 0 else "漫剧"
            subfolder = ("%s/%s" % (out_tail, sub)).replace("//", "/")
            try:
                with open(local_path, "rb") as f:
                    data = f.read()
                if not data or len(data) < 32:
                    raise RuntimeError("本地参考图过小/空")
                boundary = "----drama" + uuid.uuid4().hex
                body = []
                for k, v in (("type", "output"), ("subfolder", subfolder),
                             ("overwrite", "true")):
                    body.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                                 % (boundary, k, v)).encode("utf-8"))
                ctype = "image/png"
                low = name.lower()
                if low.endswith((".jpg", ".jpeg")):
                    ctype = "image/jpeg"
                elif low.endswith(".webp"):
                    ctype = "image/webp"
                body.append(("--%s\r\nContent-Disposition: form-data; name=\"image\"; "
                             "filename=\"%s\"\r\nContent-Type: %s\r\n\r\n"
                             % (boundary, name, ctype)).encode("utf-8"))
                body.append(data)
                body.append(("\r\n--%s--\r\n" % boundary).encode("utf-8"))
                url = "%s/upload/image" % base
                req = urllib.request.Request(url, data=b"".join(body), headers={
                    "Content-Type": "multipart/form-data; boundary=%s" % boundary,
                    "User-Agent": "drama/1.0",
                }, method="POST")
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(req, timeout=timeout) as r:
                    r.read()
                q = urllib.parse.urlencode({
                    "filename": name, "subfolder": subfolder, "type": "output",
                })
                vurl = "%s/view?%s" % (base, q)
                with opener.open(vurl, timeout=60) as vr:
                    head = vr.read(64)
                if not head or len(head) < 16:
                    raise RuntimeError("上传后 /view 校验失败（空）")
                uploaded.append("%s/%s" % (subfolder, name))
                self._log("[remote] 参考已同步 output/%s/%s" % (subfolder, name), "ok")
            except Exception as e:
                raise WorkflowError(
                    "remote 参考图同步失败：%s → output/%s/%s（%s）。"
                    "禁止带着空/本机路径参考假成功跑 zone2。"
                    % (os.path.basename(local_path), subfolder, name, str(e)[:160]))
        return {"ok": True, "uploaded": len(uploaded), "paths": uploaded}

    def _run_stage(self, stage, shot, title):
        params = dict(self.job_params)
        # ⭐⭐ 出图通道裁决：**唯一入口**，下游 build_prompt / 计费都用这个结果。
        #    四选一：cloud（ComfyUI 云端厂商）/ local（本地 Checkpoint）/
        #            direct（直连中转）/ remote（云服务器 ComfyUI）。
        #    ⚠️ remote 与 local 共用 checkpoint 链路（见 build_prompt 的 image_local）。
        #    以前这里只判断「直连 or 不是」，再靠 image_local 让路，条件分散在
        #    三处，改一处漏一处就会「界面说不扣费、实际扣了」。
        ch, ch_why = img_channel(params)
        if stage.get("key") == "zone2":
            want = str((params or {}).get("img_channel") or "").strip().lower()
            if want == "direct" and not _img_direct_ready(params):
                raise WorkflowError(ch_why or (
                    "直连中转站未配置完整（需同时填写接口地址、Key、模型名），未回落到 Comfy / 仙宫云。"
                    "请到系统设置 → 模型配置，在「生图 · OpenAI 兼容接口」补上模型名并保存。"
                ))
        # ⭐⭐ remote 通道：**在进入任何下游之前**就把 root 换成远端 Linux 路径。
        #    ── 为什么必须在这里、而不是只在 build_prompt 里（实测踩到）──────
        #    build_prompt 内部确实会重写 root，但它改的是**自己那份拷贝**；
        #    而 _run_stage 后面调用 detach_zone1_dependency(prompt, params)
        #    时用的是**这里的 params**，里面 root 还是 `E:/ComfyUI-aki/...`。
        #    于是 csv_path 被写成 Windows 路径发给远端 Linux ——
        #    远端根本没有 E: 盘，DramaStoryboardLoad 读不到分镜表，
        #    positive 提示词变成空串 ⇒ 出图完全随机。
        #    表现极具欺骗性：任务 success、日志「全部完成」、也有图回传，
        #    但画面和提示词毫无关系（实测：雨夜花轿出成了门框柱子）。
        # ⭐⭐ 配音/字幕/合成/区零/区一：即使 img_channel=remote 也强制本机。
        #    ── 为什么（实测踩到「假成功」）────────────────────────────────
        #    以前这里无条件改 root + 任务跟着 settings.comfy_url 打到云服务器，
        #    DramaVoiceAll / DramaBuildSRT / DramaComposeEpisode 在远端跑完、
        #    日志 done，但 _pull_remote_artifacts 只拉图/视频 —— 本机
        #    旧花轿/ 下没有新的 wav/srt/mp4，界面却显示成功。
        stage_key = stage.get("key")
        use_remote = (ch == "remote" and stage_key in REMOTE_ELIGIBLE_STAGES)
        if use_remote:
            params["root"] = self.remote_output_root(params)
            params["_remote_input_root"] = self.remote_input_root(params)
        elif ch == "remote":
            local_url = self.local_comfy_url()
            params["comfy_url"] = local_url
            # 让 detach / build_prompt / csv 路径判定都按本机处理
            params["img_channel"] = "local"
            params.pop("_remote_input_root", None)
            with self.lock:
                self.pipeline_log.append({
                    "level": "info",
                    "text": "%s 阶段强制本机（remote 通道只用于出图/静转动）：%s"
                            % (stage.get("name") or stage_key, local_url),
                })
        if stage.get("key") == "zone2" and ch_why:
            with self.lock:
                self.pipeline_log.append({"level": "warn", "text": ch_why})
        # 资产参考：静转动前也自动挂定妆/场景（与 zone2 对齐；已有槽不覆盖）
        if stage.get("key") in ("i2v", "t2v", "r2v"):
            try:
                self.auto_bind_shot_refs(params, overwrite=False)
            except Exception as _ab_e:
                try:
                    self._log("i2v 前自动绑定参考跳过：%s" % str(_ab_e)[:160], "warn")
                except Exception:
                    pass
            # 对标可灵首尾帧：镜间连贯时把上一镜提示词收成动作过渡附加词写入本镜 prompt
            try:
                if stage.get("key") == "i2v" and shot and (
                    params.get("continuity_frames")
                    or params.get("use_continuity")
                    or str(params.get("continuity") or "").lower() in ("1", "true", "yes", "on")
                ):
                    self.apply_continuity_motion(params, shot)
            except Exception as _ct_e:
                try:
                    self._log("镜间连贯附加跳过：%s" % str(_ct_e)[:140], "warn")
                except Exception:
                    pass
        # P1-6：生视频直连 —— 不提交 Comfy，写 clips/
        # DOUBAO_ARK_CHANNEL_V1
        _vch, _vwhy = video_channel(params)
        if _vwhy and stage.get("key") in ("i2v", "t2v"):
            with self.lock:
                self.pipeline_log.append({"level": "warn", "text": _vwhy})
        if stage.get("key") in ("i2v", "t2v") and _vch == "doubao":
            if shot is None:
                raise WorkflowError("豆包 Seedance 需要指定镜号")
            self.job = None
            path = _run_i2v_doubao(self, shot)
            with self.lock:
                self.pipeline_log.append({
                    "level": "ok",
                    "text": "第 %s 镜已豆包 Seedance 生视频：%s"
                            % (shot, os.path.basename(path)),
                })
            return
        if stage.get("key") in ("i2v", "t2v") and _vch == "kling":
            if shot is None:
                raise WorkflowError("可灵官方图生视频需要指定镜号")
            if not kling.key_ready(params) and not kling.cfg(params).get("dry_run"):
                raise WorkflowError(kling.MISSING_KEY)
            self.job = None
            path = _run_i2v_kling(self, shot)
            with self.lock:
                self.pipeline_log.append({
                    "level": "ok",
                    "text": "第 %s 镜已可灵官方生视频：%s"
                            % (shot, os.path.basename(path)),
                })
            return
        if stage.get("key") in ("i2v", "t2v") and _vch == "jimeng":
            if shot is None:
                raise WorkflowError("即梦官方图生视频需要指定镜号")
            if not jimeng.key_ready(params) and not jimeng.cfg(params).get("dry_run"):
                raise WorkflowError(jimeng.MISSING_KEY)
            self.job = None
            path = _run_i2v_jimeng(self, shot)
            with self.lock:
                self.pipeline_log.append({
                    "level": "ok",
                    "text": "第 %s 镜已即梦官方生视频：%s"
                            % (shot, os.path.basename(path)),
                })
            return
        if stage.get("key") in ("i2v", "t2v") and _vch == "minimax_h3":
            if shot == "batch":
                # ⭐ 整批 i2v：/v2/video_batch 一次显存交接跑全部镜
                self.job = None
                out = _run_i2v_batch(self, params)
                n_ok = len(out.get("items") or [])
                n_err = len(out.get("errors") or [])
                with self.lock:
                    self.pipeline_log.append({
                        "level": "ok" if out.get("ok") else "warn",
                        "text": "i2v 批量完成：成功 %d 镜，失败 %d 镜%s"
                                % (n_ok, n_err,
                                   ("；跳过 %d 镜（无首帧）" % len(out.get("skipped") or [])) if out.get("skipped") else ""),
                    })
                if not out.get("ok") and n_ok == 0:
                    raise WorkflowError("i2v 批量全部失败：%s"
                                        % "；".join(str(e.get("error") or "")[:120] for e in (out.get("errors") or [])[:3]))
                return
            if shot is None:
                raise WorkflowError("MiniMax H3 图生视频需要指定镜号")
            if not minimax_h3.key_ready(params) and not minimax_h3.cfg(params).get("dry_run"):
                raise WorkflowError(minimax_h3.MISSING_KEY)
            self.job = None
            path = _run_i2v_minimax_h3(self, shot)
            with self.lock:
                self.pipeline_log.append({
                    "level": "ok",
                    "text": "第 %s 镜已 MiniMax H3 生视频：%s"
                            % (shot, os.path.basename(path)),
                })
            return
        if stage.get("key") == "vid_direct":
            if shot is None:
                raise WorkflowError("生视频直连需要指定镜号")
            self.job = None
            path = _run_vid_direct_shot(self, shot)
            with self.lock:
                self.pipeline_log.append({
                    "level": "ok",
                    "text": "第 %s 镜已直连生视频：%s"
                            % (shot, os.path.basename(path)),
                })
            return
        # 分镜生图配适 P0：zone2 在 direct/doubao 早退前也要绑参考 + 硬门闸
        # （与 cloud/local/remote 语义对齐；早退不得跳过）。
        if stage.get("key") == "zone2":
            try:
                if shot is not None:
                    self.apply_look_for_shot(params, shot)
            except Exception as _lk_e:
                try:
                    self._log("妆造注入跳过：%s" % str(_lk_e)[:120], "warn")
                except Exception:
                    pass
            self.auto_bind_shot_refs(params, overwrite=False)
            self.assert_zone2_refs(params, shot=shot)
            # Phase-2：参考图 aspect ≈ 输出 aspect（软警告为主）
            try:
                _check_ref_aspect_gate(self, params, shot=shot, channel=ch)
            except WorkflowError:
                raise
            except Exception as _ag_e:
                try:
                    self._log("ref_aspect_gate 跳过：%s" % str(_ag_e)[:120], "warn")
                except Exception:
                    pass
            # 人物+动作：直连/豆包 runner 内 _gate_prompt_person_action 会 soft-warn + force-align
            # （此处不再预检，避免与 runner 双重打点）
            # Phase-2：直连/豆包不支持 ControlNet —— 只记日志，不伪造 API
            if _truthy(params.get("cn_enabled")) and ch in ("direct", "doubao"):
                try:
                    self._log(
                        "ControlNet 已开启但通道=%s 不支持（仅本地/云 Comfy 有 CN 节点时注入）；本跑忽略 cn_*"
                        % ch, "warn")
                except Exception:
                    pass
        # 直连分支：配好了 OpenAI 兼容端点就**不提交 ComfyUI**（不扣 Comfy 额度）。
        if stage.get("key") == "zone2" and shot is not None and ch == "doubao":
            self.job = None
            path = _run_zone2_doubao(self, shot)
            with self.lock:
                self.pipeline_log.append({
                    "level": "ok",
                    "text": "第 %s 镜已豆包 Seedream 出图：%s"
                            % (shot, os.path.basename(path)),
                })
            return
        if stage.get("key") == "zone2" and shot is not None and ch == "jimeng":
            if not jimeng.key_ready(params) and not jimeng.cfg(params).get("dry_run"):
                raise WorkflowError(jimeng.MISSING_KEY)
            self.job = None
            path = _run_zone2_jimeng(self, shot)
            with self.lock:
                self.pipeline_log.append({
                    "level": "ok",
                    "text": "第 %s 镜已即梦官方出图：%s"
                            % (shot, os.path.basename(path)),
                })
            return
        if stage.get("key") == "zone2" and shot is not None and ch == "liblib":
            if not liblib.key_ready(params) and not liblib.cfg(params).get("dry_run"):
                raise WorkflowError(liblib.MISSING_KEY)
            self.job = None
            path = _run_zone2_liblib(self, shot)
            with self.lock:
                self.pipeline_log.append({
                    "level": "ok",
                    "text": "第 %s 镜已 Liblib 出图：%s"
                            % (shot, os.path.basename(path)),
                })
            return
        if stage.get("key") == "zone2" and shot is not None and ch == "qwen_image":
            if not qwen_image.key_ready(params) and not qwen_image.cfg(params).get("dry_run"):
                raise WorkflowError(qwen_image.MISSING_KEY)
            self.job = None
            path = _run_zone2_qwen_image(self, shot)
            with self.lock:
                self.pipeline_log.append({
                    "level": "ok",
                    "text": "第 %s 镜已 Qwen-Image 2.1 出图：%s"
                            % (shot, os.path.basename(path)),
                })
            return
        if stage.get("key") == "zone2" and shot is not None and ch == "direct":
            self.job = None
            try:
                path = _run_zone2_direct(self, shot)
            except WorkflowError as e:
                # ⭐ 直连失败时**不静默回落**：回落到 ComfyUI 云端会真的扣
                #    Comfy 额度，而用户根本没同意过花这笔钱。
                #    但「回落到本地」是安全的 —— 只烧本机 CPU，不花钱，
                #    所以用户显式打开 img_fallback_local 时允许。
                if not params.get("img_fallback_local"):
                    with self.lock:
                        self.pipeline_log.append({
                            "level": "error",
                            "text": "直连出图失败，已停下（未自动改用 ComfyUI 云端，避免扣费）。",
                        })
                    raise WorkflowError(
                        "%s\n\n想改用 ComfyUI 云端出图？到「生图生视频」页把"
                        "「出图通道」改成「ComfyUI 云端厂商」。\n"
                        "想用本机 CPU 兜底出图？打开「中转失败时用本地兜底」开关。" % e)
                with self.lock:
                    self.pipeline_log.append({
                        "level": "warn",
                        "text": "直连失败，按开关改用**本地**出图兜底（只烧 CPU，不花钱）：%s"
                                % str(e).splitlines()[0][:160],
                    })
                ch = "local"                 # 落到下面的本地/云端分支
            else:
                with self.lock:
                    self.pipeline_log.append({
                        "level": "ok",
                        "text": "第 %s 镜已出图（直连中转站）：%s"
                                % (shot, os.path.basename(path)),
                    })
                return
        # ⭐ 逐镜参考图：整段都在用同一份映射（取镜节点按 index 自己挑），
        #    所以无论单镜还是整集循环，都在这里统一注入一次。
# P0：zone2 参考绑定已在 direct/doubao 早退前执行；此处仅 remote 同步
        if stage.get("key") == "zone2":
            if use_remote:
                self.sync_refs_to_remote(params, shot=shot)
        # 逐镜参考图：整段都在用同一份映射（取镜节点按 index 自己挑），
        #    所以无论单镜还是整集循环，都在这里统一注入一次。
        #    两路都注入：定妆照 → ref_pick，场景图 → ref_pick_scene。
        for meta_key, _sub, role_key in self.REF_KINDS:
            spec = self.ref_pick_spec(params, kind=meta_key)
            if spec:
                params[role_key] = spec

        # OPEN_TTS_CHANNEL_V1 —— voice 阶段：tts_channel=qwen3 时整链绕开 ComfyUI，
        #    逐镜 qwen_tts.synthesize（本地 endpoint 或百炼皆由模块内裁决），产物走
        #    DramaVoiceAll 同一份「audio/镜NNN.wav」约定，命名与缓存指纹保持一致。
        if stage.get("key") == "voice" and str((params or {}).get("tts_channel") or "").strip().lower() == "qwen3":
            if shot is None:
                # 批量配音：对所有带台词的镜逐个合成（原先直接报「需要指定镜号」，
                # 用户单独点配音阶段就被挡住；这里补齐整集循环）
                rows_all = storyboard.read_shots(self.csv_path(None)) or []
                shots_all = []
                for r_ in rows_all:
                    try:
                        n_ = int(str(r_.get("镜号") or "").strip())
                    except Exception:
                        continue
                    if str(r_.get("台词") or "").strip():
                        shots_all.append(n_)
                if not shots_all:
                    raise WorkflowError("没有带台词的镜可配音（先拆镜并填台词）")
                # ⭐ 逐镜容错：一镜 TTS 失败（隧道抖动/上游瞬断）不再炸掉整步——
                #    整步一炸会按「全局阶段失败」中止批量，后面的出图全不跑。
                #    失败镜记日志；「跳过已执行」重跑时会自动补（按 has_voice 判）。
                ok_n = 0
                bad: list[str] = []
                for n_ in shots_all:
                    try:
                        path_ = _run_voice_qwen3(self, n_)
                    except Exception as e_:
                        bad.append("镜%s" % n_)
                        with self.lock:
                            self.pipeline_log.append({
                                "level": "error",
                                "text": "✗ 第 %s 镜配音失败：%s（其余镜继续；重跑批量会自动补这镜）"
                                        % (n_, str(e_)[:150]),
                            })
                        continue
                    ok_n += 1
                    with self.lock:
                        self.pipeline_log.append({
                            "level": "ok",
                            "text": "第 %s 镜已 Qwen3-TTS 配音：%s"
                                    % (n_, os.path.basename(path_)),
                        })
                if len(bad) >= len(shots_all):
                    raise WorkflowError(
                        "配音全部失败（%s）：链路可能断了，先跑一次别的阶段让自愈修链路"
                        % "、".join(bad[:6]))
                if bad:
                    with self.lock:
                        self.pipeline_log.append({
                            "level": "warn",
                            "text": "配音完成 %d/%d，失败：%s —— 重跑批量（跳过已执行）会自动补这 %d 镜"
                                    % (ok_n, len(shots_all), "、".join(bad[:8]), len(bad)),
                        })
                return
            self.job = None
            path = _run_voice_qwen3(self, shot)
            with self.lock:
                self.pipeline_log.append({
                    "level": "ok",
                    "text": "第 %s 镜已 Qwen3-TTS 配音：%s"
                            % (shot, os.path.basename(path)),
                })
            return
        if stage.get("key") == "voice":
            sel = self.job_params.get("only_shots")
            want = None
            if sel:
                try:
                    want = [int(x) for x in str(sel).replace("，", ",").split(",")
                            if str(x).strip()]
                except ValueError:
                    want = None
            vt = self.voice_fingerprint(params, shots=want)
            if vt:
                params["voice_token"] = vt
        if shot is not None:
            params["shot_index"] = shot
            # ⭐ 单镜重跑的核心：把「该镜当前内容」的指纹写进 cache_bust。
            #    ComfyUI 的缓存签名含节点字面量输入 ⇒ 指纹一变，
            #    这一镜及其下游子树全部重算；其余镜没变 ⇒ 保持缓存。
            #    没有这一步，改了 CSV 提示词后点重生成会「缓存命中、画面不动」。
            fp = self.shot_fingerprint(params, shot)
            if fp:
                params["cache_bust"] = fp
            # ⭐⭐ 本地出图前把中文画面描述翻成英文。
            #    SD1.5/SDXL 的 CLIP 只认英文：实测「雨夜的老宅门前…」被切成
            #    55 个 UTF-8 字节碎片，模型完全读不懂 ⇒ 画面必然和提示词对不上。
            #    只对 local / remote 通道做：两者都跑 SD checkpoint（CLIP 只认英文）；
            #    直连中转（GPT-Image）和云端厂商原生支持中文，
            #    翻了反而可能丢细节，还多花一次文本模型调用。
            #    ⚠️ 判据用上面裁决出来的 `ch`，**不能**再调一次 img_channel(params)：
            #       直连失败回落到本地时 params 里还是 direct，重算会得回 direct，
            #       于是「明明是本地出图却不翻译」，白跑十几分钟还是画不准。
            if stage.get("key") == "zone2" and ch in ("local", "remote"):
                # ⚠️⚠️ 必须用**本机路径**读分镜表，不能用 self.csv_path(params)。
                #    ── 实测踩到（「生成的图片完全不是提示词的内容」）──────────
                #    remote 通道在函数开头就把 params["root"] 换成了远端 Linux 路径
                #    （/root/ComfyUI/output/漫剧），于是 self.csv_path(params) 返回
                #    /root/.../分镜表.csv —— 这台 Windows 机器上当然读不到，
                #    row 为 None ⇒ 整个翻译分支被跳过 ⇒ pos_en 一直是空 ⇒
                #    下游 DramaStoryboardLoad 把**中文**拼进正向提示词。
                #    SDXL 的 CLIP 只认英文，中文等于没写：
                #    模型只看到前面那句画风串，于是画出一根光柱/门框。
                #    表现极具欺骗性：任务 success、日志「全部完成」、也有图回传。
                row = _shot_row_for(self.csv_path(None), shot)
                pos = str((row or {}).get("画面提示词") or "").strip()
                # 人物+动作：与直连/豆包同款 gate（Comfy local/remote 此前未接）
                if pos:
                    slot = {}
                    try:
                        meta_all = storyboard.read_meta(self.csv_path(None)) or {}
                        for key in (str(int(shot)), str(shot), "%03d" % int(shot)):
                            if isinstance(meta_all.get(key), dict):
                                slot = meta_all.get(key) or {}
                                break
                    except Exception:
                        slot = {}
                    try:
                        pos = _gate_prompt_person_action(
                            self, params, pos, shot=shot, slot=slot, force=True)
                    except Exception as _pa_e:
                        try:
                            self._log("person_action_gate(comfy) 跳过：%s" % str(_pa_e)[:120], "warn")
                        except Exception:
                            pass
                    try:
                        pos = stylepacks.inject_style_trigger(pos, params)
                    except Exception:
                        pass
                if pos and _has_cjk(pos):
                    en = _translate_for_sd(pos, params)
                    if en and en != pos:
                        params["pos_en"] = en
                        with self.lock:
                            self.pipeline_log.append({
                                "level": "info",
                                "text": "第 %s 镜提示词已转英文（本地 SD 只认英文）：%s"
                                        % (shot, en[:80]),
                            })
                elif pos and not _has_cjk(pos):
                    params["pos_en"] = pos
        # ⚠️ 直连失败回落到本地时，必须把通道写回 params：
        #    build_prompt 内部会用 img_channel(params) 重算 image_local，
        #    params 里若还是 direct，节点 17 的开关会留在「云端」，
        #    于是本地兜底其实没生效（跑的还是云端或直接报错）。
        if stage.get("key") == "zone2" and shot is not None:
            params["img_channel"] = ch
            # remote 与 local 同属「本地 checkpoint 链路」（见 build_prompt 的说明）
            params["image_local"] = (ch in ("local", "remote"))
        prompt, doc, roles, report, errors, applied, skipped = self.build_prompt(params)
        # ⭐⭐ i2v 复用已存图片：把首帧从「重新出图」切成「读 shots/镜NNN」。
        #    不做的话，每次静转动都会再跑一遍云端出图（多花一次钱 + 覆盖已选画面）。
        #    必须在 build_prompt 之后、剪枝之前改 —— 剪枝时旧的出图链
        #    自然就不再是 Kling 的上游，会被整个丢掉。
        if stage.get("key") == "i2v" and shot is not None:
            if self._use_existing_shot_for_i2v(prompt, params, shot):
                with self.lock:
                    self.pipeline_log.append({
                        "level": "info",
                        "text": "第 %s 镜复用已存图片作为首帧（不重新出图）" % shot,
                    })
        # ⭐ 非「区一」阶段：把 csv_path 从「连到区一节点」改成字面量路径，
        #    切断「跑区二顺手重跑区一（烧钱 + 覆盖用户手改的分镜表）」这条隐式依赖。
        #    详见 detach_zone1_dependency 的说明。
        if stage.get("key") != "zone1":
            # ⭐⭐ remote 通道：先把本机分镜表推到远端，再改路径。
            #    ── 为什么必须（实测踩到，「图完全不按提示词生成」的第二个根因）
            #    `remote_csv_path()` 只是拼了个远端路径，**从来没上传过文件**。
            #    远端磁盘上那份是很久以前的旧 CSV（实测内容还是中英混杂的早期
            #    版本「Rain at night, an old bridal sedan chair… 雨夜后巷…」），
            #    用户在界面上改好的提示词根本没过去 ⇒ 出图永远是老画面。
            #    表现和「翻译没生效 / 缓存没清」一模一样，极难定位。
            if use_remote:
                self.sync_csv_to_remote(params)
                if stage.get("key") == "i2v":
                    try:
                        self.sync_refs_to_remote(params, shot=shot)
                    except WorkflowError as _e:
                        self._log(str(_e)[:200], "warn")
            self.detach_zone1_dependency(prompt, params)
            # ⭐⭐ 剥掉「示例图」参考：工作流里 #31/#32 两个 LoadImage 的默认值是
            #    ComfyUI 自带的 `example.png`（一张黑框里发光柱子的测试图）。
            #    ── 为什么必须剥（实测证据）──────────────────────────────
            #    它被接进 DramaStoryboardLoad 的 ref_image / ref_scene，
            #    节点在「本镜没指定参考图」时是**原样透传**上游 ——
            #    于是每一镜都把 example.png 喂给出图模型。
            #    图生图/参考图对画面的权重远高于文字，实测结果：
            #    提示词写「雨夜花轿」、出图却是那张发光柱子（几乎像素级相同）。
            #    这正是用户反馈的「图片不是按提示词生成的」。
            #    用户没上传定妆照时，正确的行为是**不给参考图**，而不是给示例图。
            self._drop_placeholder_refs(prompt)
        else:
            # ⭐ 「区一」是用户显式点出来的动作 ⇒ 注入一次性随机 token。
            #    不加的话连点两次会命中 ComfyUI 缓存：成功过就返回旧结果，
            #    **失败过就永远返回同一个错误、怎么点都重试不了**
            #    （实测证据见 nodes.DramaScriptToStoryboard.IS_CHANGED）。
            tok = uuid.uuid4().hex[:12]
            for _nd in prompt.values():
                if _nd.get("class_type") == "DramaScriptToStoryboard":
                    _nd.setdefault("inputs", {})["retry_token"] = tok

        # ⭐ 只保留该阶段需要的节点
        targets = resolve_stage_targets(stage, doc)
        if not targets:
            raise WorkflowError("工作流里找不到该阶段的输出节点（%s）"
                                % (stage.get("producer_types") or stage["targets"]))
        sub = prune_to_ancestors(prompt, targets)
        if not sub:
            raise WorkflowError("该阶段没有任何可执行节点")

        # ⭐⭐ 校验必须放在**剪枝之后**，只校验这次真正要提交的节点。
        #     ── 为什么（实测踩到，别再改回去）──────────────────────────
        #     工作流里所有引擎分支都接着，其中「静转动」用的是本地 LTX 模型
        #     （ltxv-2b / t5xxl）。跑「区一 · 剧本 → 分镜表」时那两个节点
        #     根本不在执行路径上，可如果在剪枝**之前**校验整份 prompt，
        #     就会因为「远端没有 ltxv-2b / t5xxl」直接拒绝执行 ——
        #     表现为「剧本到分镜生成不了」，而真实原因跟区一毫无关系。
        #     ComfyUI 自己也是只校验输出节点及其上游（见 validate_prompt）。
        errors = wfcore.validate_prompt(
            sub, self.object_info(url=str(params.get("comfy_url") or "").strip() or None),
            report["allowed_inputs"])
        blockers = wfcore.blocking(errors)
        if blockers:
            raise WorkflowError("工作流校验未通过：\n" + "\n".join(
                "#%s %s %s" % (e["node"], e["class_type"], e["detail"]) for e in blockers[:6]))

        runner = JobRunner(self.client(params), sub, doc, title,
                           # ⚠️ 用**本次任务**的地址，不是「当前设置」：
                           #    用户在任务跑到一半时改 comfy_url，
                           #    会让标签改口/产物回传连错机器。
                           str(params.get("comfy_url") or self.settings.get("comfy_url") or ""),
                           extra_data=self.comfy_extra_data(params))
        with self.lock:
            self.job = runner
        runner.start()
        while True:
            snap = runner.snapshot()
            if snap["state"] not in ("starting", "running"):
                break
            time.sleep(0.4)
        snap = runner.snapshot()
        if snap["state"] == "stopped":
            raise StageStopped()
        if snap["state"] != "done":
            raise WorkflowError(snap.get("error") or "执行失败")

        # P0-F：zone1 结束后补 people（角色设定名单 ∩ 提示词），供 autobind 稳定吃 meta
        if stage.get("key") == "zone1":
            try:
                self.ensure_shot_people(params, overwrite=False)
            except Exception as e:
                self._log(
                    "补全 shots_meta.people 失败（可稍后调 /api/refs/autobind）：%s"
                    % str(e)[:160], "warn")
            # P1-3：同口径补 scene / props（吃 settings.scenes；无设定则跳过）
            try:
                sc = (params or {}).get("scenes") or self.settings.get("scenes") or ""
                if str(sc).strip():
                    self.ensure_shot_scenes(params, overwrite=False)
            except Exception as e:
                self._log(
                    "补全 shots_meta.scene/props 失败（可稍后调 /api/scenes/extract）：%s"
                    % str(e)[:160], "warn")
            # 新镜继承全局默认生成方式
            try:
                self.ensure_shot_gen_mode_defaults(params)
            except Exception as e:
                self._log(
                    "补全 shots_meta.gen_mode 默认失败：%s" % str(e)[:160], "warn")

        # ⭐⭐ 云服务器通道：把远端产物拉回本机。
        #    ── 为什么必须有（实测踩到，别再删）─────────────────────────
        #    remote 只是「ComfyUI 在另一台机器上」，节点链路和 local 一样。
        #    但**产物落在远端磁盘**：本机读分镜产物是扫 `shots/镜NNN.*`，
        #    远端写的是它自己机器上的 output 目录 ⇒ 本机永远看不到。
        #    表现极具欺骗性：任务日志显示「全部完成」、远端 history 里
        #    status=success 且有图，可分镜卡还是旧图 / 一直「生成中」。
        #    所以跑完必须把新产物下载回来，落到与 local 完全相同的路径。
        if use_remote:
            self._pull_remote_artifacts(stage, params, shot, runner)

    def _log(self, text, level="info"):
        """往任务日志里追加一行（带锁）。

        ⚠️ 这个方法曾经**不存在**，但 `_pull_remote_artifacts` 里调用了它四次，
           于是 remote 通道每次跑完都抛 `'App' object has no attribute '_log'`
           ⇒ 回传逻辑一行都没执行，界面显示「已中止（有失败步骤）」。
           远端明明出图成功，本机却什么都拿不到。
        """
        with self.lock:
            self.pipeline_log.append({"level": level, "text": str(text)})

    # -- 旁路任务登记（side tasks）------------------------------------
    def side_task_begin(self, name, detail=""):
        """登记一个旁路任务（定妆照/场景图等同步长请求），返回任务句柄 dict。

        与 pipeline（zone 线程）互补：pipeline_state 只覆盖 run/stage 流程，
        定妆照、场景图这类「HTTP 请求内同步跑完」的任务原来完全不可见。
        """
        t = {"name": str(name or "任务"), "detail": str(detail or ""), "state": "running",
             "t0": time.time(), "t1": None, "elapsed": None, "ok": None, "err": ""}
        with self.lock:
            self.side_tasks.append(t)
            # 只留最近 12 条（运行中的永远保留）
            run = [x for x in self.side_tasks if x.get("state") == "running"]
            done = [x for x in self.side_tasks if x.get("state") != "running"][-12:]
            self.side_tasks = run + done
        return t

    def side_task_end(self, t, ok=True, err=""):
        """收尾一个旁路任务：写状态/耗时/错误，供 snapshot 展示最近结果。"""
        try:
            with self.lock:
                t["state"] = "ok" if ok else "error"
                t["ok"] = bool(ok)
                t["err"] = str(err or "")[:300]
                t["t1"] = time.time()
                t["elapsed"] = round(max(0.0, t["t1"] - t["t0"]), 1)
        except Exception:
            pass


    def _local_episode_context(self, params):
        """本机剧集目录（强制本机 root，拒绝远端 Linux 路径泄漏）。

        remote 通道会把 params["root"] 改成 /root/ComfyUI/...；若误用，
        Windows 会落到 E:\\root\\...，日志「已回传」但界面扫的剧集目录仍空，
        且 i2v 顺带 PNG 可能写进错误位置。P0-C 一律走这里。
        """
        try:
            local_settings = self._load_settings()
        except Exception:
            local_settings = dict(self.settings or {})
        local_root = (local_settings.get("root") or self.settings.get("root")
                      or DEFAULT_OUT_ROOT)
        drama = ((params or {}).get("drama_name")
                 or local_settings.get("drama_name")
                 or self.settings.get("drama_name"))
        local_params = {"root": local_root, "drama_name": drama}
        ep = os.path.normpath(self.episode_dir(local_params))
        root_n = os.path.normpath(str(local_root))
        ep_slash = ep.replace("\\", "/").lower()
        # 远端 root 泄漏到本机时的典型落点
        if (ep_slash.startswith("/root/")
                or "/root/comfyui/" in ep_slash
                or ep_slash.startswith("e:/root/")
                or "\\root\\comfyui\\" in ep.lower()):
            raise WorkflowError(
                "remote 回传路径异常（疑似远端 root 泄漏到本机）：%s —— 已拒绝写入，避免假成功/掏空错目录"
                % ep)
        try:
            if os.path.commonpath([ep, root_n]) != root_n:
                raise WorkflowError(
                    "remote 回传拒绝：剧集目录不在本机 root 下（ep=%s root=%s）"
                    % (ep, root_n))
        except ValueError:
            raise WorkflowError(
                "remote 回传拒绝：剧集目录与本机 root 不在同一盘（ep=%s root=%s）"
                % (ep, root_n))
        return local_params, ep, root_n

    def _pull_remote_artifacts(self, stage, params, shot, runner):
        """把云服务器 ComfyUI 刚生成的产物下载回本机 output 目录。

        P0-C remote 假成功 / 错路径 / 误伤 shots 修复：
        - 强制本机 root（`_local_episode_context`），拒绝 /root 泄漏落盘。
        - WS 先于 history 时主动补拉 outputs。
        - 图片→shots、视频→clips；**i2v 阶段绝不把远端 PNG 写入 shots/**
          （避免顺带重出图覆盖本机高清首帧，表现为「shots 被掏空」）。
        - 每条下载必须本机 isfile+字节+魔数；i2v/zone2 在 outs 空、
          下载 0、或 clips 无有效视频时 **raise**，禁止日志假成功。
        """
        stage_key = (stage.get("key") if isinstance(stage, dict) else None) or ""
        outs = []
        snap = {}
        try:
            th = getattr(runner, "thread", None)
            if th is not None and th.is_alive():
                th.join(timeout=3.0)
            for _ in range(12):
                snap = runner.snapshot()
                outs = snap.get("outputs") or []
                if outs:
                    break
                time.sleep(0.25)
            if not outs:
                pid = getattr(runner, "prompt_id", None) or (
                    snap.get("prompt_id") if isinstance(snap, dict) else None)
                if pid:
                    try:
                        client = getattr(runner, "client", None)
                        h = client.history(pid) if client is not None else None
                        if h and hasattr(runner, "_collect_output"):
                            for nid, node_out in (h.get("outputs") or {}).items():
                                runner._collect_output(nid, node_out)
                            outs = (runner.snapshot().get("outputs") or [])
                            if outs:
                                self._log("[remote] history 补全 outputs=%d" % len(outs), "info")
                    except Exception as e:
                        self._log("[remote] history 补拉失败：%s" % str(e)[:120], "warn")
        except Exception:
            outs = []

        if not outs:
            if stage_key == "zone0":
                self._log("区零只产出提示词文本，无图片需要回传", "info")
                return
            msg = "云服务器任务完成，但没有可回传的产物记录"
            self._log(msg, "warn")
            if stage_key in ("i2v", "zone2", "r2v", "t2v"):
                raise WorkflowError(
                    "remote 回传假成功已拦截：%s（镜%s）" % (msg, shot))
            return

        base = str(params.get("comfy_url") or self.settings.get("comfy_url") or "")
        if not base:
            if stage_key in ("i2v", "zone2", "r2v", "t2v"):
                raise WorkflowError(
                    "remote 回传假成功已拦截：缺少 comfy_url，无法 /view（镜%s）" % shot)
            return

        local_params, ep, _root_n = self._local_episode_context(params)
        default_sub = {"zone2": "shots", "i2v": "clips", "t2v": "clips",
                       "r2v": "refvid", "zone0": "characters"}.get(
            stage_key, "shots")
        got = 0
        got_paths = []
        skipped_shot_imgs = 0

        for o in outs:
            files = o.get("files") if isinstance(o, dict) else None
            if not files:
                continue
            for f in files:
                if isinstance(f, (list, tuple)):
                    fn = str(f[0] if len(f) > 0 else "") or ""
                elif isinstance(f, dict):
                    fn = str(f.get("filename") or "")
                else:
                    continue
                if not fn:
                    continue
                ext = os.path.splitext(fn)[1].lower()
                if ext not in (".png", ".jpg", ".jpeg", ".webp", ".mp4", ".webm", ".mov"):
                    continue
                # P0-C：i2v 顺带出的图不得覆盖本机 shots/
                if stage_key == "i2v" and ext in (".png", ".jpg", ".jpeg", ".webp"):
                    skipped_shot_imgs += 1
                    self._log(
                        "i2v 回传跳过图片（保护本机 shots/）：%s" % os.path.basename(fn),
                        "info")
                    continue
                if ext in (".mp4", ".webm", ".mov"):
                    subdir = "refvid" if stage_key == "r2v" else "clips"
                elif stage_key == "zone0":
                    subdir = "characters"
                else:
                    subdir = "shots" if ext in (".png", ".jpg", ".jpeg", ".webp") else default_sub
                dest_dir = os.path.join(ep, subdir)
                os.makedirs(dest_dir, exist_ok=True)
                target = os.path.normpath(
                    os.path.join(dest_dir, self._local_artifact_name(fn, ext, shot)))
                # 二次护栏：目标必须仍在本机剧集目录下
                try:
                    if os.path.commonpath([target, ep]) != ep:
                        self._log("回传拒绝越界路径：%s" % target, "warn")
                        continue
                except ValueError:
                    self._log("回传拒绝跨盘路径：%s" % target, "warn")
                    continue
                if self._download_from_comfy(base, f, target):
                    if os.path.isfile(target) and os.path.getsize(target) >= 64:
                        got += 1
                        got_paths.append(target)
                        self._log("已落盘 %s (%d bytes)" % (target, os.path.getsize(target)), "ok")
                    else:
                        self._log("回传假成功已拦截：%s 不在本机" % target, "warn")

        if skipped_shot_imgs:
            self._log(
                "i2v 已跳过 %d 张远端图片，本机 shots/ 未改动" % skipped_shot_imgs,
                "info")

        if got:
            self._log("已从云服务器回传 %d 个产物到本机 %s" % (got, ep), "ok")
        elif outs:
            self._log(
                "云服务器已出图，但回传 0 个文件 —— 请检查远端 output / 代理 /view",
                "warn")
            if stage_key in ("i2v", "zone2", "r2v", "t2v"):
                raise WorkflowError(
                    "remote 回传假成功已拦截：远端有产物但本机 %s 未落盘（镜%s）"
                    % (default_sub, shot))

        # P0-C / P0-5：i2v 必须以本机剧集 clips/镜NNN.* 有效视频为准
        if stage_key == "i2v" and shot is not None:
            ok_clip = False
            clip_hit = ""
            try:
                si = int(shot)
            except (TypeError, ValueError):
                si = None
            candidates = []
            if si is not None:
                for ext in (".mp4", ".webm", ".mov"):
                    candidates.append(
                        os.path.normpath(os.path.join(ep, "clips", "镜%03d%s" % (si, ext))))
            for pth in list(got_paths) + candidates:
                if not pth:
                    continue
                parent = os.path.basename(os.path.dirname(pth))
                if parent != "clips":
                    continue
                try:
                    if not (os.path.isfile(pth) and os.path.getsize(pth) >= 1024):
                        continue
                    with open(pth, "rb") as fh:
                        head = fh.read(64)
                    ext = os.path.splitext(pth)[1].lower()
                    if ext == ".mp4" and b"ftyp" not in head:
                        continue
                    ok_clip = True
                    clip_hit = pth
                    break
                except OSError:
                    pass
            if not ok_clip:
                raise WorkflowError(
                    "remote i2v 回传假成功已拦截：本机 clips/ 无有效视频（镜%s，ep=%s）"
                    % (shot, ep))
            self._log("i2v 真校验通过：%s" % clip_hit, "ok")

    def _local_artifact_name(self, remote_name, ext, shot):
        """远端文件名 → 本机约定名（镜NNN.ext）。

        远端 ComfyUI 的 SaveImage 前缀可能被改成 shot_001_00001_，
        而本机下游（静转动/合成/分镜卡）一律按 `镜NNN` 找文件。
        这里以**当前镜号**为准重命名，保证下游能找到。
        """
        if shot is not None:
            try:
                return "镜%03d%s" % (int(shot), ext)
            except (TypeError, ValueError):
                pass
        m = re.search(r"(\d+)", os.path.basename(remote_name))
        if m:
            return "镜%03d%s" % (int(m.group(1)), ext)
        return os.path.basename(remote_name)

    def _upload_input_to_remote(self, local_path, remote_name=None):
        """上传本机图片到远端 ComfyUI input/，返回远端文件名。"""
        p = local_path
        if not os.path.isfile(p):
            raise FileNotFoundError("upload missing: %s" % p)
        name = remote_name or os.path.basename(p)
        base = str((self._load_settings().get("comfy_url")
                    or self.settings.get("comfy_url") or "")).rstrip("/")
        if not base:
            raise RuntimeError("comfy_url empty")
        url = "%s/upload/image" % base
        bound = "DramaDesktopBoundary7MA4YWxkTrZu0gW"
        crlf = "\r\n"
        body = []
        body.append(("--%s" + crlf) % bound)
        body.append(("Content-Disposition: form-data; name=\"image\"; filename=\"%s\"" + crlf) % name)
        body.append("Content-Type: application/octet-stream" + crlf + crlf)
        body_b = [x.encode() if isinstance(x, str) else x for x in body]
        with open(p, "rb") as fh:
            body_b.append(fh.read())
        body_b.append(crlf.encode())
        # 必须先 %-format 再 encode：bytes % str 会报 %b requires bytes-like（i2v 首帧上传失败）
        body_b.append(("--%s" % bound + crlf).encode())
        body_b.append(("Content-Disposition: form-data; name=\"overwrite\"" + crlf + crlf + "true" + crlf).encode())
        body_b.append(("--%s--" % bound + crlf).encode())
        data = b"".join(body_b)
        req = urllib.request.Request(
            url, data=data,
            headers={"Content-Type": "multipart/form-data; boundary=%s" % bound},
            method="POST")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=180) as resp:
            raw = resp.read()
        try:
            info = json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            info = {}
        out_name = (info.get("name") if isinstance(info, dict) else None) or name
        self._log("[remote] 已上传首帧 %s -> input/%s" % (os.path.basename(p), out_name), "info")
        return str(out_name)

    def _download_from_comfy(self, base, f, target):
        """按 ComfyUI `/view` 约定下载单个产物。成功返回 True。

        ⚠️ remote 假成功修复：
        1) 永远绕过系统代理直接打 Comfy `/view`；
        2) 写盘后必须 isfile + 最小字节 + 粗魔数校验；
        3) `f` 兼容 dict 与 [filename, subfolder]。
        """
        try:
            if isinstance(f, (list, tuple)):
                filename = str(f[0] if len(f) > 0 else "") or ""
                subfolder = str(f[1] if len(f) > 1 else "") or ""
                ftype = str(f[2] if len(f) > 2 else "output") or "output"
            elif isinstance(f, dict):
                filename = str(f.get("filename") or "")
                subfolder = str(f.get("subfolder") or "")
                ftype = str(f.get("type") or "output")
            else:
                self._log("回传跳过：无法识别的文件描述 %r" % (type(f),), "warn")
                return False
            if ftype == "abs" or ("/" in filename.replace("\\", "/") and not subfolder):
                norm = filename.replace("\\", "/")
                filename = os.path.basename(norm)
                low = norm.lower()
                marker = "/output/"
                i = low.rfind(marker)
                if i >= 0:
                    rel = norm[i + len(marker):]
                    parts = rel.split("/")
                    if len(parts) >= 2:
                        subfolder = "/".join(parts[:-1])
                        filename = parts[-1]
                ftype = "output"
            if not filename:
                return False
            q = urllib.parse.urlencode({
                "filename": filename,
                "subfolder": subfolder,
                "type": ftype or "output",
            })
            url = "%s/view?%s" % (base.rstrip("/"), q)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url, timeout=180) as r:
                data = r.read()
            if not data or len(data) < 64:
                self._log("回传失败 %s：空/过短 (%s bytes)" % (filename, len(data or b"")), "warn")
                return False
            ext = os.path.splitext(filename)[1].lower()
            head = data[:64]
            if ext in (".mp4", ".webm", ".mov"):
                if b"ftyp" not in head and len(data) < 1024:
                    self._log("回传失败 %s：不像视频 (magic=%r)" % (filename, head[:12]), "warn")
                    return False
            elif ext == ".png" and data[:4] != bytes([0x89, 0x50, 0x4E, 0x47]):
                self._log("回传失败 %s：不像 PNG" % filename, "warn")
                return False
            elif ext in (".jpg", ".jpeg") and data[:2] != bytes([0xFF, 0xD8]):
                self._log("回传失败 %s：不像 JPEG" % filename, "warn")
                return False
            parent = os.path.dirname(target)
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp = target + ".part"
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, target)
            if not (os.path.isfile(target) and os.path.getsize(target) >= 64):
                self._log("回传假成功已拦截：落盘后文件无效 %s" % target, "warn")
                return False
            return True
        except Exception as e:
            name = ""
            try:
                if isinstance(f, dict):
                    name = f.get("filename")
                elif isinstance(f, (list, tuple)) and f:
                    name = f[0]
            except Exception:
                name = ""
            self._log("回传失败 %s：%s" % (name, str(e)[:160]), "warn")
            return False

    # -- 快照 ----------------------------------------------------------
    def snapshot(self):
        with self.lock:
            job = self.job.snapshot() if self.job else None
            step = self.job_plan[0] if self.job_plan else None
            total = self.job_plan_total
            return {
                "pipeline_state": self.pipeline_state,
                "pipeline_log": list(self.pipeline_log[-120:]),
                "job_errors": list(self.job_errors),
                # P1-2：结构化失败步骤（供 UI 一键只重试）
                "failed_steps": list(self.last_failed_steps or []),
                "step_results": list(self.job_step_results[-80:]),
                "ok_steps": sum(
                    1 for r in (self.job_step_results or [])
                    if r.get("status") == "ok"),
                "plan_left": len(self.job_plan),
                "plan_total": total,
                "plan_done": max(0, total - len(self.job_plan)),
                # ⭐ 「镜头 k/n」：总数在 start_plan 时定下，已完成 = 总数 - 队列里剩下的
                "shots_total": self.job_shots_total,
                "shots_done": max(0, self.job_shots_total - sum(
                    1 for k, _s in self.job_plan
                    if (STAGE_BY_KEY.get(k) or {}).get("loop"))),
                "current_step": ({"stage": step[0],
                                  "stage_name": STAGE_BY_KEY[step[0]]["name"],
                                  "shot": step[1] if isinstance(step[1], int) else None} if step else None),
                # 旁路任务（定妆照/场景图等同步请求）：运行中的 + 最近完成的
                "side_tasks": [dict(x) for x in (
                    [y for y in self.side_tasks if y.get("state") == "running"]
                    + [y for y in self.side_tasks if y.get("state") != "running"][-6:]
                )],
                "job": job,
            }


# ══════════════════════════════════════════════════════════════════════
# HTTP
# ══════════════════════════════════════════════════════════════════════

#: 本机主机名白名单（见 Handler._same_origin_ok）。
#  变成小写、带上短名与 FQDN；解析失败就用空集合 —— 白名单为空时只放行
#  IP 字面量与 localhost，行为与之前完全一致。
def _local_hostnames():
    import socket as _sk
    out = set()
    try:
        h = _sk.gethostname()
    except Exception:
        return frozenset()
    if h:
        out.add(h.lower())
        try:
            out.add(_sk.getfqdn(h).lower())
        except Exception:
            pass
    out.discard("")
    return frozenset(out)


_LOCAL_HOSTNAMES = _local_hostnames()


class Handler(BaseHTTPRequestHandler):
    server_version = "DramaDesk/1.0"
    app = None                                        # 由 main() 注入

    def log_message(self, fmt, *args):
        pass                                          # 静音，避免刷屏

    # -- 输出助手 ------------------------------------------------------
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError):
            pass

    def _json(self, obj, code=200):
        self._send(code, obj)

    def _err(self, msg, code=400):
        self._send(code, {"ok": False, "error": str(msg)})

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        raw = self.rfile.read(n)
        try:
            return json.loads(raw.decode("utf-8"))
        except ValueError:
            return {}

    # -- 请求来源校验（CSRF / DNS rebinding）---------------------------
    #: ⚠️ 这个服务把 13 个 API Key 原样放在 /api/settings 里，而「只监听
    #    127.0.0.1」并不能挡住两类真实攻击：
    #      · CSRF：用户访问的任意网页都能向 localhost:8760 发 POST
    #        （浏览器不拦「写」请求，只拦读响应），于是能改设置、跑任务、花钱。
    #      · DNS rebinding：攻击者把自己的域名解析到 127.0.0.1，浏览器
    #        认为同源，于是**能读到** /api/settings 的完整响应（含密钥）。
    #    两者都靠 Host 头落地：正常访问的 Host 一定是 IP 字面量或 localhost，
    #    攻击者用的是自己的域名。带 Origin 的请求再校验同源。
    def _same_origin_ok(self):
        host = (self.headers.get("Host") or "").strip()
        if not host:
            return False
        # 去掉端口，兼容 [::1]:8760 这种 IPv6 写法
        h = host
        if h.startswith("["):
            h = h[1:h.find("]")] if "]" in h else h[1:]
        elif h.count(":") == 1:
            h = h.split(":", 1)[0]
        low = h.lower()
        # ⚠️ 本机主机名要放行：用户用 `--host 0.0.0.0` 起服务后，
        #    在浏览器里敲 http://<电脑名>:8760/ 是很自然的用法，
        #    一律拒绝的话整页都是 403，看起来像「服务挂了」。
        #    主机名由本机 resolv 决定，攻击者的 rebinding 域名冒充不了。
        if low != "localhost" and low not in _LOCAL_HOSTNAMES:
            try:
                ipaddress.ip_address(h)
            except ValueError:
                return False          # 域名（含 rebinding 域名）一律拒绝
        origin = (self.headers.get("Origin") or "").strip()
        if origin and origin != "null":
            o = urllib.parse.urlparse(origin)
            if (o.hostname or "").lower() != h.lower():
                return False
        return True

    def _guard(self):
        """来源不合法时回 403 并返回 False。"""
        if self._same_origin_ok():
            return True
        self._send(403, {"ok": False,
                         "error": "拒绝跨站请求：Host/Origin 不是本机地址"})
        return False

    # -- 路由 ----------------------------------------------------------
    def do_GET(self):
        if not self._guard():
            return
        u = urllib.parse.urlparse(self.path)
        p = u.path
        q = urllib.parse.parse_qs(u.query)
        try:
            if p in ("/", "/index.html"):
                return self._static("index.html")
            if p.startswith("/ui/"):
                return self._static(p[4:])
            if p == "/api/prompts":
                return self._json(self.app.api_prompts())
            if p == "/api/bootstrap":
                return self._json(self.app.bootstrap())
            if p == "/api/curated_loras":
                # curated LoRA catalog for Resources page
                return self._json(curated_loras.curated_loras_payload())
            if p == "/api/settings":
                # GET: settings snapshot + curated_loras (POST still saves)
                try:
                    _cl = curated_loras.curated_loras()
                except Exception:
                    _cl = []
                return self._json({
                    "ok": True,
                    "settings": self.app.settings,
                    "curated_loras": _cl,
                    "count": len(_cl),
                })
            if p == "/api/job":
                return self._json(self.app.snapshot())
            if p == "/api/ping":
                ok, desc = self.app.client().ping()
                return self._json({"ok": ok, "desc": desc,
                                   "url": self.app.settings.get("comfy_url"),
                                   "data_dir": DATA_DIR,
                                   "settings_path": SETTINGS_PATH})
            if p == "/api/api_probe":                # ⭐ OpenAI 兼容接口连通性探测（生图 / 生视频，含第三方中转）。
                #    kind=img|vid|llm|tts；不传则用 settings 里已存的值。
                #    ⚠️ 只发一次 GET /models，**不产生任何计费**。
                return self._json(self.app.api_probe(
                    kind=q.get("kind", ["img"])[0],
                    base=q.get("base", [""])[0],
                    key=q.get("key", [""])[0]))
            if p == "/api/direct_img/models":
                # ⭐ 生图模型下拉：按通道拉 /models；失败也 200+ok:false，便于手填兜底
                return self._json(self.app.direct_img_models(
                    channel=q.get("channel", [""])[0],
                    base=q.get("base", [""])[0],
                    key=q.get("key", [""])[0]))
            if p == "/api/workflow/check":
                return self._json(self.app.check_workflow())
            if p == "/api/preview":
                return self._json(self.app.preview(q.get("stage", [""])[0]))
            if p == "/api/cost":
                return self._json(self.app.cost_report(
                    {"stage": q.get("stage", [""])[0],
                     "shots": (q.get("shots", ["0"])[0] or "0")}))
            if p == "/api/shots":
                return self._json(self.app.shots_payload())
            if p == "/api/llm_probe":
                # ⭐ 真发一条最小 chat 请求 —— /models 通不代表 chat 通
                #    （中转常有额外渠道校验，code 11128）。
                return self._json(self.app.llm_probe())
            if p == "/api/nts":
                return self._json(self.app.nts_report())
            if p == "/api/ref/list":
                return self._json(self.app.handle_ref_list())
            if p == "/api/refs/autobind":
                # GET 也可绑（请求不带载荷，传空 dict）
                return self._json(self.app.handle_refs_autobind({}))
            if p == "/api/assets/readiness":
                return self._json(self.app.assets_readiness({}))
            if p == "/api/preflight":
                return self._json(self.app._env_preflight())
            if p == "/api/migrate/checklist":
                return self._json({"ok": True, "markdown": self.app._migrate_checklist()})
            if p == "/api/assets/impact":
                return self._json(self.app.assets_impact())
            if p == "/api/export/pack":
                return self._json(self.app.export_episode_pack())
            if p == "/api/shots/reconcile":
                return self._json(self.app.reconcile_shots_ssot({}))
            if p == "/api/consistency":
                return self._json(self.app.consistency_report())
            if p == "/api/artifact":
                return self._artifact(q.get("path", [""])[0])
            return self._err("未知接口：%s" % p, 404)
        except WorkflowError as e:
            return self._err(e)
        except ComfyError as e:
            return self._err(e, 502)
        except Exception as e:
            return self._err("服务端异常：%s\n%s" % (e, traceback.format_exc()[-600:]), 500)

    def do_POST(self):
        if not self._guard():
            return
        p = urllib.parse.urlparse(self.path).path
        try:
            body = self._body()
            if p == "/api/settings":
                _saved = self.app.save_settings(body)
                return self._json({
                    "ok": True,
                    "settings": _saved,
                    "channel_hygiene_warns": list(getattr(self.app, "_channel_hygiene_warns", []) or []),
                })
            if p == "/api/tts/qwen/synthesize":
                return self._json(_oss_tts_synth(self.app, body or {}))
            if p == "/api/tts/qwen/clone":
                return self._json(_oss_tts_clone(self.app, body or {}))
            if p == "/api/music/music3/generate":
                return self._json(_oss_music_generate(self.app, body or {}))
            if p == "/api/direct_img/test":
                # ⭐ 生图测试：只在用户点按钮时跑 1 张小图；不在页面加载时触发
                return self._json(self.app.direct_img_test(body))
            if p == "/api/upload":
                return self._json(self.app.handle_upload(body))
            if p == "/api/script/summary":
                return self._json(self.app.script_summary(body or {}))
            if p == "/api/script/draft_prompts":
                # 预览分镜：剧本 → 可出图的画面提示词草稿（走 txt_channel/豆包，非原文塞 prompt）
                return self._json(self.app.script_draft_prompts(body or {}))
            if p == "/api/assets/readiness":
                return self._json(self.app.assets_readiness(body or {}))
            if p == "/api/characters/extract":
                # ⭐ 从剧本自动提取角色，填进「角色设定」。
                #    为什么需要：角色设定是**手填**的，换剧本后旧角色会一直留着，
                #    拆镜时把「苏晚/陆砚舟」塞进新剧本的提示词，画面必然跑偏。
                return self._json(self.app.extract_characters(
                    script=body.get("script") or "",
                    drama_name=body.get("drama_name") or "",
                    genre=body.get("genre") or "",
                    custom_genre=body.get("custom_genre") or ""))
            if p == "/api/characters/sheets":
                # ⭐⭐ 按「角色设定」生成定妆照。
                #    ── 为什么必须有这个路由（真实缺口）────────────────────
                #    `_gen_character_sheets` 早就实现了（走区二同一条出图链，
                #    四种通道全支持），但**从来没暴露成接口**，
                #    前端也就无从调用 —— 表现为「功能写了但用不上」。
                #    定妆照是跨镜角色一致性的唯一锚点：
                #    没有它，每镜都是不同的人，这正是「图与提示词不符」的一大来源。
                return self._json(self.app.generate_character_sheets(
                    characters=body.get("characters") or "",
                    names=body.get("names") or None,
                    overwrite=bool(body.get("overwrite"))))
            if p == "/api/characters/multiview":
                # P1-4：定妆 → 多视图 turnaround（opt-in；默认仍走单视图定妆）
                return self._json(self.app.generate_character_multiview(
                    characters=body.get("characters") or "",
                    names=body.get("names") or None,
                    view_mode=body.get("view_mode") or "",
                    overwrite=bool(body.get("overwrite")),
                    use_sheet_ref=body.get("use_sheet_ref", True)))
            if p == "/api/consistency/vision":
                # P1-5：Vision / 多模态一致性抽检（可 mock）
                return self._json(self.app.consistency_vision_report(body))
            if p == "/api/consistency/retry":
                # P1-5：把 Vision 未通过镜喂给 P1-2 retry_failed
                return self._json(self.app.consistency_retry_failed(body))
            if p == "/api/scenes/extract":
                # P1-3：从剧本自动提取场景 + 轻量道具槽 → 「场景设定」/ shots_meta
                return self._json(self.app.extract_scenes(
                    script=body.get("script") or "",
                    drama_name=body.get("drama_name") or "",
                    genre=body.get("genre") or "",
                    custom_genre=body.get("custom_genre") or "",
                    apply_meta=bool(body.get("apply_meta", True)),
                    use_llm=body.get("use_llm", True),
                    mock_text=body.get("mock_text") or ""))
            if p == "/api/scenes/polish":
                # 过粗场景设定 → 小云雀五段空镜板自动加细（不调 LLM）
                return self._json(self.app.polish_scenes(
                    scenes=body.get("scenes") or "",
                    force=bool(body.get("force"))))
            if p == "/api/scenes/sheets":
                # 按「场景设定」生成场景图（对齐 /api/characters/sheets）。
                return self._json(self.app.generate_scene_sheets(
                    scenes=body.get("scenes") or "",
                    names=body.get("names") or None,
                    overwrite=bool(body.get("overwrite"))))
            if p == "/api/ref/upload":
                return self._json(self.app.handle_ref_upload(body))
            if p == "/api/ref/pick_clip":
                return self._json(self.app.handle_ref_pick_clip(body))
            if p == "/api/refs/autobind":
                return self._json(self.app.handle_refs_autobind(body))
            if p == "/api/refs/rollback":
                return self._json(self.app.handle_ref_rollback(body))
            if p == "/api/refs/delete":
                return self._json(self.app.handle_ref_delete(body))
            if p == "/api/run":
                return self._json(self.app.handle_run(body))
            if p == "/api/stop":
                return self._json(self.app.handle_stop())
            if p == "/api/open":
                open_in_os(body.get("path"))
                return self._json({"ok": True})
            if p == "/api/pick_dir":
                # 输出根目录文件夹浏览（可选取消 → path=""）
                path = pick_directory(body.get("initial") or body.get("path") or "")
                return self._json({"ok": True, "path": path})
            if p == "/api/llm_chat":
                # 文案创作 AI改写 / 爆款开头（复用文本模型设定；不回显 Key）
                return self._json(self.app.llm_chat(body or {}))
            # ⭐⭐ 仙宫云（GPU 算力租赁）控制台代理。
            #    为什么走后端代理而不是前端直连：
            #      · 浏览器直连 api.xiangongyun.com 会被 CORS 拦（该接口没有
            #        Access-Control-Allow-Origin），页面里 fetch 必然失败；
            #      · 令牌留在后端 settings.json 里，不暴露给前端 JS / 页面源码；
            #      · 统一走 _build_opener，复用系统代理（国内直连偶发超时）。
            #    action 白名单制：只放行我们真正用到的几个，避免把后端变成
            #    「任意 URL 转发器」（那样等于开了一个 SSRF 口子）。
            if p == "/api/xgc":
                return self._json(self.app.xgc_call(
                    action=str(body.get("action") or ""),
                    token=str(body.get("token") or ""),
                    payload=body.get("payload") or {}))
            if p == "/api/xgc/instances":
                return self._json(self.app.xgc_instances(
                    token=str(body.get("token") or "")))
            if p == "/api/shots/apply_globals":
                return self._json(self.app.apply_shot_globals(body))
            if p == "/api/shots/promote_take":
                return self._json(self.app.promote_shot_take(body))
            if p == "/api/shots/inject_looks":
                return self._json(self.app.inject_looks_into_shots(body))
            if p == "/api/export/pack":
                return self._json(self.app.export_episode_pack(body))
            if p == "/api/shots/reconcile":
                return self._json(self.app.reconcile_shots_ssot(body))
            if p == "/api/assets/impact":
                return self._json(self.app.assets_impact(body))
            if p == "/api/shots/approve_assets":
                return self._json(self.app.approve_all_assets(body))
            if p == "/api/shots":
                return self._json(self.app.save_shots(body))
            return self._err("未知接口：%s" % p, 404)
        except WorkflowError as e:
            return self._err(e)
        except ComfyError as e:
            return self._err(e, 502)
        except Exception as e:
            return self._err("服务端异常：%s\n%s" % (e, traceback.format_exc()[-600:]), 500)

    def _static(self, rel):
        rel = rel.replace("\\", "/").lstrip("/")
        path = os.path.normpath(os.path.join(UI_DIR, rel))
        if not path.startswith(os.path.normpath(UI_DIR)) or not os.path.isfile(path):
            return self._err("静态文件不存在：%s" % rel, 404)
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        with open(path, "rb") as f:
            self._send(200, f.read(), ctype)

    def _artifact(self, path):
        """把分镜产物（图/视频/音频）回给浏览器预览。

        ⚠️ 安全：只允许读取「输出根目录」或「生图测试目录 data/img_tests」
        之下的文件，防止任意文件读取 / 路径穿越。
        """
        if not path:
            return self._err("缺少 path", 400)
        root = os.path.normpath(self.app.settings.get("root") or DEFAULT_OUT_ROOT)
        img_tests_root = os.path.normpath(os.path.join(DATA_DIR, "img_tests"))
        full = os.path.normpath(path)
        # 拒绝相对穿越：规范化后再做前缀判断
        allowed_roots = (root, img_tests_root)
        allowed = False
        for base in allowed_roots:
            if full == base or full.startswith(base + os.sep):
                allowed = True
                break
        if not allowed:
            return self._err("只允许读取输出目录内的文件", 403)
        if not os.path.isfile(full):
            return self._err("文件不存在", 404)
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        try:
            with open(full, "rb") as f:
                self._send(200, f.read(), ctype)
        except OSError as e:
            return self._err("读取失败：%s" % e, 500)


# ══════════════════════════════════════════════════════════════════════
# App 的 HTTP 层方法
# ══════════════════════════════════════════════════════════════════════

def _norm_api_base(base):
    """把用户填的 base_url 归一成「可直接拼路径」的形式。

    ⭐ 为什么需要：第三方中转站的写法千奇百怪 ——
       `https://api.openai.com`        缺 /v1
       `https://api.openai.com/v1/`    多了尾斜杠
       `https://xx.com/openai/v1`      自定义前缀（必须原样保留）
    只做两件事：去尾斜杠、**仅在完全没有路径段时**补 `/v1`。
    有路径的（含中转自定义前缀）一律不动 —— 猜错会 404。
    """
    b = str(base or "").strip().rstrip("/")
    if not b:
        return ""
    if not re.match(r"^https?://", b, re.I):
        b = "https://" + b
    # 取 scheme://host 之后的部分，判断有没有路径段
    rest = re.sub(r"^https?://[^/]+", "", b, flags=re.I)
    if not rest:
        b += "/v1"
    return b


def _system_proxy():
    """读 Windows 系统代理（Clash / v2ray 等），返回 'host:port' 或 None。

    ⭐ 为什么必须自己做：`urllib.request.urlopen` **只认环境变量**
    （HTTP_PROXY/HTTPS_PROXY），完全不读 Windows 的「Internet 选项」。
    而 Clash 这类工具默认只设系统代理、不设环境变量 ⇒
    浏览器能打开 api.openai.com，后端却 15 秒超时。
    这种「浏览器能开、程序连不上」的差异极难排查，所以显式读注册表。
    """
    # 1) 环境变量优先（用户显式设的，最可靠）
    for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        v = os.environ.get(name)
        if v:
            return v.replace("http://", "").replace("https://", "").rstrip("/")
    # 2) 退回 Windows 系统代理
    if os.name != "nt":
        return None
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
        try:
            enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
            if not enabled:
                return None
            server, _ = winreg.QueryValueEx(key, "ProxyServer")
        finally:
            winreg.CloseKey(key)
        server = str(server or "").strip()
        if not server:
            return None
        # 可能是 "host:port" 或 "http=host:port;https=host:port"
        if "=" in server:
            parts = dict(p.split("=", 1) for p in server.split(";") if "=" in p)
            server = parts.get("https") or parts.get("http") or ""
        return server.strip().rstrip("/") or None
    except Exception:
        return None




def _is_local_host(host):
    host = (host or "").lower()
    return (host in ("127.0.0.1", "localhost", "::1", "0.0.0.0")
            or host.startswith("192.168.")
            or host.startswith("10.")
            or host.startswith("172.16.") or host.startswith("172.17.")
            or host.startswith("172.18.") or host.startswith("172.19."))


# 官方大陆 API（豆包方舟 / 即梦 / 可灵 / Liblib）走直连，不经 Clash 等系统代理。
# 实测：预览画面提示词卡在 0/N，是因为 8760 把 ark.cn-beijing.volces.com
# 送进 127.0.0.1:7897（verge-mihomo），CONNECT 挂住，urllib 要等满 timeout
# 才失败，代理失败回直连的逻辑根本触发不了。
_OFFICIAL_DIRECT_HOST_SUFFIXES = (
    "volces.com",
    "volcengineapi.com",
    "volcengine.com",
    "klingai.com",
    "liblibai.cloud",
    "liblib.art",
    "aiznt.com",
    "aliyuncs.com",
    "maas.aliyuncs.com",
    "minimax.cn",
    "minimaxi.com",
    "minimax.io",
)


def _bypass_proxy_host(host):
    """True = 必须直连，禁止走系统代理。"""
    h = (host or "").lower().rstrip(".")
    if not h:
        return False
    if _is_local_host(h):
        return True
    for suffix in _OFFICIAL_DIRECT_HOST_SUFFIXES:
        if h == suffix or h.endswith("." + suffix):
            return True
    return False


def _proxy_fail_should_retry_direct(exc):
    """系统代理（Clash 等）对部分 HTTPS 中转会 SSL EOF / tunnel 失败；直连往往可用。"""
    msg = str(exc or "").lower()
    needles = (
        "unexpected_eof_while_reading",
        "eof occurred in violation of protocol",
        "wrong version number",
        "ssl:",
        "certificate",
        "connection reset",
        "tunnel connection failed",
        "cannot connect to proxy",
        "timed out",
        "timeout",
        "10054",
        "10060",
        "remote end closed",
        "connection aborted",
        "without response",
        "broken pipe",
        "connection refused",
    )
    return any(n in msg for n in needles)


def _urlopen_via_proxy_fallback(req, timeout=30, url=None):
    """先按 _build_opener（可能走系统代理）打开；代理 SSL/隧道失败则直连重试一次。

    实测：codex.141391.xyz 经 127.0.0.1:7897 → SSL UNEXPECTED_EOF；直连 2s 内 200+/models。
    PowerShell/浏览器通、Python 经代理挂，正是这个坑。
    """
    target = url or getattr(req, "full_url", None) or ""
    host = (urllib.parse.urlparse(target).hostname or "").lower()
    proxy = _system_proxy()
    # 官方 API / 本机地址：直接绕过代理，避免 Clash 挂死把整个预览卡住。
    if _bypass_proxy_host(host) or not proxy:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(req, timeout=timeout)
    opener = _build_opener(target)
    try:
        return opener.open(req, timeout=timeout)
    except Exception as e:
        if not _proxy_fail_should_retry_direct(e):
            raise
        try:
            print("[http] proxy %s failed (%s); retry direct → %s"
                  % (proxy, type(e).__name__, target[:120]))
        except Exception:
            pass
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return direct.open(req, timeout=timeout)


def _build_opener(url):
    """按目标 URL 决定走不走代理。

    ⚠️ 本地/内网地址（127.0.0.1 / localhost / 192.168.x）**必须绕过代理** ——
    否则把本地 mock 也塞给 Clash，会得到一个莫名其妙的 502。
    """
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if _bypass_proxy_host(host):
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))
    proxy = _system_proxy()
    if proxy:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": "http://" + proxy,
                                         "https": "http://" + proxy}))
    return urllib.request.build_opener()


# ══════════════════════════════════════════════════════════════════════
# 直连出图（OpenAI 兼容 /images/generations）
#   ⭐ 为什么要有这条路：ComfyUI 工作流里那 6 个「云端出图」节点
#      （Gemini / Seedream / Flux / Krea / GPT-Image / Grok）**全都走
#      Comfy 官方通道、全都扣 Comfy 额度**。用户填了自己的中转站后，
#      仍然会看到「本次会跑 1 个云端计费节点」并真的扣费 —— 因为他填的
#      地址从来没有被用上。
#   这里实现「绕过 ComfyUI、直接调中转站出图」，产物写到与 ComfyUI
#   完全相同的路径与文件名（shots/镜NNN.png），下游（静转动/合成）
#   无感，一行都不用改。
# ══════════════════════════════════════════════════════════════════════

def _safe_dir_name(name, limit=60):
    """把剧名清成可安全当目录名的一段文本 —— 与 nodes.sanitize 规则保持一致。

    ⚠️ 两边规则必须一模一样：节点侧用 sanitize() 建目录，
       桌面端若用别的规则算路径，就会出现「写在一个目录、读在另一个目录」，
       表现为「分镜表明明生成了却读不到」。
    """
    s = re.sub(r'[\\/:*?"<>|\r\n\t]', "", str(name or ""))
    s = s.replace("..", "").strip().strip(".")[:limit]
    return s or "我的漫剧"


def _img_direct_ready(s):
    """直连出图**配置是否填齐**（不含「用户是否选择」）。

    ⚠️ 这里刻意**不看** img_direct_off：那是「用户选择」，由 img_channel()
       统一裁决。以前把它混进这里，导致「通道判定」和「可用性判定」缠在一起，
       界面上出现「已填齐但显示已关闭」这种自相矛盾的状态。
    """
    return bool(str(s.get("img_api_base") or "").strip()
                and str(s.get("img_api_key") or "").strip()
                and str(s.get("img_api_model") or "").strip())


def _vid_direct_ready(s):
    """生视频直连**配置是否填齐**（不含开关）。"""
    return bool(str(s.get("vid_api_base") or "").strip()
                and str(s.get("vid_api_key") or "").strip()
                and str(s.get("vid_api_model") or "").strip())


def _vid_direct_active(s):
    """用户显式开启且配置齐 —— bootstrap / 执行共用。"""
    s = s or {}
    return bool(s.get("vid_direct_enable")) and _vid_direct_ready(s)


#: 出图通道 → 中文名（界面与日志共用，避免两处文案不一致）
IMG_CHANNELS = {
    "cloud": "ComfyUI 云端厂商",
    "local": "本地 Checkpoint",
    "direct": "直连中转站",
    # ⭐ 云服务器 ComfyUI：租来的 GPU 上跑的那台 ComfyUI。
    #    与 cloud 的区别是「花谁的钱」：
    #      cloud  = 按次调用 Comfy 官方 Partner 节点，扣 Comfy 额度；
    #      remote = 调用你自己租的机器（仙宫云），按**开机时长**计费，
    #               Comfy 额度一分不扣。
    #    ⚠️ 它本质就是「本地出图」，只是 ComfyUI 不在 127.0.0.1 而在远端，
    #       所以出图节点链路完全一样（走 checkpoint），只有 comfy_url 不同。
    "remote": "云服务器 ComfyUI",
    "doubao": "豆包 Seedream",  # DOUBAO_ARK_CHANNEL_V1
    "jimeng": "即梦官方",  # JIMENG_OFFICIAL_CHANNEL_V1
    "liblib": "LiblibAI",  # LIBLIB_OFFICIAL_CHANNEL_V1
    "qwen_image": "Qwen-Image 2.1",  # QWEN_IMAGE_21_CHANNEL_V1
}

VIDEO_CHANNELS = {
    "local": "本地 Wan/LTX",
    "remote": "仙宫云 Wan/LTX",
    "doubao": "豆包 Seedance",
    "kling": "可灵官方",
    "jimeng": "即梦官方",
    "cloud": "Comfy 云端 Kling等",
    "vid_direct": "直连中转站",
    "minimax_h3": "MiniMax H3",  # MINIMAX_H3_CHANNEL_V1
}


#: 文本分析通道（剧本→分镜 / 区零辅助解析）。与出图通道独立，按需选择，禁止静默写死只走一端。
TXT_CHANNELS = {
    "direct": "OpenAI 兼容中转",
    "doubao": "豆包 Seed Evolving",
    "deepseek": "DeepSeek",
    "mock": "空跑（不调模型）",
}



def txt_channel(s):
    """裁决文本分析实际通道。返回 (channel, reason)。

    只报告可用性；缺配置时仍返回用户所选通道 + 原因，不静默改道到另一家。
    空跑 mock 永远可用。zone1 读的是 llm_* 字段，切换通道时由 save_settings 同步模板。
    """
    s = s or {}
    want = str(s.get("txt_channel") or s.get("llm_provider") or "").strip().lower()
    if want not in TXT_CHANNELS:
        base = str(s.get("llm_base_url") or "").lower()
        if s.get("mock"):
            want = "mock"
        elif "volces.com" in base or "doubao" in str(s.get("llm_provider") or "").lower():
            want = "doubao"
        elif "deepseek" in base or "deepseek" in str(s.get("llm_model") or "").lower():
            want = "deepseek"
        else:
            want = "direct"
    if want == "mock":
        return "mock", ""
    if want == "doubao":
        if not (str(s.get("llm_api_key") or "").strip() or str(s.get("doubao_api_key") or "").strip()):
            if not s.get("doubao_dry_run") and not s.get("mock"):
                return want, "豆包文本通道缺 API Key（llm_api_key / doubao_api_key）"
        return want, ""
    if want == "deepseek":
        if not str(s.get("llm_api_key") or "").strip() and not s.get("mock"):
            return want, "DeepSeek 文本通道缺 llm_api_key"
        return want, ""
    # direct = OpenAI 兼容中转
    if not str(s.get("llm_base_url") or "").strip() or not str(s.get("llm_model") or "").strip():
        if not s.get("mock"):
            return want, "中转文本通道缺 llm_base_url / llm_model"
    if not str(s.get("llm_api_key") or "").strip() and not s.get("mock"):
        return want, "中转文本通道缺 llm_api_key"
    return want, ""



# DeepSeek API 模型名白名单与别名（2026-11：官方/兼容端仅接受 deepseek-flash / deepseek-v4-pro）
DEEPSEEK_ALLOWED_MODELS = ("deepseek-flash", "deepseek-v4-pro")
DEEPSEEK_MODEL_ALIASES = {
    "deepseek-v4.1-flash": "deepseek-flash",
    "deepseek-v4.1": "deepseek-flash",
    "deepseek-chat": "deepseek-flash",
    "deepseek-reasoner": "deepseek-v4-pro",
    "deepseek-v3": "deepseek-flash",
    "deepseek-v3-flash": "deepseek-flash",
}


def sanitize_llm_model(s):
    """就地纠正过期/错误的 llm_model；返回中文 warn 列表（不含密钥）。

    主要修 DeepSeek：settings 里常见 deepseek-v4.1-flash，但 API 只认
    deepseek-flash / deepseek-v4-pro，否则拆镜 HTTP 400。
    """
    warns = []
    s = s if isinstance(s, dict) else {}
    raw = str(s.get("llm_model") or "").strip()
    if not raw:
        return warns
    low = raw.lower()
    base = str(s.get("llm_base_url") or "").lower()
    ch = str(s.get("txt_channel") or s.get("llm_provider") or "").strip().lower()
    is_ds = (
        ch == "deepseek"
        or "deepseek" in base
        or low.startswith("deepseek")
    )
    if not is_ds:
        return warns
    mapped = DEEPSEEK_MODEL_ALIASES.get(low) or DEEPSEEK_MODEL_ALIASES.get(raw)
    if mapped and mapped != raw:
        s["llm_model"] = mapped
        warns.append("文本模型已从 %s 纠正为 %s（DeepSeek API 白名单）" % (raw, mapped))
        return warns
    if low not in DEEPSEEK_ALLOWED_MODELS and low.startswith("deepseek"):
        # 未知 deepseek-*：含 flash 走 flash，含 pro/reasoner 走 pro，其余 flash
        if "pro" in low or "reasoner" in low:
            mapped = "deepseek-v4-pro"
        else:
            mapped = "deepseek-flash"
        if mapped != raw:
            s["llm_model"] = mapped
            warns.append("文本模型已从 %s 纠正为 %s（DeepSeek API 白名单）" % (raw, mapped))
    return warns


def sanitize_img_model_fields(s):
    """remote/local 通道下清掉云端 API 模型名（如 gpt-image-*），避免分镜条误显。"""
    warns = []
    s = s if isinstance(s, dict) else {}
    ch = str(s.get("img_channel") or "").strip().lower()
    api_m = str(s.get("img_api_model") or "").strip()
    if ch in ("remote", "local") and api_m:
        low = api_m.lower()
        if low.startswith("gpt-image") or low.startswith("gemini") or "/" in api_m and not api_m.endswith((".safetensors", ".ckpt", ".pt", ".pth", ".gguf")):
            s["img_api_model"] = ""
            warns.append("出图通道为 %s，已清空云端 img_api_model=%s（分镜条改显 ckpt）" % (ch, api_m))
    return warns


def apply_txt_channel_template(settings, channel):
    """按所选文本通道写入 llm_* 模板；不抹掉用户已填 Key（除非从豆包复用）。"""
    s = settings
    ch = str(channel or "").strip().lower()
    if ch not in TXT_CHANNELS:
        return s
    s["txt_channel"] = ch
    s["llm_provider"] = ch
    if ch == "mock":
        s["mock"] = True
        return s
    s["mock"] = False
    if ch == "doubao":
        s["llm_base_url"] = str(s.get("doubao_base_url") or "https://ark.cn-beijing.volces.com/api/v3")
        s["llm_model"] = str(s.get("doubao_llm_model") or s.get("llm_model") or "")
        dk = str(s.get("doubao_api_key") or "").strip()
        if dk and not str(s.get("llm_api_key") or "").strip():
            s["llm_api_key"] = dk
    elif ch == "deepseek":
        s["llm_base_url"] = "https://api.deepseek.com/v1"
        if not str(s.get("llm_model") or "").strip() or "ep-" in str(s.get("llm_model") or ""):
            s["llm_model"] = "deepseek-flash"
        sanitize_llm_model(s)
    # direct：保留用户现有 llm_base_url / llm_model / llm_api_key
    return s




def _is_local_host_url(url):
    """url 是否指向本机（127.0.0.1 / localhost / ::1 …）。

    ⭐ 用于识别「选了云服务器通道，但地址其实还是本机」这种静默错误。
       不抛异常：解析不了就当作「不是本机」，交给真正的连接错误去报。
    """
    try:
        import urllib.parse as _up
        raw = str(url or "").strip()
        if not raw:
            return False
        if "://" not in raw:
            raw = "http://" + raw
        host = (_up.urlparse(raw).hostname or "").lower()
        # ⚠️ IPv6 的 hostname 可能带方括号（`[::1]`），去掉再比，
        #    否则 http://[::1]:8188 会被当成公网地址放过去。
        host = host.strip("[]")
        return host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") \
            or host.endswith(".localhost")
    except Exception:
        return False


def img_channel(s):
    """裁决**这一镜实际会走哪条出图通道**。返回 (channel, reason)。

    ⭐ 唯一真值来源：`_run_stage`、`cost_report`、bootstrap 都必须调它。
       以前这三处各写一套条件，结果「界面说不计费、实际扣 Comfy 额度」
       和「选了本地却在偷偷调中转」都发生过（各一次）。
    ⚠️ 用户选了 direct 但配置不齐时**保持 direct 并给出原因**，
       由调用方拦截并提示去模型配置补模型名；不得静默改道 Comfy / 仙宫云。
    """
    s = s or {}
    want = str(s.get("img_channel") or "").strip().lower()

    # 兼容旧配置：没有 img_channel 字段时从两个布尔开关推导，
    # 保证升级上来的人行为不变。
    if want not in IMG_CHANNELS:
        if s.get("image_local"):
            want = "local"
        elif s.get("img_direct_off") or not _img_direct_ready(s):
            want = "cloud"
        else:
            want = "direct"

    if want == "local":
        return "local", ""
    # ⭐ 云服务器：和 local 走同一套节点链路（checkpoint），
    #    区别只在 comfy_url 指向远端。缺地址时明确回落 local 并说明原因，
    #    而不是静默按 remote 跑（那样会连不上、报一堆看不懂的错）。
    if want == "remote":
        if not str(s.get("comfy_url") or "").strip():
            return "local", "云服务器通道缺 ComfyUI 地址（comfy_url），已回落到本机"
        # ⚠️ 地址指向本机时**仍然返回 remote**（配置本身合法，不该偷偷改道），
        #    但要给出原因让界面显式警告。真实踩过：用户选了云服务器、
        #    地址栏却留着默认的 127.0.0.1，结果在本机 CPU 上跑 SDXL，
        #    慢到卡死且不报错 —— 他完全不知道「云服务器」其实是自己这台。
        if _is_local_host_url(s.get("comfy_url")):
            return "remote", ("云服务器通道的地址指向本机（%s）—— "
                              "实际仍在本机出图，不是远端 GPU。"
                              % s.get("comfy_url"))
        return "remote", ""
    if want == "direct":
        if not _img_direct_ready(s):
            # 用户明确选了中转：缺模型名/地址/Key 时不得回落到 Comfy / 仙宫云
            return "direct", (
                "直连中转站未配置完整（需同时填写接口地址、Key、模型名），未回落到 Comfy / 仙宫云。"
                "请到系统设置 → 模型配置，在「生图 · OpenAI 兼容接口」补上模型名并保存。"
            )
        return "direct", ""
    # DOUBAO_ARK_CHANNEL_V1
    if want == "doubao":
        if not doubao.key_ready(s) and not doubao.cfg(s).get("dry_run"):
            return "cloud", "豆包通道缺 API Key，已回落到 ComfyUI 云端（避免空跑）"
        return "doubao", ""
    # JIMENG_OFFICIAL_CHANNEL_V1 —— 缺 Key 显式回落（通道卫生，不静默卡死）
    if want == "jimeng":
        if not jimeng.key_ready(s) and not jimeng.cfg(s).get("dry_run"):
            if _img_direct_ready(s):
                return "direct", "即梦通道缺 AccessKey/SecretKey，已回落到直连中转站"
            return "local", "即梦通道缺 AccessKey/SecretKey，已回落到本地 Checkpoint"
        return "jimeng", ""
    # LIBLIB_OFFICIAL_CHANNEL_V1 —— 缺 Key 显式回落（通道卫生）
    if want == "liblib":
        if not liblib.key_ready(s) and not liblib.cfg(s).get("dry_run"):
            if _img_direct_ready(s):
                return "direct", "Liblib 通道缺 AccessKey/SecretKey，已回落到直连中转站"
            return "local", "Liblib 通道缺 AccessKey/SecretKey，已回落到本地 Checkpoint"
        return "liblib", ""
    # QWEN_IMAGE_21_CHANNEL_V1 —— 缺 Key/本地地址不改道，由运行期给出中文报错
    if want == "qwen_image":
        if not qwen_image.key_ready(s) and not qwen_image.cfg(s).get("dry_run"):
            return "qwen_image", qwen_image.MISSING_KEY
        return "qwen_image", ""
    return "cloud", ""



def video_channel(s):
    """裁决生视频通道。返回 (channel, reason)。DOUBAO_ARK_CHANNEL_V1"""
    s = s or {}
    want = str(s.get("video_channel") or "").strip().lower()
    if want in VIDEO_CHANNELS:
        if want == "doubao":
            if not doubao.key_ready(s) and not doubao.cfg(s).get("dry_run"):
                return "local", "豆包生视频缺 API Key，已回落到本地 Wan/LTX"
            return "doubao", ""
        if want == "kling":
            if not kling.key_ready(s) and not kling.cfg(s).get("dry_run"):
                return "local", "可灵通道缺 AccessKey/SecretKey（或 API Key），已回落到本地 Wan/LTX"
            return "kling", ""
        if want == "jimeng":
            if not jimeng.key_ready(s) and not jimeng.cfg(s).get("dry_run"):
                return "local", "即梦视频通道缺 AccessKey/SecretKey，已回落到本地 Wan/LTX"
            return "jimeng", ""
        if want == "minimax_h3":
            if not minimax_h3.key_ready(s) and not minimax_h3.cfg(s).get("dry_run"):
                return "minimax_h3", minimax_h3.MISSING_KEY
            return "minimax_h3", ""
        if want == "vid_direct":
            if not _vid_direct_active(s):
                return ("cloud" if not s.get("video_local") else "local",
                        "生视频直连未启用或缺配置")
            return "vid_direct", ""
        if want == "remote":
            if not str(s.get("comfy_url") or "").strip():
                return "local", "仙宫云生视频缺 comfy_url，已回落本地"
            return "remote", ""
        return want, ""
    if s.get("video_local"):
        if str(s.get("comfy_url") or "").strip() and not _is_local_host_url(s.get("comfy_url")):
            return "remote", ""
        return "local", ""
    if _vid_direct_active(s):
        return "vid_direct", ""
    return "cloud", ""



def sanitize_official_channels(s):
    """通道卫生：官方可灵/即梦/Liblib 缺 Key 时显式回落，避免 settings 卡在不可跑通道。

    就地修改 s；返回中文 warn 列表（**绝不**包含密钥原文）。
    回落偏好：出图 → direct（齐）否则 local；出视频 → local（Comfy Wan/LTX）。
    dry_run / mock 视为可用，不回落。
    """
    warns = []
    s = s if isinstance(s, dict) else {}
    vc = str(s.get("video_channel") or "").strip().lower()
    if vc == "kling":
        if not kling.key_ready(s) and not kling.cfg(s).get("dry_run") and not s.get("mock"):
            s["video_channel"] = "local"
            s["video_local"] = True
            warns.append(
                "可灵官方未配置 AccessKey/SecretKey（或 API Key），已回落到本地 Wan/LTX。"
                "请到设置填写后再选可灵。"
            )
    elif vc == "jimeng":
        if not jimeng.key_ready(s) and not jimeng.cfg(s).get("dry_run") and not s.get("mock"):
            s["video_channel"] = "local"
            s["video_local"] = True
            warns.append(
                "即梦官方（视频）未配置 AccessKey/SecretKey，已回落到本地 Wan/LTX。"
                "请到设置填写后再选即梦。"
            )
    ic = str(s.get("img_channel") or "").strip().lower()
    if ic == "jimeng":
        if not jimeng.key_ready(s) and not jimeng.cfg(s).get("dry_run") and not s.get("mock"):
            if _img_direct_ready(s):
                s["img_channel"] = "direct"
                s["image_local"] = False
                s["img_direct_off"] = False
                fb = "直连中转站"
            else:
                s["img_channel"] = "local"
                s["image_local"] = True
                s["img_direct_off"] = True
                fb = "本地 Checkpoint"
            warns.append(
                "即梦官方（出图）未配置 AccessKey/SecretKey，已回落到%s。"
                "请到设置填写后再选即梦。" % fb
            )
    elif ic == "liblib":
        if not liblib.key_ready(s) and not liblib.cfg(s).get("dry_run") and not s.get("mock"):
            if _img_direct_ready(s):
                s["img_channel"] = "direct"
                s["image_local"] = False
                s["img_direct_off"] = False
                fb = "直连中转站"
            else:
                s["img_channel"] = "local"
                s["image_local"] = True
                s["img_direct_off"] = True
                fb = "本地 Checkpoint"
            warns.append(
                "LiblibAI 未配置 AccessKey/SecretKey，已回落到%s。"
                "请到设置填写后再选 Liblib。" % fb
            )
    return warns


def _file_to_data_url(path):
    import base64
    p = str(path or "")
    if not p or not os.path.isfile(p):
        return None
    ext = os.path.splitext(p)[1].lower().lstrip(".") or "png"
    if ext == "jpg":
        ext = "jpeg"
    with open(p, "rb") as f:
        raw = f.read()
    return "data:image/%s;base64,%s" % (ext, base64.b64encode(raw).decode("ascii"))


def _run_zone2_doubao(self, shot):
    """区二豆包 Seedream 分支。DOUBAO_ARK_CHANNEL_V1"""
    params = dict(self.job_params or self.settings)
    csvp = self.csv_path(params)
    ep = self.episode_dir(params)
    shots_dir = os.path.join(ep, "shots")
    row = _shot_row_for(csvp, shot)
    if not row:
        raise WorkflowError("分镜表里没有第 %s 镜（%s）" % (shot, csvp))
    prompt = _shot_prompt_for(
        row,
        params.get("style_preset"),
        params.get("style"),
        params.get("consistency_anchor") or "",
    )
    if not prompt:
        raise WorkflowError("第 %s 镜没有画面提示词，先在分镜工作台补上" % shot)
    # Phase C：与直连共用 resolve_direct_size；Seedream 接受 WxH 或 2K 档
    try:
        meta_all = storyboard.read_meta(csvp) or {}
    except Exception:
        meta_all = {}
    slot = {}
    for key in (str(int(shot)), str(shot), "%03d" % int(shot)):
        if isinstance(meta_all.get(key), dict):
            slot = meta_all.get(key) or {}
            break
    try:
        prompt = _gate_prompt_person_action(self, params, prompt, shot=shot, slot=slot, force=True)
        try:
            prompt = stylepacks.inject_style_trigger(prompt, params)
        except Exception:
            pass

    except Exception as _pa_e:
        try:
            self._log("person_action_gate 跳过：%s" % str(_pa_e)[:120], "warn")
        except Exception:
            pass
    size, aspect = resolve_direct_size(params, slot)
    # Phase-1：参考 + t2i → 本跑记 auto_i2i（Seedream 仍走文生图 API，但日志对齐产品意图）
    gen_mode = str(slot.get("gen_mode") or "t2i").strip().lower() or "t2i"
    has_refs = _shot_has_refs(slot)
    if has_refs and gen_mode == "t2i":
        with self.lock:
            self.pipeline_log.append({
                "level": "warn",
                "text": "auto_i2i_because_refs（豆包：有参考且 gen_mode=t2i → 本跑记 i2i；Seedream 仍走 generations）",
            })
        gen_mode = "i2i"
    if slot.get("negative_prompt"):
        params["negative_prompt"] = slot.get("negative_prompt")
    seed = _resolve_img_seed(params, slot)
    neg = str(params.get("negative_prompt") or "").strip()
    with self.lock:
        self.pipeline_log.append({
            "level": "info",
            "text": "豆包出图 size=%s aspect=%s seed=%s gen_mode=%s (resolve_direct_size)"
                    % (size, aspect, seed, gen_mode),
        })
    try:
        raw = doubao.generate_image(params, prompt, size=size, seed=seed, negative_prompt=neg)
    except Exception as e:
        # 若中转拒 WxH，回退 2K 再试一次
        msg = str(e)
        if size and size != "2K" and ("size" in msg.lower() or "invalid" in msg.lower()):
            try:
                raw = doubao.generate_image(params, prompt, size="2K", seed=seed, negative_prompt=neg)
            except Exception as e2:
                raise WorkflowError("豆包 Seedream 出图失败（第 %s 镜）：%s" % (shot, e2))
        else:
            raise WorkflowError("豆包 Seedream 出图失败（第 %s 镜）：%s" % (shot, e))
    dst = _save_image_bytes(raw, os.path.join(shots_dir, "镜%03d" % int(shot)))
    return dst


def _run_i2v_doubao(self, shot):
    """静转动 · 豆包 Seedance。DOUBAO_ARK_CHANNEL_V1"""
    params = dict(self.job_params or self.settings)
    csvp = self.csv_path(params)
    ep = self.episode_dir(params)
    clips_dir = os.path.join(ep, "clips")
    shots_dir = os.path.join(ep, "shots")
    row = _shot_row_for(csvp, shot)
    prompt = ""
    if row:
        prompt = _shot_prompt_for(
            row,
            params.get("style_preset"),
            params.get("style"),
            params.get("consistency_anchor") or "",
        ) or str(row.get("画面描述") or row.get("prompt") or "")
    if not prompt:
        prompt = "漫剧镜头 %s" % shot
    img = None
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        cand = os.path.join(shots_dir, "镜%03d%s" % (int(shot), ext))
        if os.path.isfile(cand):
            img = cand
            break
    data_url = _file_to_data_url(img) if img else None
    # Phase-2：镜级 vid_duration 覆盖全局
    slot = {}
    try:
        slot = storyboard.read_meta(csvp).get(str(int(shot))) or {}
    except Exception:
        slot = {}
    try:
        prompt = _gate_prompt_person_action(self, params, prompt, shot=shot, slot=slot, force=True)
        try:
            prompt = stylepacks.inject_style_trigger(prompt, params)
        except Exception:
            pass

    except Exception:
        pass
    dur = 5
    try:
        _dv = slot.get("vid_duration") if isinstance(slot, dict) else None
        dur = int(float(str(_dv or params.get("vid_duration") or params.get("i2v_v2_duration") or 5)))
    except Exception:
        dur = 5
    vseed = _resolve_vid_seed(params, slot if isinstance(slot, dict) else None)
    fps, nframes, motion, camfix = _resolve_vid_motion(params, slot if isinstance(slot, dict) else None)
    with self.lock:
        self.pipeline_log.append({
            "level": "info",
            "text": ("豆包 Seedance vid_seed=%s duration=%s fps=%s frames=%s motion=%s camera_fixed=%s"
                     "（方舟若无 fps/motion 字段则仅日志）"
                     % (vseed, dur, fps, nframes, motion, camfix)),
        })
    try:
        # 日志已打印 fps/frames/motion；Seedance i2v 不认 frames，故不传可选运动字段。
        raw = doubao.generate_video(
            params, prompt, image_url=data_url, duration=dur, seed=vseed)
    except Exception as e:
        raise WorkflowError("豆包 Seedance 生视频失败（第 %s 镜）：%s" % (shot, e))
    dst = _save_video_bytes(raw, os.path.join(clips_dir, "镜%03d" % int(shot)))
    return dst


def _run_i2v_kling(self, shot):
    """静转动 · 可灵官方 image2video。KLING_OFFICIAL_CHANNEL_V1"""
    params = dict(self.job_params or self.settings)
    csvp = self.csv_path(params)
    ep = self.episode_dir(params)
    clips_dir = os.path.join(ep, "clips")
    shots_dir = os.path.join(ep, "shots")
    row = _shot_row_for(csvp, shot)
    prompt = ""
    if row:
        prompt = _shot_prompt_for(
            row,
            params.get("style_preset"),
            params.get("style"),
            params.get("consistency_anchor") or "",
        ) or str(row.get("画面描述") or row.get("prompt") or "")
    if not prompt:
        prompt = "漫剧镜头 %s" % shot
    img = None
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        cand = os.path.join(shots_dir, "镜%03d%s" % (int(shot), ext))
        if os.path.isfile(cand):
            img = cand
            break
    if not img:
        raise WorkflowError(
            "可灵图生视频需要已存分镜图作为首帧（shots/镜%03d.*）。\n"
            "→ 先跑「区二 · 逐镜出图」。" % int(shot))
    slot = {}
    try:
        slot = storyboard.read_meta(csvp).get(str(int(shot))) or {}
    except Exception:
        slot = {}
    try:
        prompt = _gate_prompt_person_action(self, params, prompt, shot=shot, slot=slot, force=True)
        try:
            prompt = stylepacks.inject_style_trigger(prompt, params)
        except Exception:
            pass
    except Exception:
        pass
    dur = str(params.get("kling_duration") or params.get("vid_duration") or "5").strip()
    try:
        _dv = slot.get("vid_duration") if isinstance(slot, dict) else None
        if _dv is not None and str(_dv).strip():
            di = int(float(str(_dv)))
            dur = "10" if di >= 8 else "5"
    except Exception:
        pass
    if dur not in ("5", "10"):
        try:
            di = int(float(dur))
            dur = "10" if di >= 8 else "5"
        except Exception:
            dur = "5"
    mode = str(params.get("kling_mode") or "std").strip().lower() or "std"
    model = str(params.get("kling_model") or "kling-v1-6").strip() or "kling-v1-6"
    with self.lock:
        self.pipeline_log.append({
            "level": "info",
            "text": ("可灵官方 i2v model=%s mode=%s duration=%s image=%s"
                     % (model, mode, dur, os.path.basename(img))),
        })
    try:
        raw = kling.generate_i2v(
            params, img, prompt=prompt, model_name=model, mode=mode, duration=dur)
    except Exception as e:
        raise WorkflowError("可灵官方生视频失败（第 %s 镜）：%s" % (shot, e))
    dst = _save_video_bytes(raw, os.path.join(clips_dir, "镜%03d" % int(shot)))
    return dst



def _run_zone2_jimeng(self, shot):
    """区二即梦官方文生图。JIMENG_OFFICIAL_CHANNEL_V1"""
    params = dict(self.job_params or self.settings)
    csvp = self.csv_path(params)
    ep = self.episode_dir(params)
    shots_dir = os.path.join(ep, "shots")
    row = _shot_row_for(csvp, shot)
    if not row:
        raise WorkflowError("分镜表里没有第 %s 镜（%s）" % (shot, csvp))
    prompt = _shot_prompt_for(
        row,
        params.get("style_preset"),
        params.get("style"),
        params.get("consistency_anchor") or "",
    )
    if not prompt:
        raise WorkflowError("第 %s 镜没有画面提示词，先在分镜工作台补上" % shot)
    try:
        meta_all = storyboard.read_meta(csvp) or {}
    except Exception:
        meta_all = {}
    slot = {}
    for key in (str(int(shot)), str(shot), "%03d" % int(shot)):
        if isinstance(meta_all.get(key), dict):
            slot = meta_all.get(key) or {}
            break
    try:
        prompt = _gate_prompt_person_action(self, params, prompt, shot=shot, slot=slot, force=True)
        try:
            prompt = stylepacks.inject_style_trigger(prompt, params)
        except Exception:
            pass
    except Exception as _pa_e:
        try:
            self._log("person_action_gate 跳过：%s" % str(_pa_e)[:120], "warn")
        except Exception:
            pass
    size, aspect = resolve_direct_size(params, slot)
    seed = _resolve_img_seed(params, slot)
    neg = str(params.get("negative_prompt") or slot.get("negative_prompt") or "").strip()
    rk = str(params.get("jimeng_img_req_key") or "jimeng_t2i_v40").strip() or "jimeng_t2i_v40"
    with self.lock:
        self.pipeline_log.append({
            "level": "info",
            "text": "即梦官方出图 req_key=%s size=%s aspect=%s seed=%s"
                    % (rk, size, aspect, seed),
        })
    try:
        raw = jimeng.generate_image(
            params, prompt, size=size, aspect=aspect, seed=seed, negative_prompt=neg, req_key=rk)
    except Exception as e:
        raise WorkflowError("即梦官方出图失败（第 %s 镜）：%s" % (shot, e))
    dst = _save_image_bytes(raw, os.path.join(shots_dir, "镜%03d" % int(shot)))
    return dst


def _run_zone2_liblib(self, shot):
    """区二 LiblibAI 官方文生图。LIBLIB_OFFICIAL_CHANNEL_V1"""
    params = dict(self.job_params or self.settings)
    csvp = self.csv_path(params)
    ep = self.episode_dir(params)
    shots_dir = os.path.join(ep, "shots")
    row = _shot_row_for(csvp, shot)
    if not row:
        raise WorkflowError("分镜表里没有第 %s 镜（%s）" % (shot, csvp))
    prompt = _shot_prompt_for(
        row,
        params.get("style_preset"),
        params.get("style"),
        params.get("consistency_anchor") or "",
    )
    if not prompt:
        raise WorkflowError("第 %s 镜没有画面提示词，先在分镜工作台补上" % shot)
    try:
        meta_all = storyboard.read_meta(csvp) or {}
    except Exception:
        meta_all = {}
    slot = {}
    for key in (str(int(shot)), str(shot), "%03d" % int(shot)):
        if isinstance(meta_all.get(key), dict):
            slot = meta_all.get(key) or {}
            break
    try:
        prompt = _gate_prompt_person_action(self, params, prompt, shot=shot, slot=slot, force=True)
        try:
            prompt = stylepacks.inject_style_trigger(prompt, params)
        except Exception:
            pass
    except Exception as _pa_e:
        try:
            self._log("person_action_gate 跳过：%s" % str(_pa_e)[:120], "warn")
        except Exception:
            pass
    size, aspect = resolve_direct_size(params, slot)
    seed = _resolve_img_seed(params, slot)
    neg = str(params.get("negative_prompt") or slot.get("negative_prompt") or "").strip()
    with self.lock:
        self.pipeline_log.append({
            "level": "info",
            "text": "Liblib 出图 template=%s size=%s aspect=%s seed=%s"
                    % (str(params.get("liblib_template_uuid") or "")[:12], size, aspect, seed),
        })
    try:
        raw = liblib.generate_image(
            params, prompt, size=size, aspect=aspect, seed=seed, negative_prompt=neg)
    except Exception as e:
        raise WorkflowError("Liblib 出图失败（第 %s 镜）：%s" % (shot, e))
    dst = _save_image_bytes(raw, os.path.join(shots_dir, "镜%03d" % int(shot)))
    return dst


def _run_i2v_jimeng(self, shot):
    """静转动 · 即梦官方 image2video。JIMENG_OFFICIAL_CHANNEL_V1"""
    params = dict(self.job_params or self.settings)
    csvp = self.csv_path(params)
    ep = self.episode_dir(params)
    clips_dir = os.path.join(ep, "clips")
    shots_dir = os.path.join(ep, "shots")
    row = _shot_row_for(csvp, shot)
    prompt = ""
    if row:
        prompt = _shot_prompt_for(
            row,
            params.get("style_preset"),
            params.get("style"),
            params.get("consistency_anchor") or "",
        ) or str(row.get("画面描述") or row.get("prompt") or "")
    if not prompt:
        prompt = "漫剧镜头 %s" % shot
    img = None
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        cand = os.path.join(shots_dir, "镜%03d%s" % (int(shot), ext))
        if os.path.isfile(cand):
            img = cand
            break
    if not img:
        raise WorkflowError(
            "即梦图生视频需要已存分镜图作为首帧（shots/镜%03d.*）。\n"
            "→ 先跑「区二 · 逐镜出图」。" % int(shot))
    slot = {}
    try:
        slot = storyboard.read_meta(csvp).get(str(int(shot))) or {}
    except Exception:
        slot = {}
    try:
        prompt = _gate_prompt_person_action(self, params, prompt, shot=shot, slot=slot, force=True)
        try:
            prompt = stylepacks.inject_style_trigger(prompt, params)
        except Exception:
            pass
    except Exception:
        pass
    frames = params.get("jimeng_vid_frames") or params.get("vid_duration") or 121
    try:
        _dv = slot.get("vid_duration") if isinstance(slot, dict) else None
        if _dv is not None and str(_dv).strip():
            frames = _dv
    except Exception:
        pass
    aspect = str(params.get("jimeng_vid_aspect_ratio") or params.get("aspect") or "16:9")
    rk = str(params.get("jimeng_vid_req_key") or "jimeng_ti2v_v30_pro").strip() or "jimeng_ti2v_v30_pro"
    with self.lock:
        self.pipeline_log.append({
            "level": "info",
            "text": ("即梦官方 i2v req_key=%s frames=%s aspect=%s image=%s"
                     % (rk, frames, aspect, os.path.basename(img))),
        })
    try:
        raw = jimeng.generate_i2v(
            params, img, prompt=prompt, frames=frames, aspect_ratio=aspect, req_key=rk)
    except Exception as e:
        raise WorkflowError("即梦官方生视频失败（第 %s 镜）：%s" % (shot, e))
    dst = _save_video_bytes(raw, os.path.join(clips_dir, "镜%03d" % int(shot)))
    return dst


def _collect_qwen_ref_images(self, params, shot, slot):
    """收集人物定妆照 + 无人场景参考，供 Qwen-Image 2.1 图生图（最多 10 张）。"""
    paths = []
    try:
        csvp = self.csv_path(params)
        ep = self.episode_dir(params)
        paths = list(refbind.collect_ref_local_paths(csvp, ep, shot=shot) or [])
    except Exception as e:
        try:
            self._log("Qwen 参考图收集跳过：%s" % str(e)[:140], "warn")
        except Exception:
            pass
    slot = slot or {}
    extra = []
    for key in ("char_refs", "scene_refs", "refs", "ref_images", "ipa_char", "ipa_scene",
                "ref_image", "ref_scene", "char_ref", "scene_ref"):
        val = slot.get(key)
        if not val:
            continue
        if isinstance(val, (list, tuple)):
            extra.extend(val)
        else:
            extra.append(val)
    seen = set(os.path.normpath(p) for p in paths if p)
    for item in extra:
        p = str(item or "").strip()
        if not p:
            continue
        if not os.path.isfile(p):
            try:
                ep = self.episode_dir(params)
                for cand in (os.path.join(ep, p), os.path.join(ep, "refs", p)):
                    if os.path.isfile(cand):
                        p = cand
                        break
            except Exception:
                pass
        if os.path.isfile(p):
            ap = os.path.normpath(p)
            if ap not in seen:
                seen.add(ap)
                paths.append(ap)
    return paths[:10]


def _run_zone2_qwen_image(self, shot):
    """区二 Qwen-Image 2.1 文生图 / 图生图。QWEN_IMAGE_21_CHANNEL_V1"""
    params = dict(self.job_params or self.settings)
    if not qwen_image.key_ready(params) and not qwen_image.cfg(params).get("dry_run"):
        raise WorkflowError(qwen_image.MISSING_KEY)
    csvp = self.csv_path(params)
    ep = self.episode_dir(params)
    shots_dir = os.path.join(ep, "shots")
    row = _shot_row_for(csvp, shot)
    if not row:
        raise WorkflowError("分镜表里没有第 %s 镜（%s）" % (shot, csvp))
    prompt = _shot_prompt_for(
        row,
        params.get("style_preset"),
        params.get("style"),
        params.get("consistency_anchor") or "",
    )
    if not prompt:
        raise WorkflowError("第 %s 镜没有画面提示词，先在分镜工作台补上" % shot)
    try:
        meta_all = storyboard.read_meta(csvp) or {}
    except Exception:
        meta_all = {}
    slot = {}
    for key in (str(int(shot)), str(shot), "%03d" % int(shot)):
        if isinstance(meta_all.get(key), dict):
            slot = meta_all.get(key) or {}
            break
    try:
        prompt = _gate_prompt_person_action(self, params, prompt, shot=shot, slot=slot, force=True)
        try:
            prompt = stylepacks.inject_style_trigger(prompt, params)
        except Exception:
            pass
    except Exception as _pa_e:
        try:
            self._log("person_action_gate 跳过：%s" % str(_pa_e)[:120], "warn")
        except Exception:
            pass
    size, aspect = resolve_direct_size(params, slot)
    seed = _resolve_img_seed(params, slot)
    gen_mode = str(slot.get("gen_mode") or params.get("default_gen_mode") or "t2i").strip().lower() or "t2i"
    refs = _collect_qwen_ref_images(self, params, shot, slot)
    # ⭐ 2026-12-26 盒上对照实测定论（用户提出参数/权重假设后验证）：
    #    同一模型、同参数（12 步 / speed 档）：
    #    · 纯文生图（无参考图）→ 完美跟文本：云海问剑台、发光符文、写实电影感全对；
    #    · 带定妆/场景参考走 i2i 编辑 → 构图与风格被参考图整个锁死，
    #      26 镜全画成同一间卧室 + 厚涂风（提示词只被当微调指令）。
    #    ⇒ 出图默认**纯文生图**，参考图模式停用；角色一致性靠分镜提示词里
    #      的详细人物描述（她约二十岁、瓷白肤色、乌黑长发半束高髻…）。
    #    若未来要开链式，需用「指令式」编辑提示词（把场景改成…），另行设计。
    if refs and gen_mode == "t2i":
        with self.lock:
            self.pipeline_log.append({
                "level": "info",
                "text": "文生图模式（实测：参考图编辑会锁死构图/风格，已停用自动 i2i）",
            })
    if refs:
        refs = []
    # ⭐ 链式基底修复（2026-12-26）：链式分镜的真义是「每镜从上一镜成图演化」。
    #    旧逻辑每镜都拿**同一张场景图**当基底 → 编辑模型死守场景构图，
    #    26 镜全画成同一间卧室（提示词只被当微调指令）。
    #    新逻辑：同场景且有上一镜成图 → 基底=上一镜成图（演化）；
    #            换场景 → 基底=本镜场景图（新地点重开链）。
    #    参考图顺序 = [基底] + [其余参考（定妆照等）]。
    if gen_mode == "i2i" and refs:
        try:
            prev_shot = int(shot) - 1
            cur_scene = str((slot or {}).get("ref_scene") or "").strip()
            prev_scene = ""
            try:
                _m = storyboard.read_meta(csvp) or {}
                prev_scene = str((_m.get(str(prev_shot)) or {}).get("ref_scene") or "").strip()
            except Exception:
                pass
            prev_path = os.path.join(shots_dir, "镜%03d.png" % prev_shot)
            base_img = None
            if prev_shot >= 1 and cur_scene and prev_scene == cur_scene and os.path.isfile(prev_path):
                base_img = prev_path
                with self.lock:
                    self.pipeline_log.append({
                        "level": "info",
                        "text": "链式基底=镜%03d.png（同场景接力演化）" % prev_shot,
                    })
            else:
                # 换场景/首镜：基底=本镜绑定的场景图（refs 里已在）
                for p in list(refs):
                    if os.path.basename(p) == cur_scene:
                        base_img = p
                        refs.remove(p)
                        refs.insert(0, p)
                        break
                if base_img:
                    with self.lock:
                        self.pipeline_log.append({
                            "level": "info",
                            "text": "链式基底=场景图 %s（换场景重开链）" % cur_scene,
                        })
            if base_img:
                ap = os.path.normpath(base_img)
                refs = [p for p in refs if os.path.normpath(p) != ap]
                refs.insert(0, base_img)
        except Exception as _chain_e:
            with self.lock:
                self.pipeline_log.append({
                    "level": "warn",
                    "text": "链式基底选择跳过：%s" % str(_chain_e)[:120],
                })
    with self.lock:
        self.pipeline_log.append({
            "level": "info",
            "text": "Qwen-Image 2.1 出图 model=%s size=%s aspect=%s seed=%s mode=%s refs=%d"
                    % (qwen_image.cfg(params).get("model"), size, aspect, seed, gen_mode, len(refs)),
        })
    try:
        raw = qwen_image.generate_image(
            params, prompt, size=size, aspect=aspect, images=refs, seed=seed)
    except Exception as e:
        raise WorkflowError("Qwen-Image 2.1 出图失败（第 %s 镜）：%s" % (shot, e))
    dst = _save_image_bytes(raw, os.path.join(shots_dir, "镜%03d" % int(shot)))
    # 数据不出云机：网关响应带 gateway_file 句柄时写入 shots_meta，i2v 直接云端取图
    _gw = str(getattr(qwen_image, "LAST_GATEWAY_FILE", "") or "").strip()
    if _gw:
        try:
            _m = storyboard.read_meta(csvp) or {}
            _slot = _m.setdefault(str(int(shot)), {})
            if isinstance(_slot, dict) and _slot.get("gateway_file") != _gw:
                _slot["gateway_file"] = _gw
                storyboard.write_meta(csvp, _m)
        except Exception:
            pass
    return dst


def _run_voice_qwen3(self, shot):
    """整集配音 · Qwen3-TTS 直连（OPEN_TTS_CHANNEL_V1）。

    逐镜 qwen_tts.synthesize（本地 endpoint / 百炼由模块内裁决），
    产物写进 DramaVoiceAll 同一份 voices/镜NNN 命名约定 —— 字幕/合成
    阶段读的是同一目录，指纹不变 ⇒ 它们不会重跑配音节点（铁律 12/15）。
    """
    params = dict(self.job_params or self.settings)
    csvp = self.csv_path(params)
    ep = self.episode_dir(params)
    voices_dir = os.path.join(ep, "voices")
    os.makedirs(voices_dir, exist_ok=True)
    row = _shot_row_for(csvp, shot)
    if not row:
        raise WorkflowError("分镜表里没有第 %s 镜（%s）" % (shot, csvp))
    line = str(row.get("台词") or row.get("dialogue") or "").strip()
    if not line:
        raise WorkflowError("第 %s 镜没有台词，无需配音" % shot)
    with self.lock:
        self.pipeline_log.append({
            "level": "info",
            "text": "Qwen3-TTS 配音 model=%s voice=%s 镜%s 字数=%d"
                    % (qwen_tts.cfg(params).get("tts_model") or qwen_tts.DEFAULT_TTS_MODEL,
                       qwen_tts.cfg(params).get("voice") or qwen_tts.DEFAULT_VOICE,
                       shot, len(line)),
        })
    try:
        raw = qwen_tts.synthesize(params, line)
    except Exception as e:
        raise WorkflowError("Qwen3-TTS 配音失败（第 %s 镜）：%s" % (shot, e))
    if not raw:
        raise WorkflowError("Qwen3-TTS 没有返回音频（第 %s 镜）" % shot)
    # 主名保持「镜NNN」：voice_path_for 按前缀找文件，扩展名按魔数落
    dst = os.path.join(voices_dir, "镜%03d%s" % (int(shot), _audio_ext(raw)))
    with open(dst, "wb") as f:
        f.write(raw)
    return dst


def _run_i2v_minimax_h3(self, shot):
    """静转动 · MiniMax H3 图生视频。MINIMAX_H3_CHANNEL_V1"""
    params = dict(self.job_params or self.settings)
    if not minimax_h3.key_ready(params) and not minimax_h3.cfg(params).get("dry_run"):
        raise WorkflowError(minimax_h3.MISSING_KEY)
    csvp = self.csv_path(params)
    ep = self.episode_dir(params)
    clips_dir = os.path.join(ep, "clips")
    shots_dir = os.path.join(ep, "shots")
    row = _shot_row_for(csvp, shot)
    prompt = ""
    if row:
        prompt = _shot_prompt_for(
            row,
            params.get("style_preset"),
            params.get("style"),
            params.get("consistency_anchor") or "",
        ) or str(row.get("画面描述") or row.get("prompt") or "")
    if not prompt:
        prompt = "漫剧镜头 %s" % shot
    img = None
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        cand = os.path.join(shots_dir, "镜%03d%s" % (int(shot), ext))
        if os.path.isfile(cand):
            img = cand
            break
    if not img:
        raise WorkflowError(
            "MiniMax H3 图生视频需要已存分镜图作为首帧（shots/镜%03d.*）。\n"
            "→ 先跑「区二 · 逐镜出图」。" % int(shot))
    slot = {}
    try:
        slot = storyboard.read_meta(csvp).get(str(int(shot))) or {}
    except Exception:
        slot = {}
    try:
        prompt = _gate_prompt_person_action(self, params, prompt, shot=shot, slot=slot, force=True)
        try:
            prompt = stylepacks.inject_style_trigger(prompt, params)
        except Exception:
            pass
    except Exception:
        pass
    dur = 5
    try:
        _dv = slot.get("vid_duration") if isinstance(slot, dict) else None
        dur = int(float(str(_dv or params.get("vid_duration") or params.get("i2v_v2_duration") or 5)))
    except Exception:
        dur = 5
    dur = minimax_h3.clamp_duration(dur)
    resolution = str(params.get("minimax_h3_resolution") or "768P")
    with self.lock:
        self.pipeline_log.append({
            "level": "info",
            "text": ("MiniMax H3 i2v model=%s duration=%s resolution=%s image=%s"
                     % (minimax_h3.cfg(params).get("model"), dur, resolution, os.path.basename(img))),
        })
    _gw = ""
    try:
        _gw = str((slot or {}).get("gateway_file") or "").strip()
    except Exception:
        _gw = ""
    if _gw:
        with self.lock:
            self.pipeline_log.append({"level": "info",
                                      "text": "首帧走云端句柄 %s（免上行）" % _gw})
    raw = None
    _last_err = None
    for _attempt in range(3):
        try:
            raw = minimax_h3.generate_i2v(
                params, img, prompt=prompt, duration=dur, ratio="adaptive", resolution=resolution,
                gateway_file=(_gw or None))
            break
        except Exception as _e:
            _last_err = _e
            with self.lock:
                self.pipeline_log.append({"level": "warn",
                                          "text": "第 %s 镜网络抖动，重试 %d/3：%s"
                                                  % (shot, _attempt + 1, str(_e)[:90])})
            time.sleep(6)
    if raw is None:
        raise WorkflowError("MiniMax H3 生视频失败（第 %s 镜）：%s" % (shot, _last_err))
    dst = _save_video_bytes(raw, os.path.join(clips_dir, "镜%03d" % int(shot)))
    return dst


def _run_i2v_batch(self, params=None):
    """整批 i2v：POST /v2/video_batch（一次显存交接跑全部镜），轮询取回落盘 clips/。

    首帧优先云端句柄（meta.gateway_file，免上行）；无句柄但本机有分镜图 →
    回填为 gw_<镜号>.png 再用（网关 /upload 仅收 gw_NNN.png 命名）。
    镜单：job_params.only_shots 优先；否则全部「有图或句柄」的镜。
    返回 {"ok", "items":[{shot,path}], "errors":[{shot,error}]}。
    """
    import urllib.parse
    import urllib.request
    params = dict(params or self.settings or {})
    base = str(minimax_h3.cfg(params).get("local_endpoint") or "").strip().rstrip("/")
    if not base:
        raise WorkflowError(
            "批量出视频需要本地/隧道视频端点（minimax_h3_local_endpoint，"
            "如 http://127.0.0.1:9100）")
    job_params = getattr(self, "job_params", {}) or {}
    sel = str(job_params.get("only_shots") or "").strip()
    want = None
    if sel:
        try:
            want = [int(x) for x in sel.replace("，", ",").split(",") if x.strip()]
        except ValueError:
            want = None
    csvp = self.csv_path(params)
    ep = self.episode_dir(params)
    clips_dir = os.path.join(ep, "clips")
    shots_dir = os.path.join(ep, "shots")
    try:
        meta = storyboard.read_meta(csvp) or {}
    except Exception:
        meta = {}
    try:
        rows = {}
        for r_ in (storyboard.read_shots(csvp) or []):
            try:
                rows[int(str(r_.get("镜号") or 0))] = r_
            except Exception:
                continue
    except Exception:
        rows = {}
    os.makedirs(clips_dir, exist_ok=True)

    def _img_of(shot):
        for ext in (".png", ".jpg", ".jpeg", ".webp"):
            cand = os.path.join(shots_dir, "镜%03d%s" % (int(shot), ext))
            if os.path.isfile(cand):
                return cand
        return None

    candidates = want or []
    if not candidates:
        for shot in sorted(rows):
            slot0 = meta.get(str(shot)) or meta.get(int(shot)) or {}
            if _img_of(shot) or str(slot0.get("gateway_file") or "").strip():
                candidates.append(shot)
    if not candidates:
        raise WorkflowError(
            "没有可批量出视频的镜（需每镜已出图或挂云端句柄）。→ 先跑逐镜出图。")

    key = str(minimax_h3.cfg(params).get("api_key") or "local")
    headers_auth = {"Authorization": "Bearer %s" % key}

    def _json_req(url, payload=None, method="GET", timeout=60, extra_headers=None):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        hdrs = {"Content-Type": "application/json"}
        hdrs.update(headers_auth)
        if extra_headers:
            hdrs.update(extra_headers)
        req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))

    tasks, plan_shots, skips = [], [], []
    for shot in candidates:
        shot = int(shot)
        row = rows.get(shot) or {}
        prompt = _shot_prompt_for(
            row, params.get("style_preset"), params.get("style"),
            params.get("consistency_anchor") or "",
        ) or str(row.get("画面描述") or row.get("prompt") or "") or ("漫剧镜头 %s" % shot)
        slot = meta.get(str(shot)) or {}
        try:
            prompt = _gate_prompt_person_action(self, params, prompt, shot=shot, slot=slot, force=True)
            try:
                prompt = stylepacks.inject_style_trigger(prompt, params)
            except Exception:
                pass
        except Exception:
            pass
        try:
            dur = int(float(str(slot.get("vid_duration") or params.get("vid_duration")
                              or params.get("i2v_v2_duration") or 5)))
        except Exception:
            dur = 5
        dur = minimax_h3.clamp_duration(dur)
        handle = str(slot.get("gateway_file") or "").strip()
        if not handle:
            img = _img_of(shot)
            if img:
                name = "gw_%03d.png" % shot
                try:
                    with open(img, "rb") as f:
                        blob = f.read()
                    req = urllib.request.Request("%s/upload/%s" % (base, name),
                                                 data=blob, method="POST",
                                                 headers=headers_auth)
                    with urllib.request.urlopen(req, timeout=180) as resp:
                        resp.read()
                    handle = name
                    self._log("首帧回填云机 %s（镜 %s）" % (name, shot), "info")
                except Exception as _ue:
                    skips.append({"shot": shot, "error": "首帧回填失败：%s" % str(_ue)[:120]})
                    continue
        if not handle:
            skips.append({"shot": shot, "error": "无首帧（本机无分镜图且无云端句柄）"})
            continue
        plan_shots.append(shot)
        tasks.append({"prompt": prompt, "gateway_file": handle,
                      "duration": dur, "ratio": "adaptive"})
    if not tasks:
        raise WorkflowError("批量出视频没有可提交的任务（首帧全缺失）")
    self._log("i2v 批量提交 %d 镜（一次显存交接，镜间零等待）" % len(tasks), "info")
    obj = _json_req(base + "/v2/video_batch", {"tasks": tasks}, method="POST", timeout=180)
    ids = list(obj.get("task_ids") or [])
    if len(ids) != len(tasks):
        self._log("批量端点返回 %d 个 task_id（提交 %d 镜）" % (len(ids), len(tasks)), "warn")
    results = [{"shot": s, "task_id": t, "status": "queued"}
               for s, t in zip(plan_shots, ids)]
    deadline = time.time() + max(600, 900 * max(1, len(tasks)))
    pending = {r["task_id"] for r in results}
    items, errors = [], []
    while pending and time.time() < deadline:
        time.sleep(5)
        for r in results:
            if r["status"] in ("done", "failed") or r["task_id"] not in pending:
                continue
            try:
                q = _json_req(base + "/v2/query/video_generation/"
                              + urllib.parse.quote(str(r["task_id"])), timeout=30)
            except Exception as e:
                r["tries"] = r.get("tries", 0) + 1
                if r["tries"] > 6:
                    r["status"] = "failed"
                    errors.append({"shot": r["shot"], "error": str(e)[:200]})
                    pending.discard(r["task_id"])
                continue
            task = q.get("task") if isinstance(q.get("task"), dict) else {}
            st = str(task.get("status") or q.get("status") or "").lower()
            if st in ("succeeded", "success", "ok", "finished", "done"):
                url = (task.get("file") or {}).get("download_url") \
                    if isinstance(task.get("file"), dict) else None
                url = url or task.get("video_url") or (task.get("content") or {}).get("url")
                if not url:
                    r["status"] = "failed"
                    errors.append({"shot": r["shot"], "error": "任务成功但无成片地址"})
                    pending.discard(r["task_id"])
                    continue
                try:
                    req = urllib.request.Request(url, headers=headers_auth)
                    with urllib.request.urlopen(req, timeout=600) as resp:
                        raw = resp.read()
                    dst = _save_video_bytes(raw, os.path.join(clips_dir, "镜%03d" % int(r["shot"])))
                    items.append({"shot": r["shot"], "path": dst})
                    self._log("第 %s 镜批量视频已落盘：%s" % (r["shot"], os.path.basename(dst)), "ok")
                    r["status"] = "done"
                except Exception as e:
                    r["status"] = "failed"
                    errors.append({"shot": r["shot"], "error": str(e)[:200]})
                pending.discard(r["task_id"])
            elif st in ("failed", "cancelled", "canceled", "error"):
                r["status"] = "failed"
                errors.append({"shot": r["shot"],
                               "error": str(task.get("error") or q.get("error") or "云机任务失败")[:200]})
                pending.discard(r["task_id"])
    for r in results:
        if r["status"] == "queued":
            errors.append({"shot": r["shot"], "error": "批量任务超时未完成"})
    return {"ok": bool(items), "items": items, "errors": errors,
            "skipped": skips, "submitted": len(tasks)}


def _img_channel_for_run(params):
    """执行期用：把裁决结果写回 params，让 build_prompt 的开关与之一致。"""
    ch, _why = img_channel(params)
    # remote 也走本地 checkpoint 链路，开关必须一起打开
    params["image_local"] = (ch in ("local", "remote"))
    return ch


#: 动漫向 checkpoint 的特征词（与 App.CKPT_NOTES 同源，但这里要的是**分类**）
_ANIME_CKPT_HINTS = ("animagine", "pony", "illustrious", "noob",
                     "anything", "counterfeit", "meinamix", "anime")
#: 写实向 checkpoint 的特征词
_REAL_CKPT_HINTS = ("juggernaut", "realvis", "epicrealism", "realistic")

#: 画风预设/画风串里出现这些词，说明用户想要**真人/电影实拍质感**
#: 故意不含裸「写实」——「厚涂写实 / 国漫厚涂写实 / 半真人写实漫」是漫剧包，
#: 产品侧故意配 WAI Illustrious，不能当真人冲突。
_REAL_STYLE_HINTS = ("电影质感", "实拍", "cinematic", "film still", "shot on",
                     "arri", "alexa", "photoreal", "photo realistic",
                     "realistic photo", "live action film")


def ckpt_style_conflict(params):
    """检测「动漫模型 + 真人电影画风」致命组合，返回提示文本或空串。

    规则（2026-11-08 修订）：
      1) 只有 local/remote（真走 checkpoint）才检查；豆包/直连/云端 partner
         不用本机 ckpt，不恐吓用户。
      2) 若当前 style_pack 的设计 ckpt 本身就是动漫底，视为产品有意搭配
         （如「半真人写实漫 / 国漫厚涂写实」配 WAI Illustrious），不报冲突。
      3) 只认强真人信号（电影质感 / film still / shot on ARRI…），
         不再用裸「写实」误伤「厚涂写实」。
      4) 仍不自动改用户 ckpt：换模型是重大决定，只讲清楚并给建议。
    """
    params = params or {}
    try:
        ch, _why = img_channel(params)
    except Exception:
        ch = str(params.get("img_channel") or "").strip().lower()
    if ch not in ("local", "remote"):
        return ""

    ckpt = str(params.get("ckpt") or "").lower()
    if not ckpt:
        return ""
    is_anime = any(h in ckpt for h in _ANIME_CKPT_HINTS)
    if not is_anime:
        return ""

    # 风格包设计底与当前底同族 → 有意搭配，不报
    try:
        import stylepacks as _sp
        pack = _sp.get_pack(params)
        pack_ckpt = str(pack.get("ckpt") or "").lower()
        if pack_ckpt and any(h in pack_ckpt for h in _ANIME_CKPT_HINTS):
            return ""
    except Exception:
        pass

    style_preset = str(params.get("style_preset") or "")
    style_free = str(params.get("style") or "")
    blob = (style_preset + " " + style_free).lower()
    wants_real = any(h in blob for h in _REAL_STYLE_HINTS)
    if not wants_real:
        return ""
    return (
        "出图模型与画风不匹配：当前模型「%s」是**动漫/二次元**模型，"
        "但画风选的是「%s」（真人电影质感）。实测这种组合会把"
        "「雨夜青砖巷、旧花轿、灯笼」画成抽象色块 —— 因为动漫模型的"
        "训练数据里没有民国实景，不认识的词会退化成装饰图案。"
        "真人题材请改用写实模型（如 juggernautXL_v9）；"
        "若确实想要二次元，请把画风改成国漫/赛璐璐类。"
        "（豆包等非 Comfy 通道不会出现本提示。）"
        % (str(params.get("ckpt")), style_preset or style_free[:40])
    )


def _is_gpt_image_model(model):
    """是否走官方 GPT Image 参数（gpt-image-1 / gpt-image-2 / 2.5-*）。"""
    m = str(model or "").strip().lower()
    return ("gpt-image" in m) or m.startswith("chatgpt-image")


def _img_size_for(aspect, model=None):
    """把「9:16」这类比例换成常见的出图尺寸。

    ⚠️ 不能照搬本地出图的像素量算法：多数 OpenAI 兼容端点只接受
       固定的几档尺寸，传个 464×816 会被直接拒。
    GPT Image 官方竖屏档是 1024x1536（不是 DALL·E 3 的 1024x1792）。
    """
    a = str(aspect or "9:16")
    if _is_gpt_image_model(model):
        return {
            "9:16": "1024x1536",
            "16:9": "1536x1024",
            "1:1": "1024x1024",
            "4:3": "1536x1024",
            "3:4": "1024x1536",
            "3:2": "1536x1024",
            "2:3": "1024x1536",
        }.get(a, "1024x1536")
    return {
        "9:16": "1024x1792",
        "16:9": "1792x1024",
        "1:1": "1024x1024",
        "4:3": "1536x1024",
        "3:4": "1024x1536",
        "3:2": "1536x1024",
        "2:3": "1024x1536",
    }.get(a, "1024x1792")


def _gpt_image_extra_fields(s):
    """官方 GPT Image 生成/编辑请求的额外字段。

    优先读 img_api_*，其次厂商页 img_v5_*，默认 high / opaque / png。
    """
    s = s or {}
    quality = str(s.get("img_api_quality") or s.get("img_v5_quality") or "high").strip().lower()
    if quality not in ("low", "medium", "high", "auto"):
        quality = "high"
    background = str(s.get("img_api_background") or s.get("img_v5_background") or "opaque").strip().lower()
    if background not in ("transparent", "opaque", "auto"):
        background = "opaque"
    fmt = str(s.get("img_api_output_format") or "png").strip().lower()
    if fmt in ("jpg", "jpeg"):
        fmt = "jpeg"
    elif fmt not in ("png", "webp", "jpeg"):
        fmt = "png"
    return {"quality": quality, "background": background, "output_format": fmt}


#: gpt-image* 常见允许档（含竖屏 1024x1792）；离谱像素夹到最近档，不改模型 id
_GPT_IMAGE_SIZES = (
    "1024x1024", "1024x1536", "1536x1024",
    "1024x1792", "1792x1024", "1536x1536",
)


def _clamp_direct_size_for_model(model, size):
    """对已知 gpt-image 系模型夹住离谱 size；认不出则原样返回。"""
    m = str(model or "").strip().lower()
    sz = str(size or "").strip().lower().replace("×", "x").replace("*", "x")
    sz = re.sub(r"\s+", "", sz)
    if not sz or "x" not in sz:
        return size
    if not (m.startswith("gpt-image") or "gpt-image" in m or "dall-e" in m):
        return size
    try:
        w, h = [int(x) for x in sz.split("x", 1)]
    except Exception:
        return size
    if w < 64 or h < 64 or w > 4096 or h > 4096 or (w * h) > (2048 * 2048):
        # 离谱：夹到面积/比例最近的允许档
        best, best_d = _GPT_IMAGE_SIZES[0], None
        ar = float(w) / float(h) if h else 1.0
        for cand in _GPT_IMAGE_SIZES:
            cw, ch = [int(x) for x in cand.split("x")]
            car = float(cw) / float(ch)
            d = abs(car - ar) * 1000 + abs(cw * ch - min(w * h, 1024 * 1792)) ** 0.5
            if best_d is None or d < best_d:
                best, best_d = cand, d
        return best
    # 已是允许档则不动；否则若接近允许档则夹
    if sz in _GPT_IMAGE_SIZES:
        return sz
    best, best_d = None, None
    ar = float(w) / float(h) if h else 1.0
    for cand in _GPT_IMAGE_SIZES:
        cw, ch = [int(x) for x in cand.split("x")]
        car = float(cw) / float(ch)
        d = abs(car - ar) + abs(cw - w) / 2000.0 + abs(ch - h) / 2000.0
        if best_d is None or d < best_d:
            best, best_d = cand, d
    # 仅当偏差较大时才夹（避免无谓改用户合法自定义）
    if best and (abs(w * h - int(best.split("x")[0]) * int(best.split("x")[1])) > 200_000
                 or abs(w - int(best.split("x")[0])) > 256
                 or abs(h - int(best.split("x")[1])) > 256):
        return best
    return sz


def _direct_img_timeout(model, size=None):
    """4k / sunburst 等大图模型给更长超时；其余默认 180s。"""
    m = str(model or "").lower()
    sz = str(size or "").lower()
    if "4k" in m or "sunburst" in m or "2048" in sz or "4096" in sz:
        return 300
    return 180


def resolve_direct_size(params, shot_meta=None):
    """直连 / 冒烟 / 豆包共用的出图像素尺寸（单一真值）。

    优先级：
      1) shot_meta.img_direct_size（镜级显式像素）
      2) params.img_direct_size（全局显式像素）
      3) shot_meta.img_aspect → _img_size_for
      4) params.img_aspect → _img_size_for
      5) 回退 params.img_v1_aspect_ratio / 成片 size 竖|横|方 → 默认 9:16

    返回 (size_str, aspect_str)。GPT Image 竖屏为 1024x1536，其他兼容端点仍可能是 1024x1792。
    """
    s = params or {}
    meta = shot_meta if isinstance(shot_meta, dict) else {}

    def _norm_wh(raw):
        v = str(raw or "").strip().lower().replace("×", "x").replace("*", "x")
        v = re.sub(r"\s+", "", v)
        m = re.match(r"^(\d{2,5})x(\d{2,5})$", v)
        if not m:
            return ""
        return "%sx%s" % (m.group(1), m.group(2))

    explicit = _norm_wh(meta.get("img_direct_size")) or _norm_wh(s.get("img_direct_size"))
    aspect = str(meta.get("img_aspect") or s.get("img_aspect") or "").strip()
    if not aspect:
        aspect = str(s.get("img_v1_aspect_ratio") or "").strip()
    if not aspect:
        size_label = str(s.get("size") or "")
        if "竖" in size_label:
            aspect = "9:16"
        elif "横" in size_label:
            aspect = "16:9"
        elif "方" in size_label:
            aspect = "1:1"
        else:
            aspect = "9:16"
    if explicit:
        # ⭐ 显式像素与比例打架时，以比例为准。
        #    真实事故：镜级 img_direct_size 被钉成 1024x1536（2:3，GPT Image 的竖屏档），
        #    而 img_aspect 是 9:16。换到豆包后输出仍是 2:3，参考图（9:16）被判
        #    「偏差 15.8% → 请裁切参考图」并硬失败 —— 报错指向参考图，
        #    真正的病根是这条过期的像素钉。所以：矛盾时丢掉显式值，按比例重算。
        _er = _parse_aspect_token(explicit)
        _ar = _parse_aspect_token(aspect)
        if _er and _ar and abs(_er - _ar) / max(_ar, 1e-6) > 0.15:
            pass  # 落到下面按比例重算
        else:
            return explicit, (aspect or "custom")
    model = str(meta.get("img_api_model") or s.get("img_api_model") or "").strip()
    return _img_size_for(aspect, model), aspect


#: 中文景别 → 出图模型认得的**固定**英文术语。
#: ⚠️ 为什么必须写死、不能交给翻译模型：
#:    实测「全景」被翻成 `Panoramic view` —— 那是「360° 全景照片」，
#:    模型于是画成开阔风景/一扇门配大片天空，轿子、雨夜、巷子全丢了。
#:    「近景」被翻成 `Close-up`（特写），景别直接跳档，相邻镜头接不上。
#:    景别是**控制构图的一等参数**，必须用电影分镜的标准术语。
_SHOT_SIZE_EN = {
    "大远景": "extreme wide shot",
    "远景": "wide shot",
    "全景": "full shot",
    "中景": "medium shot",
    "近景": "medium close-up",
    "特写": "close-up",
    "大特写": "extreme close-up",
}


#: 只可能出现在「指令复述 / 思考过程」里的短语（正常译文不会出现）。
#: 命中即判为坏输出 —— 宁可走 Google 兜底，也不能让元讨论进 CLIP。
_META_REASONING_MARKERS = (
    "translate chinese", "output only english", "only english prompt",
    "need output", "we need answer", "we need translate", "need translate",
    "no boilerplate", "ensure no new elements", "keep concrete",
    "user says", "user wrote", "the user's", "maybe typo", "hmm",
    "wait phrase", "actually", "let me", "i need to", "should say",
    "better preserve", "does not add", "do not add new",
)


def _looks_like_meta_reasoning(text):
    """判断一段英文是不是「模型把思考过程当译文吐出来了」。

    ⭐ 实测样本（镜008）：
      "We need answer only English prompt. Translate Chinese: close-up ...
       Maybe typo for ... Hmm. Need translate not interpret too much.
       ... Output only English."
    这类文本的特征不是「英文不好」，而是**出现了指令自身的词汇**
    （translate / output only / user says / maybe typo…）。
    正常译文只描述画面，不会讨论「该怎么翻」。
    """
    low = str(text or "").lower()
    if not low:
        return False
    hits = sum(1 for m in _META_REASONING_MARKERS if m in low)
    # 单个 "actually" 可能是正常词，要求命中 >=2 个才判定
    return hits >= 2


def _split_shot_size(text):
    """把开头的中文景别切出来，返回 (英文景别, 剩余正文)。

    只认**开头**（允许前面有少量标点/空格）。景别出现在句中时不动它 ——
    「她回头特写」这类是内容描述，硬抽会破坏句子。
    """
    s = str(text or "").strip()
    for zh in sorted(_SHOT_SIZE_EN, key=len, reverse=True):
        if s.startswith(zh):
            rest = s[len(zh):].lstrip("，,、:： 。")
            return _SHOT_SIZE_EN[zh], rest
    return "", s


def _http_post_json(url, payload, key, timeout=300, force_direct=False):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer " + key,
        "User-Agent": "drama-desktop/1.0",
        "Connection": "close",
    })
    if force_direct:
        # 编辑失败后的文生图重试：强制新建 opener、绕过系统代理，避免坏连接复用
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with direct.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    with _urlopen_via_proxy_fallback(req, timeout=timeout, url=url) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _fetch_bytes(url, key="", timeout=180):
    """下载出图/出视频结果。

    预签名 CDN/S3 地址有两个常见坑：
      1) 经 Clash 改写后签名失效，变成 HTTP 400；
      2) 再带上 Authorization: Bearer 也会破坏 S3 预签名，同样 400。
    因此先直连；对带预签名的 URL 默认不附带 Key，若 400/403 再互换重试。
    """
    def _open(headers):
        req = urllib.request.Request(url, headers=headers)
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with direct.open(req, timeout=timeout) as r:
            return r.read()

    u = str(url or "")
    presigned = ("X-Amz-Signature=" in u) or ("X-Amz-Algorithm=" in u)
    base_headers = {"User-Agent": "drama-desktop/1.0"}
    authed = dict(base_headers)
    if key:
        authed["Authorization"] = "Bearer " + key
    first, second = (base_headers, authed) if (presigned or not key) else (authed, base_headers)
    try:
        return _open(first)
    except urllib.error.HTTPError as e:
        if e.code in (400, 403) and first is not second:
            try:
                e.read()
            except Exception:
                pass
            return _open(second)
        raise



def _archive_existing_before_write(dst):
    """定点重拍：覆盖正式产物前先把旧文件归档为 _vN（对标即梦片段重拍保留历史）。"""
    try:
        if dst and os.path.isfile(dst):
            return benchmark_helpers.archive_file_as_version(dst)
    except Exception:
        return None
    return None


def _save_image_bytes(raw, dst_noext):
    """把图片字节落盘。按 magic 判扩展名，**不用** Content-Type（中转常写错）。"""
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        ext = ".png"
    elif raw[:3] == b"\xff\xd8\xff":
        ext = ".jpg"
    elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        ext = ".webp"
    else:
        ext = ".png"          # 兜底：下游按 `*NNN*.*` 通配找，扩展名不敏感
    dst = dst_noext + ext
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    _archive_existing_before_write(dst)
    with open(dst, "wb") as f:
        f.write(raw)
    return dst


def _extract_image_refs(resp):
    """从各家 /images/generations 响应里捞出「图片在哪」。

    三种常见形态（实测）：
      ① OpenAI 官方：data[].b64_json
      ② 多数中转：   data[].url
      ③ 少数中转：   data[].image / images[]
    """
    out = []
    data = resp.get("data")
    if isinstance(data, dict):
        data = [data]
    for item in (data or []):
        if not isinstance(item, dict):
            continue
        if item.get("b64_json"):
            out.append(("b64", item["b64_json"]))
        elif item.get("url"):
            out.append(("url", item["url"]))
        elif item.get("image"):
            out.append(("b64", item["image"]))
    for item in (resp.get("images") or []):
        if isinstance(item, str):
            out.append(("url", item) if item.startswith("http") else ("b64", item))
        elif isinstance(item, dict):
            if item.get("url"):
                out.append(("url", item["url"]))
            elif item.get("b64_json"):
                out.append(("b64", item["b64_json"]))
    return out


def _gen_one_image(s, prompt, aspect=None, neg="", size=None, timeout=None, force_direct=False,
                   seed=None, negative_prompt=None):
    """调一次直连接口，返回图片字节。失败抛异常（由调用方转成用户可读的错）。

    size 优先；否则按 aspect → _img_size_for。区二 / 冒烟请改走 resolve_direct_size。
    force_direct：编辑失败后的文生图重试用，强制新连接且绕过代理。
    seed / negative_prompt：尽力传；中转不认则回退最小集（不抛）。
    """
    base = _norm_api_base(s.get("img_api_base"))
    key = str(s.get("img_api_key") or "").strip()
    model = str(s.get("img_api_model") or "").strip()
    url = base + "/images/generations"
    if size:
        size = str(size).strip()
    else:
        size = _img_size_for(aspect, model)
    size = _clamp_direct_size_for_model(model, size)
    to = int(timeout) if timeout else _direct_img_timeout(model, size)

    # ⚠️ 字段要**最小集**：中转站对未知字段的处理不一致，有的直接 400。
    #    GPT Image 按官方参数带 quality / background / output_format，
    #    不传 seed / negative_prompt（官方不认，带上容易 400）。
    payload = {"model": model, "prompt": prompt, "n": 1, "size": size}
    if _is_gpt_image_model(model):
        payload.update(_gpt_image_extra_fields(s))
    else:
        _neg = (negative_prompt if negative_prompt is not None else neg) or ""
        _neg = str(_neg).strip()
        if _neg:
            # 部分中转认 negative_prompt；不认则下面 400 回退会丢掉扩展字段
            payload["negative_prompt"] = _neg
        if seed is None:
            seed = s.get("_resolved_img_seed")
            if seed is None and s.get("img_seed") is not None:
                try:
                    seed = int(float(s.get("img_seed")))
                except Exception:
                    seed = None
        if seed is not None:
            try:
                si = int(seed)
                if si >= 0:
                    payload["seed"] = si
            except Exception:
                pass
    try:
        resp = _http_post_json(url, payload, key, timeout=to, force_direct=force_direct)
    except urllib.error.HTTPError as e:
        raw = ""
        try:
            raw = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        # 有些端点不认 size / seed / negative_prompt，剥掉扩展字段再试
        if e.code == 400:
            stripped = False
            low = raw.lower()
            if "size" in low:
                payload.pop("size", None); stripped = True
            if "seed" in low:
                payload.pop("seed", None); stripped = True
            if "negative" in low:
                payload.pop("negative_prompt", None); stripped = True
            if "quality" in low:
                payload.pop("quality", None); stripped = True
            if "background" in low:
                payload.pop("background", None); stripped = True
            if "output_format" in low or "output format" in low:
                payload.pop("output_format", None); stripped = True
            if stripped:
                resp = _http_post_json(url, payload, key, timeout=to, force_direct=force_direct)
            else:
                # 未知 400：再试一次最小集（只留 model/prompt/n/size）
                minimal = {"model": model, "prompt": prompt, "n": 1}
                if "size" in payload:
                    minimal["size"] = payload["size"]
                try:
                    resp = _http_post_json(url, minimal, key, timeout=to, force_direct=force_direct)
                except Exception:
                    raise RuntimeError(_explain_img_http(e.code, raw, model))
        else:
            raise RuntimeError(_explain_img_http(e.code, raw, model))

    refs = _extract_image_refs(resp)
    if not refs:
        raise RuntimeError("出图接口没有返回图片：%s"
                           % json.dumps(resp, ensure_ascii=False)[:300])

    kind, val = refs[0]
    if kind == "b64":
        import base64
        try:
            return base64.b64decode(val)
        except Exception as e:
            raise RuntimeError("返回的 base64 解不开：%s" % e)
    return _fetch_bytes(val, key)


def _http_post_multipart(url, fields, files, key, timeout=300):
    """OpenAI 兼容 multipart POST（/images/edits）。fields=dict[str,str]；
    files=list of (field_name, filename, content_type, bytes)。
    """
    boundary = "----dramaEdit" + uuid.uuid4().hex
    body = []
    for name, val in (fields or {}).items():
        body.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                     % (boundary, name, val)).encode("utf-8"))
    for field_name, filename, ctype, data in (files or []):
        body.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"; "
                     "filename=\"%s\"\r\nContent-Type: %s\r\n\r\n"
                     % (boundary, field_name, filename, ctype)).encode("utf-8"))
        body.append(data)
        body.append(b"\r\n")
    body.append(("--%s--\r\n" % boundary).encode("utf-8"))
    req = urllib.request.Request(url, data=b"".join(body), headers={
        "Content-Type": "multipart/form-data; boundary=%s" % boundary,
        "Authorization": "Bearer " + key,
        "User-Agent": "drama-desktop/1.0",
        "Connection": "close",
    })
    with _urlopen_via_proxy_fallback(req, timeout=timeout, url=url) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _gen_one_image_edit(s, prompt, image_path, size=None, aspect=None,
                        seed=None, negative_prompt=None, denoise=None):
    """OpenAI 兼容 /images/edits（图生图）。失败抛 RuntimeError（含中转拒 edits 说明）。
    seed / negative_prompt / denoise：尽力传；多数中转不认 denoise 会忽略或 400。
    """
    base = _norm_api_base(s.get("img_api_base"))
    key = str(s.get("img_api_key") or "").strip()
    model = str(s.get("img_api_model") or "").strip()
    if not (base and key and model):
        raise RuntimeError("直连图生图缺配置（img_api_base / img_api_key / img_api_model）")
    path = str(image_path or "").strip()
    if not path or not os.path.isfile(path):
        raise RuntimeError("图生图参考图不存在：%s" % path)
    with open(path, "rb") as f:
        raw_img = f.read()
    if not raw_img or len(raw_img) < 32:
        raise RuntimeError("图生图参考图过小/空：%s" % path)
    name = os.path.basename(path)
    low = name.lower()
    if low.endswith((".jpg", ".jpeg")):
        ctype = "image/jpeg"
    elif low.endswith(".webp"):
        ctype = "image/webp"
    else:
        ctype = "image/png"
        if not low.endswith(".png"):
            name = (os.path.splitext(name)[0] or "ref") + ".png"
    if not size:
        size = _img_size_for(aspect, model)
    size = _clamp_direct_size_for_model(model, size)
    edit_to = _direct_img_timeout(model, size)
    url = base + "/images/edits"
    fields = {"model": model, "prompt": prompt, "n": "1"}
    if size:
        fields["size"] = str(size)
    if _is_gpt_image_model(model):
        # 官方 GPT Image edits：quality / background / output_format；
        # 不传 seed / negative_prompt / denoise / strength，避免 400。
        fields.update(_gpt_image_extra_fields(s))
    else:
        _neg = str(negative_prompt or s.get("negative_prompt") or "").strip()
        if _neg:
            fields["negative_prompt"] = _neg
        if seed is None:
            seed = s.get("_resolved_img_seed")
        if seed is not None:
            try:
                si = int(seed)
                if si >= 0:
                    fields["seed"] = str(si)
            except Exception:
                pass
        if denoise is None:
            denoise = s.get("i2i_denoise")
        if denoise is not None and str(denoise).strip() != "":
            # 多数 OpenAI 兼容 edits 不认；尽力传，400 时由上层回落文生图
            fields["denoise"] = str(denoise)
            fields["strength"] = str(denoise)  # 部分中转用 strength
    try:
        resp = _http_post_multipart(
            url, fields,
            [("image", name, ctype, raw_img)],
            key,
            timeout=edit_to,
        )
    except urllib.error.HTTPError as e:
        raw = ""
        try:
            raw = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        # 去掉 size 再试一次（部分中转 edits 不认 size）
        if e.code == 400 and "size" in raw.lower() and "size" in fields:
            fields.pop("size", None)
            try:
                resp = _http_post_multipart(
                    url, fields,
                    [("image", name, ctype, raw_img)],
                    key,
                )
            except urllib.error.HTTPError as e2:
                raw2 = ""
                try:
                    raw2 = e2.read().decode("utf-8", "replace")
                except Exception:
                    pass
                raise RuntimeError(_explain_img_edits_http(e2.code, raw2, model))
        else:
            raise RuntimeError(_explain_img_edits_http(e.code, raw, model))
    refs = _extract_image_refs(resp)
    if not refs:
        raise RuntimeError("图生图接口没有返回图片：%s"
                           % json.dumps(resp, ensure_ascii=False)[:300])
    kind, val = refs[0]
    if kind == "b64":
        import base64
        try:
            return base64.b64decode(val)
        except Exception as e:
            raise RuntimeError("返回的 base64 解不开：%s" % e)
    return _fetch_bytes(val, key)


def _explain_img_edits_http(code, raw, model):
    """把 /images/edits 报错翻成可读说明（中转不支持 edits 时要讲清楚）。"""
    low = (raw or "").lower()
    if code == 404 or "not found" in low or "unknown" in low and "edit" in low:
        return (
            "这家中转**不支持** OpenAI 兼容的 /images/edits（HTTP %d）。\n"
            "→ 直连通道下「图生图」不可用；请改出图通道为 ComfyUI 云端/本地/云服务器，"
            "或改用文生图(t2i)。\n→ 原文：%s" % (code, (raw or "")[:200])
        )
    if "not support" in low or "unsupported" in low or "not implemented" in low:
        return (
            "中转拒绝图生图 edits（HTTP %d，模型「%s」）。\n"
            "→ 换支持 edits 的模型/中转，或改通道。原文：%s"
            % (code, model, (raw or "")[:200])
        )
    return _explain_img_http(code, raw, model)


def _explain_img_http(code, raw, model):
    """把出图接口的原始报错翻成「用户能照着修」的话。

    ⚠️ 实测遇到的坑（必须点破，否则用户会一直以为是自己的 Key 或提示词错）：
       中转站把 `gpt-image-2` **路由到了别的模型**（如 gpt-5.4-mini），
       然后报「该模型不支持 …」。模型名明明在 /models 里，却调不通 ——
       这是中转站的映射问题，不是配置问题。
    """
    low = (raw or "").lower()
    # ① 中转把生图模型错映射成了纯文本模型（实测最常见）
    m = re.search(r"the '([^']+)' model is not supported", raw or "", re.I)
    if m:
        got = m.group(1)
        return ("中转站把「%s」路由成了「%s」，那个模型不能生图。\n"
                "→ 这是**中转站的模型映射问题**（不是 Key、提示词或参数错）。\n"
                "→ 带上不带 size/quality 都一样 ⇒ 换模型名没用，需要换中转或让中转商修。"
                % (model, got))
    # ② 中转明确告诉你「该用哪个模型」（说明它只支持那一两个）
    m2 = re.search(r"model\s+([\w.\-]+)\s+is not supported.*?use\s+([\w.\-]+)",
                   raw or "", re.I | re.S)
    if m2:
        return ("这家中转的生图端点只接受「%s」，不接受「%s」。\n"
                "→ 把模型名改成「%s」再试。原文：%s"
                % (m2.group(2), m2.group(1), m2.group(2), raw[:200]))
    if "not supported" in low and "image" in low:
        return ("该端点不支持图片生成（HTTP %d）：%s\n"
                "→ 确认 base_url 是「生图」专用端点，模型名也确实支持出图。"
                % (code, raw[:200]))
    if code in (401, 403):
        # ⭐⭐ 403 里最常见的是「欠费」，而不是 Key 错。
        #    实测 boft.ai：{"message":"insufficient balance","type":"billing_error"}。
        #    笼统报「鉴权失败」会让用户反复检查 Key —— 那是白费功夫。
        if ("insufficient" in low or "billing" in low or "balance" in low
                or "quota" in low or "credit" in low):
            return ("中转站拒绝出图：**账户余额不足**（HTTP %d）。\n"
                    "→ Key 和地址都是对的，**改 Key 没用**，需要去中转后台充值。\n"
                    "→ 原文：%s" % (code, raw[:200]))
        return ("出图接口鉴权失败（HTTP %d）。检查 API Key 是否属于这家中转、"
                "有没有多余空格。原文：%s" % (code, raw[:200]))
    if code == 404:
        return ("出图路径不存在（HTTP 404）。多半是 base_url 少了 /v1，"
                "或这家中转不用 /images/generations。原文：%s" % raw[:200])
    if code == 429:
        return ("出图接口被限流或额度不足（HTTP 429）。稍后再试或充值。原文：%s"
                % raw[:200])
    return "出图接口 HTTP %d：%s" % (code, raw[:300])


def _save_video_bytes(raw, dst_noext):
    """把视频字节落盘（按 magic 判扩展名）。"""
    if len(raw) >= 12 and raw[4:8] == b"ftyp":
        ext = ".mp4"
    elif raw[:4] == b"RIFF" and raw[8:12] == b"AVI ":
        ext = ".avi"
    elif raw[:4] == b"\x1aE\xdf\xa3":
        ext = ".webm"
    else:
        ext = ".mp4"
    dst = dst_noext + ext
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    _archive_existing_before_write(dst)
    with open(dst, "wb") as f:
        f.write(raw)
    return dst


def _extract_video_refs(resp):
    """从各家生视频响应里捞出可下载位置或 job id。"""
    out = []
    if not isinstance(resp, dict):
        return out
    data = resp.get("data")
    if isinstance(data, dict):
        data = [data]
    for item in (data or []):
        if not isinstance(item, dict):
            continue
        if item.get("b64_json") or item.get("video_b64") or item.get("b64"):
            out.append(("b64", item.get("b64_json") or item.get("video_b64") or item.get("b64")))
        elif item.get("url"):
            out.append(("url", item["url"]))
        elif item.get("video") and isinstance(item["video"], str):
            v = item["video"]
            out.append(("url", v) if v.startswith("http") else ("b64", v))
    if resp.get("url"):
        out.append(("url", resp["url"]))
    for k in ("id", "video_id", "task_id", "job_id"):
        if resp.get(k):
            out.append(("job", str(resp[k])))
            break
    if isinstance(resp.get("data"), dict):
        for k in ("id", "video_id", "task_id"):
            if resp["data"].get(k):
                out.append(("job", str(resp["data"][k])))
                break
    return out


def _gen_one_video(s, prompt, timeout=180):
    """调一次 OpenAI 兼容生视频接口，返回视频字节。

    P1-6：路径候选因厂商而异；任一路径返回可下载内容即成功。
    若只拿到异步 job id → 抛清晰 RuntimeError（文档化厂商依赖）。
    """
    base = _norm_api_base(s.get("vid_api_base"))
    key = str(s.get("vid_api_key") or "").strip()
    model = str(s.get("vid_api_model") or "").strip()
    if not (base and key and model):
        raise RuntimeError("生视频直连缺配置（vid_api_base / vid_api_key / vid_api_model）")

    payload = {"model": model, "prompt": prompt}
    # Phase-2：尽力附带 fps / frames / motion（中转不认则下方路径失败时仍可出片）
    try:
        fps, nframes, motion, camfix = _resolve_vid_motion(s, None)
        payload["fps"] = int(fps)
        if nframes:
            payload["num_frames"] = int(nframes)
        payload["motion_strength"] = float(motion)
        if camfix:
            payload["camera_fixed"] = True
    except Exception:
        pass
    last_err = None
    resp = None
    used = None
    for path in ("/videos/generations", "/video/generations", "/videos"):
        url = base.rstrip("/") + path
        try:
            resp = _http_post_json(url, payload, key, timeout=timeout)
            used = path
            break
        except urllib.error.HTTPError as e:
            raw = ""
            try:
                raw = e.read().decode("utf-8", "replace")
            except Exception:
                pass
            last_err = "HTTP %s %s：%s" % (e.code, path, raw[:240])
            if e.code in (404, 405):
                continue
            raise RuntimeError(
                "生视频直连失败（%s）。\n"
                "→ 检查中转是否提供 OpenAI 兼容视频端点、模型「%s」是否开通。\n"
                "→ 原文：%s" % (path, model, raw[:240]))
        except Exception as e:
            last_err = "%s：%s" % (path, e)
            continue
    if resp is None:
        raise RuntimeError(
            "生视频直连：常见路径均不可用（/videos/generations、/video/generations、/videos）。\n"
            "→ 多数中转的视频 API 路径/鉴权与生图不同，需厂商文档。\n"
            "→ 上次错误：%s" % (last_err or "无响应"))

    refs = _extract_video_refs(resp)
    concrete = [r for r in refs if r[0] in ("b64", "url")]
    jobs = [r for r in refs if r[0] == "job"]
    if concrete:
        kind, val = concrete[0]
        if kind == "b64":
            import base64
            return base64.b64decode(val)
        return _fetch_bytes(val, key)

    if jobs:
        raise RuntimeError(
            "生视频直连返回了异步任务 id=%s（路径 %s），但本桌面端短轮询未实现该厂商的查询协议。\n"
            "→ 请用支持同步返回 url/b64 的中转，或继续走 Comfy 图生视频/文生视频阶段。\n"
            "→ 响应摘要：%s"
            % (jobs[0][1], used, json.dumps(resp, ensure_ascii=False)[:280]))

    raise RuntimeError(
        "生视频直连没有返回可下载视频（路径 %s）：%s"
        % (used, json.dumps(resp, ensure_ascii=False)[:300]))


def _run_vid_direct_shot(self, shot):
    """stage=vid_direct：不提交 Comfy，直连中转写 clips/镜NNN。"""
    params = dict(self.job_params or self.settings)
    if not _vid_direct_active(params):
        raise WorkflowError(
            "生视频直连未启用或配置不齐。\n"
            "→ 到「生图生视频」页填齐 vid_api_base / Key / 模型，并打开「启用生视频直连」。\n"
            "→ 未开启时请用 stage=i2v（静转动）或 stage=t2v / r2v。")
    csvp = self.csv_path(params)
    ep = self.episode_dir(params)
    clips_dir = os.path.join(ep, "clips")
    row = _shot_row_for(csvp, shot)
    if not row:
        raise WorkflowError("分镜表里没有第 %s 镜（%s）" % (shot, csvp))
    prompt = str(row.get("画面提示词") or "").strip()
    if not prompt:
        raise WorkflowError("第 %s 镜没有画面提示词，无法直连生视频" % shot)
    try:
        _fps, _nf, _mot, _cam = _resolve_vid_motion(params, None)
        with self.lock:
            self.pipeline_log.append({
                "level": "info",
                "text": "生视频直连 fps=%s frames=%s motion=%s camera_fixed=%s（尽力传）"
                        % (_fps, _nf, _mot, _cam),
            })
    except Exception:
        pass
    try:
        raw = _gen_one_video(params, prompt)
    except Exception as e:
        raise WorkflowError(
            "生视频直连失败（第 %s 镜）：%s\n"
            "→ 厂商依赖：OpenAI 兼容视频端点（路径/异步协议因中转而异）；"
            "也可改用 Comfy 的 i2v / t2v / r2v。" % (shot, e))
    if not raw or len(raw) < 64:
        raise WorkflowError("生视频直连返回内容过小，已拒绝落盘（第 %s 镜）" % shot)
    return _save_video_bytes(raw, os.path.join(clips_dir, "镜%03d" % int(shot)))


def _shot_row_for(csvp, index):
    """读分镜表第 index 行（1-based）。读不到返回 {}。"""
    try:
        rows = storyboard.read_shots(csvp)
    except Exception:
        return {}
    i = int(index) - 1
    return rows[i] if 0 <= i < len(rows) else {}


def _has_cjk(text):
    """是否含中日韩字符。"""
    return any("\u4e00" <= ch <= "\u9fff" or "\u3040" <= ch <= "\u30ff"
               for ch in str(text or ""))


#: 翻译缓存：同一句中文只翻一次。
#  ⚠️ 按「原文」做键而不是按镜号 —— 用户改一镜提示词后，只有那一镜会重翻。
_PROMPT_XLATE_CACHE = {}
_PROMPT_XLATE_LOCK = threading.Lock()


def _translate_for_sd(text, params, timeout=90):
    """把中文画面描述翻成英文，好让 SD1.5 的 CLIP 真正读懂。

    ⭐⭐ 为什么必须有这一步（这是「图不按提示词生成」的根因）：
       SD1.5 / SDXL 的 CLIP 文本编码器**只训练过英文**。
       实测把「雨夜的老宅门前，青石台阶湿冷，少女撑着黑伞」喂进去，
       分词结果是 ['é','Ľ','¨','å¤','ľ','ç',...] —— 55 个 UTF-8 字节碎片，
       **模型完全无法理解**。也就是说中文提示词等于没写，
       模型只看到了前面那段英文画风串，于是画面必然和描述对不上。

    ⚠️ 只用**文本模型**（llm_base_url/llm_model），不碰出图中转的余额。
    ⚠️ 失败一律**原样返回中文**（宁可画不准，也不能因为翻译挂了就不出图）。
    ⭐ 开头的中文景别**不走翻译**，直接换成 `_SHOT_SIZE_EN` 里的固定术语
       （见该常量的说明：机器翻译会把「全景」译成 Panoramic view）。
    """
    txt = str(text or "").strip()
    if not txt or not _has_cjk(txt):
        return txt                      # 纯英文：不用翻，省钱也省时间

    # ⭐ 先摘景别。翻译只处理正文，最后再把标准术语拼回开头。
    size_en, body_zh = _split_shot_size(txt)
    if size_en and not body_zh:
        return size_en                  # 整句就是一个景别
    src = body_zh if size_en else txt
    cache_key = src if size_en else txt

    with _PROMPT_XLATE_LOCK:
        hit = _PROMPT_XLATE_CACHE.get(cache_key)
    if hit:
        return _reinforce_sd_glossary(txt, (size_en + ", " + hit) if size_en else hit, params)

    base = _norm_api_base((params or {}).get("llm_base_url") or "")
    key = str((params or {}).get("llm_api_key") or "").strip()
    model = str((params or {}).get("llm_model") or "").strip()
    if not (base and key and model):
        # ⭐ 没配文本模型时**不再直接放弃**：退回免费的 Google 翻译。
        #    实测 ds.redromance.pro 会对非浏览器 UA 返回 Cloudflare 1010，
        #    文本模型整条路都不可用；而 Google 的 gtx 接口国内可直连，
        #    翻译质量足够 SD 用（「雨夜的老宅门前…」→ 通顺英文）。
        return _reinforce_sd_glossary(txt, _translate_google(src), params)

    sys_prompt = (
        "You are a prompt engineer for Stable Diffusion. "
        "Translate the user's Chinese shot description into ONE concise English "
        "image prompt. Rules: keep concrete visual details (place, time, weather, "
        "objects, character appearance, action, camera framing, lighting). "
        "Do NOT add new elements. Do NOT add quality boilerplate. "
        "Output ONLY the English prompt, no quotes, no explanation."
    )
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": src},
        ],
        "temperature": 0.2,
        "max_tokens": 400,
        "stream": False,
    }
    req = urllib.request.Request(
        base + "/chat/completions", data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key,
                 "User-Agent": "drama-desktop/1.0"})
    try:
        with _urlopen_via_proxy_fallback(req, timeout=timeout, url=base) as r:
            raw = r.read().decode("utf-8", "replace")
        out = _parse_chat_text(raw)
        if not out:
            return txt
        # ⚠️ 模型经常把专有名词原样保留成中文，例如
        #    「...looking up at the three characters “承泽记”」。
        #    这**不是失败** —— 直接整段丢弃会退化成「永远翻不出来」。
        #    做法：把残留的中文片段去掉，只要还剩足够的英文就用它。
        out = _strip_cjk(out)
        out = " ".join(out.split()).strip(" ,.;")
        if len(out) < 12:
            return txt                  # 剩不下有效英文才放弃
        # ⭐⭐ 质量闸门：拦住「把思考过程当译文」的坏输出。
        #    ── 实测踩到（镜008）────────────────────────────────────
        #    推理模型偶尔会把**内心独白**原样吐出来，例如：
        #      "We need answer only English prompt. Translate Chinese: ... 
        #       Maybe typo for ... Hmm. Need translate not interpret too much.
        #       ... Output only English."
        #    这段被当成译文写进 pos_en ⇒ SD 读到一堆元讨论，
        #    画面自然完全跑偏（实测那张「发光柱子」就是它）。
        #    判据：出现这些**只可能来自指令/思考**的短语就判为坏输出。
        #    坏输出直接走 Google 兜底 —— 宁可翻得朴素，也不能让思考过程进 CLIP。
        if _looks_like_meta_reasoning(out):
            return _reinforce_sd_glossary(txt, _translate_google(txt), params)
        out = out[:1200]
        with _PROMPT_XLATE_LOCK:
            _PROMPT_XLATE_CACHE[cache_key] = out
        out = (size_en + ", " + out) if size_en else out
        return _reinforce_sd_glossary(txt, out, params)
    except Exception:
        # ⭐ 文本模型不可用时（Cloudflare 1010 / 超时 / 额度耗尽）走免费兜底。
        #    之前这里直接 `return txt`，等于把中文原样喂给 CLIP ——
        #    也就是「翻译看起来配好了、实际永远没生效」，图自然不按提示词出。
        g = _translate_google(src)
        out = (size_en + ", " + g) if size_en else g
        return _reinforce_sd_glossary(txt, out, params)


def _translate_google(text, timeout=30):
    """Google 翻译的免费 gtx 接口（无需 Key）。

    ⭐ 为什么留这条兜底：用户的文本模型中转可能整条挂掉（实测 403/1010），
       而 SD1.5 拿中文等于没写提示词。宁可换一条不依赖 Key 的路，
       也不要让「翻译」变成永远不生效的死代码。
    ⚠️ 失败一律返回原文 —— 翻译挂了也不能阻断出图。
    """
    txt = str(text or "").strip()
    if not txt or not _has_cjk(txt):
        return txt
    try:
        q = urllib.parse.urlencode({
            "client": "gtx", "sl": "zh-CN", "tl": "en", "dt": "t", "q": txt})
        req = urllib.request.Request(
            "https://translate.googleapis.com/translate_a/single?" + q,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        segs = (data[0] if isinstance(data, list) and data else []) or []
        out = "".join(s[0] for s in segs if isinstance(s, list) and s and s[0])
        out = " ".join(str(out).split()).strip(" ,.;")
        if len(out) < 8:
            return txt
        with _PROMPT_XLATE_LOCK:
            _PROMPT_XLATE_CACHE[txt] = out
        return out
    except Exception:
        return txt



#: 中文画面词 -> SD 必须保留的英文锚点（防 Google/LLM 译歪）
#: 实测：红盖头->hijab、红嫁衣->wedding dress => juggernaut 画出现代婚礼。
_SD_TERM_FORCE = (
    ("旧花轿", "old weathered wooden Chinese bridal palanquin (huajiao / jiaozi), NOT a motor car"),
    ("花轿", "traditional Chinese wooden bridal palanquin (jiaozi / huajiao), red curtains, carried by bearers, NOT a car"),
    ("红嫁衣", "traditional Chinese red bridal hanfu gown (NOT modern western wedding dress)"),
    ("嫁衣", "traditional Chinese red bridal hanfu"),
    ("红盖头", "red Chinese bridal veil cloth held in hand (NOT hijab, NOT bouquet)"),
    ("盖头", "red Chinese bridal veil cloth"),
    ("轿帘", "red palanquin curtain"),
    ("媒婆", "middle-aged plump Chinese matchmaker auntie in traditional jacket-skirt (aoqun), matronly face, NOT young beauty"),
    ("沈府", "Shen family residence, traditional Chinese courtyard house"),
    ("青砖", "grey-green brick alley"),
    ("灯笼", "paper lantern warm glow"),
    ("油灯", "oil lamp warm light"),
    ("布鞋", "worn cloth shoes"),
    ("汉服", "hanfu"),
    ("袄裙", "traditional Chinese jacket and skirt"),
    ("油纸伞", "oil-paper umbrella"),
    ("红灯笼", "red paper lantern"),
    ("后巷", "back alley of traditional Chinese residence"),
    ("小门", "small side gate of courtyard house"),
)

#: 译完后的坏词替换（不区分大小写）
_SD_BAD_EN_REPLACEMENTS = (
    # 长词优先，避免 "red wedding dress" 被拆成 "red " + hanfu
    (r"\bred\s+hijab\b", "red Chinese bridal veil cloth"),
    (r"\bhijab\b", "Chinese bridal veil cloth"),
    (r"\bred\s+wedding\s+dress\b", "traditional Chinese red bridal hanfu gown"),
    (r"\bwedding\s+dress\b", "traditional Chinese red bridal hanfu gown"),
    (r"\bwedding\s+gown\b", "traditional Chinese red bridal hanfu gown"),
    (r"\bstrapless\b", "fully covered traditional sleeves"),
    (r"\bbouquet\b", "no bouquet"),
    (r"\bmodern\s+wedding\b", "traditional Chinese wedding"),
    (r"\bold\s+sedan\s+chair\b", "old wooden Chinese bridal palanquin (huajiao)"),
    (r"\bbridal\s+sedan\s+chair\b", "wooden Chinese bridal palanquin (huajiao)"),
    (r"\bsedan\s+chair\b", "wooden Chinese bridal palanquin (huajiao)"),
    (r"\bsedan\s+curtain\b", "palanquin curtain"),
)


def _reinforce_sd_glossary(zh_src, en_out, params=None):
    """按中文原文把关键物件锚回英文提示词，并清掉已知坏译。"""
    zh = str(zh_src or "")
    en = str(en_out or "").strip()
    if not en:
        return en
    try:
        for pat, rep in _SD_BAD_EN_REPLACEMENTS:
            en = re.sub(pat, rep, en, flags=re.I)
        extras = []
        matched_zh = set()
        for z, e in _SD_TERM_FORCE:
            if z not in zh:
                continue
            # 已匹配更长中文词则跳过其子串（旧花轿 ⊃ 花轿）
            if any((z != mz and z in mz) for mz in matched_zh):
                continue
            matched_zh.add(z)
            if ("palanquin" in e.lower() or "jiaozi" in e.lower() or "huajiao" in e.lower()) and ("palanquin" in en.lower() or "jiaozi" in en.lower() or "huajiao" in en.lower()):
                continue
            if "hanfu" in e.lower() and "hanfu" in en.lower():
                continue
            if "veil cloth" in e.lower() and ("veil cloth" in en.lower() or ("veil" in en.lower() and "hijab" not in en.lower())):
                continue
            if "matchmaker" in e.lower() and "matchmaker" in en.lower():
                continue
            if "lantern" in e.lower() and "lantern" in en.lower():
                continue
            if "oil lamp" in e.lower() and "oil lamp" in en.lower():
                continue
            if "cloth shoes" in e.lower() and "cloth shoes" in en.lower():
                continue
            extras.append(e)
        g = ""
        if isinstance(params, dict):
            g = str(params.get("custom_genre") or params.get("genre") or "")
        if any(k in g for k in ("古言", "古风", "宫廷", "穿越", "宅斗")):
            if "ancient chinese" not in en.lower() and "hanfu" not in en.lower():
                extras.append("ancient Chinese period setting, historical costume")
        # 花轿/盖头等关键主体前置加锁，避免被画风串淹没
        front = []
        if "旧花轿" in zh or "花轿" in zh or (("轿" in zh) and ("轿帘" in zh or "轿顶" in zh)):
            front.append("(main subject: old weathered wooden Chinese bridal palanquin huajiao with carved roof and red curtains:1.45)")
            front.append("the bridal palanquin fills the midground as hero prop")
        if "红盖头" in zh or "盖头" in zh:
            front.append("(red Chinese bridal veil cloth in hand:1.2)")
        if "红嫁衣" in zh or "嫁衣" in zh:
            front.append("(traditional Chinese red bridal hanfu:1.2)")
        if front:
            en = ", ".join(front) + ", " + en
        if extras:
            en = en.rstrip(" ,.;") + ", " + ", ".join(extras)
        if any(z in zh for z in ("花轿", "嫁衣", "盖头", "媒婆")):
            if "no modern western wedding" not in en.lower():
                en += ", no modern western wedding gown, no bouquet, no hijab"
        # 空镜花轿：未点名角色时禁止加人。
        # ⚠️ 不能用裸字「人/女/娘」——「无人」「空镜」会被误判成有人，空镜锁整段失效。
        _people_marks = ("苏小满", "媒婆", "沈砚白", "新娘", "姑娘", "公子", "男子", "女子", "妇人")
        if ("花轿" in zh or "轿" in zh) and not any(n in zh for n in _people_marks):
            if "no people" not in en.lower() and "no human" not in en.lower():
                en += (", empty alley establishing shot, absolutely no people, no woman, "
                       "no portrait, no face, hero prop is the wooden bridal palanquin only, "
                       "wide establishing framing, environment supports the palanquin")
        # 空镜/建立镜头通用：提示词写了空镜/远景/无人且未点名角色
        _estab = ("空镜", "建立", "远景", "无人", "空无一人", "只有")
        if any(k in zh for k in _estab) and not any(n in zh for n in _people_marks):
            if "establishing shot" not in en.lower():
                en += ", establishing shot, environment and key props dominate, no portrait subject"
        return " ".join(en.split()).strip(" ,.;")
    except Exception:
        return str(en_out or "").strip()


#: 连续中文/日文/全角标点片段
_CJK_RUN = re.compile(r"[\u3000-\u303f\u3040-\u30ff\u3400-\u4dbf"
                      r"\u4e00-\u9fff\uff00-\uffef]+")


def _strip_cjk(text):
    """去掉中文字符，顺便清掉因此留下的空引号和多余标点。"""
    s = _CJK_RUN.sub(" ", str(text or ""))
    s = re.sub(r"[“”\"'‘’]\s*[“”\"'‘’]", " ", s)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s+([,.;:])", r"\1", s)
    return s.strip()


def _parse_chat_text(raw):
    """从 chat 响应里取正文。兼容普通 JSON 和 **SSE 流**。

    ⚠️ 实测某些中转（ds.redromance.pro）**无视 `stream:false`**，
       照样返回 `data: {...}` 的 SSE 流。直接 json.loads 会抛
       JSONDecodeError，然后被上层静默吞掉 —— 表现为「翻译永远不生效」。
    """
    raw = (raw or "").strip()
    if not raw:
        return ""
    # 普通 JSON
    if raw.startswith("{"):
        try:
            j = json.loads(raw)
            return (((j.get("choices") or [{}])[0].get("message") or {})
                    .get("content") or "").strip()
        except Exception:
            pass
    # SSE：逐行拼 delta.content
    parts = []
    # ⭐ 推理模型（deepseek-v4.1-flash 等）的正文可能全在 `reasoning_content`，
    #    而 `content` 一直为空。实测：不关思考模式时 content=""、reasoning_content
    #    里却是完整答案，于是这里拼出空串 ⇒ 上层报「模型没有返回可用内容」。
    #    策略：优先用 content；整段都没 content 时才退回 reasoning_content。
    reason = []
    for line in raw.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            j = json.loads(payload)
        except Exception:
            continue
        ch = (j.get("choices") or [{}])[0]
        d = ch.get("delta") or {}
        piece = d.get("content")
        if piece:
            parts.append(piece)
        rc = d.get("reasoning_content")
        if rc:
            reason.append(rc)
        # 少数实现把整段放在 message 里
        m = ch.get("message") or {}
        if m.get("content") and not piece:
            parts.append(m["content"])
    out = "".join(parts).strip()
    if out:
        return out
    # content 全空 ⇒ 退回思考内容（至少比空串有用；调用方可再裁剪）
    return "".join(reason).strip()


def _sdxl_mp_floor(ckpt):
    """SDXL 系列模型的安全像素量下限。

    ⭐⭐ 为什么必须有（实测对照，别删）──────────────────────────────
    SDXL 按 1024×1024（≈1.05MP）训练。像素量低于约 0.9MP 时，
    采样落到了训练分布之外，模型会「不知道该怎么排布画面」：
      · 构图崩坏 —— 出现整块的抽象几何、发光柱子、无意义的门框；
      · 人物比例错乱、肢体粘连；
      · 提示词里的具体物件（花轿、青砖巷）基本不出现。
    实测同一提示词下：
      0.5MP / 544×968  → 一张门框 + 一根发光柱子（完全不是雨巷）
      1.0MP / 768×1368 → 雨夜巷子、破轿、灯笼都对
      1.2MP / 832×1472 → 细节最好
    而 UI 的 hint 早就写了「SDXL 请用 1.0~2.0」，但**没有任何强制**，
    用户把滑杆拉到 0.5（SD1.5 时代的经验值）就会静默出一堆废图，
    而且报错为「成功」，极难自查。

    返回 0 表示不是 SDXL（SD1.5 可以放心用小像素量换速度）。
    """
    low = str(ckpt or "").lower()
    if not low:
        return 0.0
    # 只认**明确是 SDXL 架构**的家族。SD1.5 的 animagine 之类不存在，
    # 但 pony/illustrious/noob 这些常见 SDXL 微调必须覆盖到。
    if any(k in low for k in ("xl", "pony", "illustrious", "noob",
                              "juggernaut", "dreamshaperxl")):
        return 1.0
    return 0.0


def _clamp_img_megapixels(params):
    """把 `img_megapixels` 抬到当前 checkpoint 的安全下限。

    ⚠️ 只抬不降：用户主动想要更大（2.0）时不干预 —— 那是画质选择，不是错误。
    ⚠️ 必须在下发 prompt **之前**调用，否则 ComfyUI 已经按 0.5 建好空潜空间了。
    """
    try:
        mp = float((params or {}).get("img_megapixels") or 0)
    except (TypeError, ValueError):
        return None
    floor = _sdxl_mp_floor((params or {}).get("ckpt"))
    if floor and mp and mp < floor:
        return floor
    return None


def _shot_prompt_for(row, style_preset, style, anchor=""):
    """拼出这一镜的正向提示词 —— 与 DramaStoryboardLoad 的拼法保持一致。

    ⚠️ 顺序必须是 style → 画面提示词 → 一致性锚，与 nodes.py 的
       `bits = [style, pos, anchor, lora]` 对齐；顺序变了出图风格会漂。
    """
    bits = []
    st = str(style or "").strip()
    if st:
        bits.append(st)
    pos = str((row or {}).get("画面提示词") or "").strip()
    if pos:
        bits.append(pos)
    an = str(anchor or "").strip()
    if an:
        bits.append(an)
    return ", ".join(bits)


def _shot_prompt_local(row, params):
    """本地 SD 专用：中文先翻成英文，再按同样的顺序拼。

    ⭐ 本地 SD1.5/SDXL 的 CLIP 只认英文，中文会被切成字节碎片
       （见 _translate_for_sd 的说明）。所以本地这条路必须翻译；
       而直连的中转（GPT-Image 一类）原生支持中文，**不需要翻**。
    """
    style = str((params or {}).get("style") or "").strip()
    anchor = str((params or {}).get("consistency_anchor") or "").strip()
    pos = str((row or {}).get("画面提示词") or "").strip()
    if pos:
        pos = _translate_for_sd(pos, params)
    if anchor:
        anchor = _translate_for_sd(anchor, params)
    # 情节一致性：主体描述必须在画风串之前。
    # CLIP 注意力靠前；原先 style 22 词打头会把花轿等关键物件挤到后段。
    bits = [x for x in (pos, style, anchor) if x]
    out = ", ".join(bits)
    # 风格包 trigger（通用，不绑剧集）
    try:
        out = stylepacks.inject_style_trigger(out, params)
    except Exception:
        pass
    # 本地拼词路径：无 app 日志，仅补齐人物/动作标签
    try:
        miss = _prompt_missing_person_action(out)
        if miss:
            out, _applied = _force_align_person_action(out, miss)
    except Exception:
        pass
    return out


# -*- coding: utf-8 -*-
# Phase-2 helper functions — inserted before _resolve_img_seed in app.py

# ── Phase-2 helpers：ControlNet / ref aspect / video motion ───────────

_CN_DEFAULTS = {
    "canny":    {"weight": 0.7,  "end": 0.6},
    "softedge": {"weight": 0.65, "end": 0.65},
    "depth":    {"weight": 0.65, "end": 0.6},
    "openpose": {"weight": 0.85, "end": 0.85},
}

_CN_NODE_TYPES = (
    "ControlNetApply", "ControlNetApplyAdvanced", "ControlNetApplySD3",
    "ControlNetLoader", "SetUnionControlNetType",
    "easy controlnetLoader", "easy controlnetLoaderAdvanced",
    "easy applyControlnet", "ControlNetApply (Advanced)",
    "AIO_Preprocessor", "CannyEdgePreprocessor", "ZoeDepthMapPreprocessor",
    "OpenposePreprocessor", "SoftEdgePreprocessor", "MiDaSDepthMapPreprocessor",
)


def _truthy(v):
    if isinstance(v, bool):
        return v
    s = str(v or "").strip().lower()
    return s in ("1", "true", "yes", "on", "y")


def _cn_defaults_for(cn_type):
    t = str(cn_type or "depth").strip().lower()
    if t not in _CN_DEFAULTS:
        t = "depth"
    return t, dict(_CN_DEFAULTS[t])


def _resolve_cn_params(params, slot=None):
    """全局 cn_* ← 镜级 cn_type/weight/end 覆盖。"""
    p = params or {}
    sl = slot if isinstance(slot, dict) else {}
    enabled = _truthy(p.get("cn_enabled"))
    cn_type = str(sl.get("cn_type") or p.get("cn_type") or "depth").strip().lower()
    typ, dflt = _cn_defaults_for(cn_type)
    weight = sl.get("cn_weight") if sl.get("cn_weight") is not None else p.get("cn_weight")
    end = sl.get("cn_end") if sl.get("cn_end") is not None else p.get("cn_end")
    start = p.get("cn_start")
    try:
        weight = float(weight) if weight is not None and str(weight).strip() != "" else dflt["weight"]
    except Exception:
        weight = dflt["weight"]
    try:
        end = float(end) if end is not None and str(end).strip() != "" else dflt["end"]
    except Exception:
        end = dflt["end"]
    try:
        start = float(start) if start is not None and str(start).strip() != "" else 0.0
    except Exception:
        start = 0.0
    return {
        "enabled": enabled,
        "type": typ,
        "weight": weight,
        "end": end,
        "start": start,
    }



_VIDEO_SAMPLER_MARKS = ("wan", "ltx", "i2v", "视频", "video", "静转", "动图")


def _is_video_sampler(node):
    """采样器节点是否是**视频**采样器（按标题判定）。

    工作流里出图 KSampler 和 i2v 采样器是两类节点，`img_cfg` 只该进出图那个。
    标题是生成器写的，所以给多组候选词；判不出来就按「出图」处理（保守）。
    """
    title = str(((node or {}).get("_meta") or {}).get("title") or "").lower()
    return any(m in title for m in _VIDEO_SAMPLER_MARKS)


def apply_consistency_params(prompt, params, shot_meta=None, app=None):
    """单源一致性注入：把 MediaPage 旋钮写进 API prompt 里**所有**匹配节点。

    本地 Comfy 与仙宫云 remote 都走 build_prompt → 本函数，避免双份逻辑分叉。
    返回 stats：各类型命中节点数（供日志/自检/单测）。

    覆盖：
      · 全部 KSampler：seed / cfg / sampler_name / steps / denoise
      · 负向 CLIPTextEncode（title 含 负/neg）
      · 全部 LoraLoader：lora_name / strength_*（有 style_lora* 时）
      · easy ipadapterApply：按出现顺序写角色/场景权重
      · ControlNet*（cn_enabled 时）：strength/weight/end/start
    """
    p = dict(params or {})
    sl = shot_meta if isinstance(shot_meta, dict) else {}
    # 镜级覆盖（与 zone2 meta 白名单对齐）
    for k in ("img_seed", "img_cfg", "img_sampler", "img_steps", "i2i_denoise",
              "negative_prompt", "style_lora", "style_lora_strength",
              "ipa_weight_char", "ipa_weight_scene",
              "cn_enabled", "cn_type", "cn_weight", "cn_end", "cn_start"):
        if sl.get(k) is not None and str(sl.get(k)).strip() != "":
            p[k] = sl.get(k)

    stats = {
        "ksampler": 0, "neg": 0, "lora": 0, "ipa": 0, "cn": 0,
        "seed": None, "cfg": None, "sampler": None, "steps": None,
    }
    prompt = prompt or {}

    # ── seed / cfg / sampler / steps / denoise → 全部 KSampler ──
    try:
        _seed = _resolve_img_seed(p, sl if sl else None)
    except Exception:
        _seed = None
    stats["seed"] = _seed
    _cfg = p.get("img_cfg")
    _samp = str(p.get("img_sampler") or "").strip()
    _steps = p.get("img_steps")
    _den = p.get("i2i_denoise")
    _neg = str(p.get("negative_prompt") or "").strip()
    stats["cfg"] = _cfg
    stats["sampler"] = _samp or None
    stats["steps"] = _steps

    for _nid, _node in list(prompt.items()):
        if not isinstance(_node, dict):
            continue
        _ct = _node.get("class_type") or ""
        _ins = _node.setdefault("inputs", {})
        if _ct in ("KSampler", "KSamplerAdvanced"):
            touched = False
            if _seed is not None:
                try:
                    _ins["seed"] = int(_seed)
                    touched = True
                except Exception:
                    pass
                if "control_after_generate" in _ins:
                    _ins["control_after_generate"] = "fixed"
                # Advanced 用 noise_seed
                if _ct == "KSamplerAdvanced" and "noise_seed" in _ins:
                    try:
                        _ins["noise_seed"] = int(_seed)
                    except Exception:
                        pass
            # ⚠️ img_cfg 是**出图**参数，不要写进视频采样器：
            #    工作流里同时有出图 KSampler（#47）和 i2v 采样器（#76 Wan），
            #    无差别广播会把「运动强度」在 #76 上写的值覆盖掉。
            if _cfg is not None and str(_cfg).strip() != "" \
                    and not _is_video_sampler(_node):
                try:
                    _ins["cfg"] = float(_cfg)
                    touched = True
                except Exception:
                    pass
            if _samp:
                _sn = _samp
                _low = _samp.lower().replace(" ", "_")
                if _low in ("euler", "euler_ancestral", "dpmpp_2m", "dpmpp_sde",
                            "ddim", "uni_pc", "lms", "heun", "dpm_2"):
                    _sn = _low
                if "sampler_name" in _ins or _ct == "KSampler":
                    _ins["sampler_name"] = _sn
                    touched = True
            if _steps is not None and str(_steps).strip() != "":
                try:
                    _ins["steps"] = int(float(_steps))
                    touched = True
                except Exception:
                    pass
            if _den is not None and str(_den).strip() != "":
                try:
                    _ins["denoise"] = float(_den)
                    touched = True
                except Exception:
                    pass
            if touched:
                stats["ksampler"] += 1

        if _neg and _ct == "CLIPTextEncode":
            _meta = (_node.get("_meta") or {})
            _title = str(_meta.get("title") or "")
            _is_neg = ("负" in _title) or ("neg" in _title.lower())
            if _is_neg:
                _ins["text"] = _neg
                stats["neg"] += 1

        if _ct == "LoraLoader":
            style_lora = str(p.get("style_lora") or "").strip()
            st_raw = p.get("style_lora_strength")
            if style_lora:
                _ins["lora_name"] = style_lora
            if st_raw is not None and str(st_raw).strip() != "":
                try:
                    st = float(st_raw)
                    _ins["strength_model"] = st
                    _ins["strength_clip"] = st
                    stats["lora"] += 1
                except Exception:
                    pass
            elif style_lora:
                stats["lora"] += 1

    # IPA：按出现顺序 → 角色 / 场景
    ipa_nodes = [nid for nid, n in prompt.items()
                 if isinstance(n, dict) and (n.get("class_type") == "easy ipadapterApply")]
    if len(ipa_nodes) >= 1:
        w = p.get("ipa_weight_char")
        if w is not None and str(w).strip() != "":
            try:
                prompt[ipa_nodes[0]].setdefault("inputs", {})["weight"] = float(w)
                stats["ipa"] += 1
            except Exception:
                pass
    if len(ipa_nodes) >= 2:
        w = p.get("ipa_weight_scene")
        if w is not None and str(w).strip() != "":
            try:
                prompt[ipa_nodes[1]].setdefault("inputs", {})["weight"] = float(w)
                stats["ipa"] += 1
            except Exception:
                pass

    # ControlNet（无节点则 _cn_inject 内部 skip）
    try:
        stats["cn"] = int(_cn_inject_into_prompt(app, prompt, p, sl if sl else None) or 0)
    except Exception as _cn_e:
        if app is not None:
            try:
                app._log("ControlNet 注入跳过：%s" % str(_cn_e)[:140], "warn")
            except Exception:
                pass

    if app is not None:
        try:
            app._log(
                "一致性单源注入 ksampler=%d neg=%d lora=%d ipa=%d cn=%d "
                "seed=%s cfg=%s sampler=%s steps=%s"
                % (stats["ksampler"], stats["neg"], stats["lora"], stats["ipa"],
                   stats["cn"], stats["seed"], stats["cfg"],
                   stats["sampler"] or "-", stats["steps"]),
                "info")
        except Exception:
            pass
    return stats


def _cn_inject_into_prompt(app, prompt, params, slot=None):
    """若 prompt 含 ControlNet / easy controlnet 节点则注入权重；否则 log skip。"""
    cn = _resolve_cn_params(params, slot)
    if not cn["enabled"]:
        return 0
    hit = 0
    for nid, node in list((prompt or {}).items()):
        ct = str((node or {}).get("class_type") or "")
        ctl = ct.lower().replace(" ", "")
        is_cn = (
            ct in _CN_NODE_TYPES
            or "controlnet" in ctl
            or ctl.startswith("easycontrolnet")
            or "applycontrolnet" in ctl
        )
        if not is_cn:
            continue
        ins = (node or {}).setdefault("inputs", {})
        if "strength" in ins or "ControlNetApply" in ct or "applycontrolnet" in ctl:
            ins["strength"] = float(cn["weight"])
            hit += 1
        if "weight" in ins:
            ins["weight"] = float(cn["weight"])
            hit += 1
        for k in ("end_percent", "endingControlStep", "end"):
            if k in ins:
                ins[k] = float(cn["end"])
                hit += 1
        if "strength" not in ins and "weight" not in ins:
            if "control_net_name" in ins or "controlNet" in ins or "control_net" in ins:
                hit += 1
        for k in ("start_percent", "startingControlStep", "start"):
            if k in ins:
                ins[k] = float(cn["start"])
        if "end_percent" not in ins and "percent" in ins:
            try:
                ins["percent"] = float(cn["weight"])
            except Exception:
                pass
    if hit <= 0:
        try:
            app._log(
                "ControlNet 已启用(type=%s weight=%s end=%s)但工作流无 CN 节点，已 skip"
                % (cn["type"], cn["weight"], cn["end"]), "warn")
        except Exception:
            pass
        return 0
    try:
        app._log(
            "ControlNet 注入 type=%s weight=%s start=%s end=%s hits=%d"
            % (cn["type"], cn["weight"], cn["start"], cn["end"], hit), "info")
    except Exception:
        pass
    return hit


def _resolve_vid_motion(params, slot=None):
    """返回 (fps:int, num_frames:int, motion:float, camera_fixed:bool)。
    num_frames=0/空 → 用 duration×fps。"""
    p = params or {}
    sl = slot if isinstance(slot, dict) else {}
    try:
        fps = int(float(p.get("vid_fps") if p.get("vid_fps") is not None else 24))
    except Exception:
        fps = 24
    if fps <= 0:
        fps = 24
    nframes = None
    if isinstance(sl, dict) and sl.get("vid_num_frames") not in (None, ""):
        nframes = sl.get("vid_num_frames")
    else:
        nframes = p.get("vid_num_frames")
    try:
        nframes = int(float(nframes)) if nframes is not None and str(nframes).strip() != "" else 0
    except Exception:
        nframes = 0
    motion = None
    if isinstance(sl, dict) and sl.get("motion_strength") is not None:
        motion = sl.get("motion_strength")
    else:
        motion = p.get("motion_strength")
    try:
        motion = float(motion) if motion is not None and str(motion).strip() != "" else 0.5
    except Exception:
        motion = 0.5
    if isinstance(sl, dict) and "camera_fixed" in sl:
        camfix = _truthy(sl.get("camera_fixed"))
    else:
        camfix = _truthy(p.get("camera_fixed"))
    if nframes <= 0:
        dur_raw = None
        if isinstance(sl, dict):
            dur_raw = sl.get("vid_duration")
        if dur_raw in (None, ""):
            dur_raw = p.get("vid_duration") or p.get("i2v_v2_duration") or 5
        try:
            dur = float(str(dur_raw).strip() or 5)
        except Exception:
            dur = 5.0
        nframes = max(1, int(round(dur * fps)))
    return fps, nframes, motion, camfix


def _vid_motion_inject_into_prompt(app, prompt, params, slot=None):
    """尽力把 fps / frames / motion / camera_fixed 写入 Wan/i2v 相关节点。"""
    fps, nframes, motion, camfix = _resolve_vid_motion(params, slot)
    hit = 0
    for nid, node in list((prompt or {}).items()):
        ct = str((node or {}).get("class_type") or "")
        ins = (node or {}).setdefault("inputs", {})
        ctl = ct.lower()
        if ct in ("Wan22ImageToVideoLatent", "WanImageToVideo", "ImageToVideoLatent",
                  "LTXVImgToVideo", "EmptyLTXVLatentVideo", "CreateVideo"):
            if "fps" in ins:
                ins["fps"] = int(fps); hit += 1
            if "frame_rate" in ins:
                ins["frame_rate"] = int(fps); hit += 1
            for k in ("length", "num_frames", "frames", "frame_count"):
                if k in ins and nframes:
                    ins[k] = int(nframes); hit += 1
        if "motion" in ctl or ct in ("WanMotionControllerModel",) or "i2v" in ctl:
            for k in ("motion_strength", "motion_score", "strength", "motion"):
                if k in ins:
                    ins[k] = float(motion); hit += 1
        if ct == "KSampler":
            meta = (node or {}).get("_meta") or {}
            title = str(meta.get("title") or "").lower()
            if "motion" in title or "i2v" in title or "视频" in title:
                if "cfg" in ins:
                    ins["cfg"] = float(motion) * 10.0 if motion <= 1.5 else float(motion)
                    hit += 1
        if camfix:
            for k in ("camera_fixed", "fixed_camera", "enable_camera_fixed"):
                if k in ins:
                    ins[k] = True; hit += 1
            if "camera_control" in ins and isinstance(ins.get("camera_control"), str):
                if "fixed" not in str(ins["camera_control"]).lower():
                    ins["camera_control"] = "Fixed"
                    hit += 1
        if ct == "VHS_VideoCombine" and "frame_rate" in ins:
            ins["frame_rate"] = int(fps); hit += 1
    try:
        app._log(
            "视频运动注入 fps=%s frames=%s motion=%s camera_fixed=%s hits=%d"
            % (fps, nframes, motion, camfix, hit), "info")
    except Exception:
        pass
    return hit


def _aspect_ratio_from_size(w, h):
    try:
        w, h = float(w), float(h)
        if w <= 0 or h <= 0:
            return None
        return w / h
    except Exception:
        return None


def _parse_aspect_token(token):
    """'9:16' / '1024x1792' / '1024×1792' → ratio float or None."""
    s = str(token or "").strip().lower().replace("×", "x").replace("*", "x")
    if not s:
        return None
    if ":" in s:
        a, b = s.split(":", 1)
        try:
            return float(a) / float(b)
        except Exception:
            return None
    if "x" in s:
        a, b = s.split("x", 1)
        a = re.findall(r"[\d.]+", a)
        b = re.findall(r"[\d.]+", b)
        if a and b:
            try:
                return float(a[-1]) / float(b[0])
            except Exception:
                return None
    return None


def _image_aspect(path):
    """读本地图片宽高比；失败返回 None。"""
    if not path or not os.path.isfile(str(path)):
        return None
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
            return _aspect_ratio_from_size(w, h)
    except Exception:
        pass
    try:
        import struct
        with open(path, "rb") as f:
            head = f.read(24)
        if head.startswith(b"\x89PNG"):
            w, h = struct.unpack(">II", head[16:24])
            return _aspect_ratio_from_size(w, h)
        if head[:2] == b"\xff\xd8":
            with open(path, "rb") as f:
                data = f.read(256 * 1024)
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    i += 1; continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return _aspect_ratio_from_size(w, h)
                if marker == 0xD9:
                    break
                if marker == 0x00 or marker == 0x01 or (0xD0 <= marker <= 0xD9):
                    i += 2; continue
                seglen = struct.unpack(">H", data[i + 2:i + 4])[0]
                i += 2 + seglen
    except Exception:
        pass
    return None


def _collect_shot_ref_paths(app, params, shot):
    """收集本镜定妆/场景参考的本地绝对路径。"""
    paths = []
    try:
        csvp = app.csv_path(params)
        meta = storyboard.read_meta(csvp)
        slot = meta.get(str(int(shot))) or {}
    except Exception:
        slot = {}
    ep = None
    try:
        ep = app.episode_dir(params)
    except Exception:
        ep = None
    refs = []
    ri = slot.get("ref_image")
    if isinstance(ri, list):
        refs.extend(ri)
    elif isinstance(ri, str) and ri.strip():
        refs.extend([x for x in ri.replace("|", ",").split(",") if x.strip()])
    rs = slot.get("ref_scene")
    if isinstance(rs, list):
        refs.extend(rs)
    elif isinstance(rs, str) and rs.strip():
        refs.append(rs)
    root_candidates = []
    if ep:
        root_candidates += [
            ep,
            os.path.join(ep, "assets"),
            os.path.join(ep, "refs"),
            os.path.join(ep, "refs", "character"),
            os.path.join(ep, "refs", "scene"),
            os.path.join(ep, "character"),
            os.path.join(ep, "scene"),
        ]
    try:
        root_candidates.append(str(params.get("root") or ""))
    except Exception:
        pass
    for r in refs:
        r = str(r or "").strip()
        if not r:
            continue
        cands = [r]
        if not os.path.isabs(r):
            for base in root_candidates:
                if base:
                    cands.append(os.path.join(base, r))
                    cands.append(os.path.join(base, os.path.basename(r)))
        for c in cands:
            if c and os.path.isfile(c):
                paths.append(c)
                break
    return paths, slot


def _check_ref_aspect_gate(app, params, shot=None, channel=""):
    """参考图 aspect ≈ 输出 aspect。
    - 无参考：跳过
    - |Δratio| > 0.15：硬失败
    - 轻微偏差：软警告 + 继续，日志 ref_aspect_mismatch
    """
    if shot is None:
        return
    paths, slot = _collect_shot_ref_paths(app, params, shot)
    if not paths:
        return
    try:
        size, aspect_tok = resolve_direct_size(params, slot)
    except Exception:
        size, aspect_tok = "", str(params.get("img_aspect") or "")
    out_ratio = _parse_aspect_token(size) or _parse_aspect_token(aspect_tok)
    if out_ratio is None:
        out_ratio = _parse_aspect_token(params.get("size"))
    if out_ratio is None:
        try:
            app._log("ref_aspect_gate：无法解析输出比例，跳过校验", "warn")
        except Exception:
            pass
        return
    worst = 0.0
    worst_path = ""
    for pth in paths:
        ar = _image_aspect(pth)
        if ar is None:
            continue
        delta = abs(ar - out_ratio) / max(out_ratio, 1e-6)
        if delta > worst:
            worst = delta
            worst_path = pth
    if worst <= 0.001 or not worst_path:
        return
    msg = ("ref_aspect_mismatch：参考图「%s」宽高比与输出(%.4f)偏差 %.1f%%"
           % (os.path.basename(worst_path), out_ratio, worst * 100.0))
    if worst > 0.15:
        try:
            app._log(msg + " → 硬失败", "error")
        except Exception:
            pass
        raise WorkflowError(
            "参考图比例与出图比例偏差过大（>15%%），已停止区二以免废图。\n"
            "%s\n"
            "→ 请裁切/重导参考图到与 img_aspect / img_direct_size 一致（如 9:16），"
            "或改输出比例后重试。" % msg)
    try:
        app._log(msg + " → 软警告继续", "warn")
        with app.lock:
            app.pipeline_log.append({"level": "warn", "text": msg})
    except Exception:
        pass


def _resolve_img_seed(params, slot=None):
    """全局 img_seed ← 镜级 seed 覆盖；-1 / 空 = 随机。返回 int。"""
    import random
    raw = None
    if isinstance(slot, dict) and slot.get("seed") is not None and str(slot.get("seed")).strip() != "":
        raw = slot.get("seed")
    elif params is not None and params.get("img_seed") is not None and str(params.get("img_seed")).strip() != "":
        raw = params.get("img_seed")
    else:
        raw = 20261103
    try:
        seed = int(float(str(raw).strip()))
    except Exception:
        seed = 20261103
    if seed < 0:
        seed = random.randint(0, 2**31 - 1)
    return seed


def _resolve_vid_seed(params, slot=None):
    import random
    raw = None
    if isinstance(slot, dict) and slot.get("vid_seed") is not None and str(slot.get("vid_seed")).strip() != "":
        raw = slot.get("vid_seed")
    elif isinstance(slot, dict) and slot.get("seed") is not None and str(slot.get("seed")).strip() != "":
        raw = slot.get("seed")
    elif params is not None and params.get("vid_seed") is not None and str(params.get("vid_seed")).strip() != "":
        raw = params.get("vid_seed")
    else:
        raw = params.get("img_seed") if params else 20261103
    try:
        seed = int(float(str(raw).strip()))
    except Exception:
        seed = 20261103
    if seed < 0:
        seed = random.randint(0, 2**31 - 1)
    return seed


def _shot_has_refs(slot, ref_paths=None):
    if ref_paths:
        return True
    if not isinstance(slot, dict):
        return False
    ri = slot.get("ref_image")
    if isinstance(ri, (list, tuple)) and any(str(x or "").strip() for x in ri):
        return True
    if isinstance(ri, str) and ri.strip():
        return True
    if str(slot.get("ref_scene") or "").strip():
        return True
    return False



def _prompt_missing_person_action(prompt):
    """Return ['人物'] / ['动作'] / both when keywords absent. Empty = OK."""
    textp = str(prompt or "")
    person_kw = (
        "人", "男", "女", "角色", "他", "她", "少年", "少女", "老人", "小孩",
        "人物", "主角", "配角", "男子", "女子", "先生", "小姐",
        "person", "man", "woman", "boy", "girl", "character", "he ", "she ",
    )
    action_kw = (
        "站", "坐", "走", "跑", "看", "望", "说", "笑", "哭", "举", "持", "握",
        "推", "拉", "打", "抱", "跪", "躺", "飞", "跳", "转身", "回头", "动作",
        "表情", "挥", "指", "点头", "摇头",
        "stand", "sit", "walk", "run", "look", "hold", "action", "pose", "smile",
    )
    low = textp.lower()
    has_person = any((k.lower() in low) if all(ord(c) < 128 for c in k) else (k in textp) for k in person_kw)
    has_action = any((k.lower() in low) if all(ord(c) < 128 for c in k) else (k in textp) for k in action_kw)
    missing = []
    if not has_person:
        missing.append("人物")
    if not has_action:
        missing.append("动作")
    return missing


def _force_align_person_action(prompt, missing):
    """Append short Liblib-style alignment tags; skip tags already present."""
    tags = []
    base = str(prompt or "").strip()
    # 英文主路径（pos_en / 本地 SD）补英文标签，避免中文标签对 CLIP 无效
    cjk = sum(1 for c in base if "一" <= c <= "鿿")
    use_en = bool(base) and (cjk < max(4, len(base) // 8))
    if "人物" in (missing or []):
        tags.append("clear character subject" if use_en else "清晰人物主体")
    if "动作" in (missing or []):
        tags.append("clear action pose" if use_en else "明确动作姿态")
    applied = []
    for t in tags:
        if t and t not in base:
            applied.append(t)
            base = (base + ", " + t) if base else t
    return base, applied


def _need_person_action_check(app, params, shot=None, slot=None):
    p = params or {}
    mode = str(p.get("person_action_gate") or "on").strip().lower()
    if mode in ("0", "off", "false", "no", "none"):
        return False
    if mode in ("1", "on", "true", "yes", "always", "force"):
        return True
    # auto：有 ControlNet / 参考图才检（旧行为）
    sl = slot if isinstance(slot, dict) else {}
    if _truthy(p.get("cn_enabled")):
        return True
    if _shot_has_refs(sl):
        return True
    if shot is not None and app is not None:
        try:
            csvp = app.csv_path(p)
            ep = app.episode_dir(p)
            paths = list(refbind.collect_ref_local_paths(csvp, ep, shot=shot) or [])
            if paths:
                return True
        except Exception:
            pass
    return False


def _soft_check_prompt_person_action(app, params, prompt, shot=None, slot=None):
    """有 ControlNet 或参考图时，提示词缺人物/动作关键词则 warn（不阻断）。"""
    if not _need_person_action_check(app, params, shot=shot, slot=slot):
        return False
    missing = _prompt_missing_person_action(prompt)
    if not missing:
        return False
    msg = ("consistency_soft_warn：有参考/ControlNet 但提示词缺%s词（镜 %s）；"
           "不阻断，建议补人物外观与动作以免漂移") % ("/".join(missing), shot or "?")
    try:
        with app.lock:
            app.pipeline_log.append({"level": "warn", "text": msg})
    except Exception:
        try:
            app._log(msg, "warn")
        except Exception:
            pass
    return True


def _gate_prompt_person_action(app, params, prompt, shot=None, slot=None, force=True):
    """Soft-warn + optional force-align. Returns (possibly new) prompt."""
    if not _need_person_action_check(app, params, shot=shot, slot=slot):
        return prompt
    missing = _prompt_missing_person_action(prompt)
    if not missing:
        return prompt
    _soft_check_prompt_person_action(app, params, prompt, shot=shot, slot=slot)
    if not force:
        return prompt
    newp, applied = _force_align_person_action(prompt, missing)
    if applied:
        msg = ("consistency_force_align：镜 %s 已自动补齐「%s」（原提示词缺%s）"
               % (shot or "?", "、".join(applied), "/".join(missing)))
        try:
            with app.lock:
                app.pipeline_log.append({"level": "info", "text": msg})
        except Exception:
            try:
                app._log(msg, "info")
            except Exception:
                pass
    return newp


def _run_zone2_direct(self, shot):
    """区二的直连分支：不提交 ComfyUI，直接调中转站出这一镜。

    返回写出的文件路径；失败抛 WorkflowError（带用户能看懂的修法）。
    Phase A/B/C：共用 resolve_direct_size；仅 i2i/edit 走 /images/edits；
    t2i 即使有参考也只走 /images/generations（参考不注入）；镜级 meta 可覆盖。
    """
    params = dict(self.job_params or self.settings)
    csvp = self.csv_path(params)
    ep = self.episode_dir(params)
    shots_dir = os.path.join(ep, "shots")
    row = _shot_row_for(csvp, shot)
    if not row:
        raise WorkflowError("分镜表里没有第 %s 镜（%s）" % (shot, csvp))

    prompt = _shot_prompt_for(
        row,
        params.get("style_preset"),
        params.get("style"),
        params.get("consistency_anchor") or "",
    )
    if not prompt:
        raise WorkflowError("第 %s 镜没有画面提示词，先在分镜工作台补上" % shot)

    # Phase C：镜级 meta 覆盖（不改 CSV 列序）
    try:
        meta_all = storyboard.read_meta(csvp) or {}
    except Exception:
        meta_all = {}
    slot = {}
    for key in (str(int(shot)), str(shot), "%03d" % int(shot)):
        if isinstance(meta_all.get(key), dict):
            slot = meta_all.get(key) or {}
            break
    try:
        prompt = _gate_prompt_person_action(self, params, prompt, shot=shot, slot=slot, force=True)
        try:
            prompt = stylepacks.inject_style_trigger(prompt, params)
        except Exception:
            pass

    except Exception as _pa_e:
        try:
            self._log("person_action_gate 跳过：%s" % str(_pa_e)[:120], "warn")
        except Exception:
            pass
    if slot.get("img_api_model"):
        params["img_api_model"] = str(slot.get("img_api_model")).strip()

    size, aspect = resolve_direct_size(params, slot)
    model = str(params.get("img_api_model") or "").strip()
    gen_mode = str(slot.get("gen_mode") or "t2i").strip().lower() or "t2i"

    ref_paths = []
    try:
        ref_paths = list(refbind.collect_ref_local_paths(csvp, ep, shot=shot) or [])
    except Exception:
        ref_paths = []
    nref = len(ref_paths)

    # Phase-1：有参考且仍是 t2i → 本跑升级为 i2i（不写回 meta）
    if nref > 0 and gen_mode == "t2i":
        with self.lock:
            self.pipeline_log.append({
                "level": "warn",
                "text": "auto_i2i_because_refs（直连：refs=%d 且 gen_mode=t2i → 本跑按 i2i）" % nref,
            })
        gen_mode = "i2i"

    # 镜级覆盖一致性旋钮
    if slot.get("img_cfg") is not None and str(slot.get("img_cfg")).strip() != "":
        params["img_cfg"] = slot.get("img_cfg")
    if slot.get("i2i_denoise") is not None and str(slot.get("i2i_denoise")).strip() != "":
        params["i2i_denoise"] = slot.get("i2i_denoise")
    if slot.get("negative_prompt"):
        params["negative_prompt"] = slot.get("negative_prompt")
    seed = _resolve_img_seed(params, slot)
    params["_resolved_img_seed"] = seed
    neg = str(params.get("negative_prompt") or "").strip()

    size = _clamp_direct_size_for_model(model, size)
    with self.lock:
        self.pipeline_log.append({
            "level": "info",
            "text": "直连出图 model=%s size=%s refs=%d gen_mode=%s aspect=%s seed=%s"
                    % (model or "?", size, nref, gen_mode, aspect, seed),
        })

    # 仅 i2i / 显式 edit 才打 /images/edits。
    want_edits = gen_mode in ("i2i", "edit", "edits")
    edits_skipped = False
    if want_edits and nref <= 0:
        raise WorkflowError(
            "第 %s 镜是图生图(i2i)，但还没有定妆照/场景参考。\n"
            "→ 先在分镜卡挂参考，或点自动绑定；直连不会静默改成文生图。"
            % shot)
    if (not want_edits) and nref > 0:
        edits_skipped = True
        with self.lock:
            self.pipeline_log.append({
                "level": "warn",
                "text": ("直连 t2i 不注入参考（refs=%d 已绑定但跳过 /images/edits，"
                         "仅用提示词走 /images/generations；要参考请改 gen_mode=i2i）"
                         % nref),
            })

    try:
        if want_edits:
            try:
                raw = _gen_one_image_edit(
                    params, prompt, ref_paths[0], size=size, aspect=aspect,
                    seed=seed, negative_prompt=neg,
                    denoise=params.get("i2i_denoise"))
            except Exception as e_edit:
                # i2i 失败后仍可尝试文生图兜底（新鲜连接 + 长超时）
                with self.lock:
                    self.pipeline_log.append({
                        "level": "warn",
                        "text": "直连 edits 失败，回落文生图（参考未注入，force_direct）：%s"
                                % str(e_edit).splitlines()[0][:160],
                    })
                edits_skipped = True
                raw = _gen_one_image(
                    params, prompt, aspect=aspect, size=size,
                    timeout=_direct_img_timeout(model, size),
                    force_direct=True,
                    seed=seed, negative_prompt=neg,
                )
        else:
            raw = _gen_one_image(
                params, prompt, aspect=aspect, size=size,
                timeout=_direct_img_timeout(model, size),
                seed=seed, negative_prompt=neg,
            )
    except Exception as e:
        raise WorkflowError(
            "直连出图失败（第 %s 镜）：model=%s size=%s gen_mode=%s edits_skipped=%s\n"
            "原因：%s\n"
            "→ 到「生图生视频」页点「测试连通」确认接口可用；"
            "或关掉直连、改用 ComfyUI 云端引擎。"
            % (shot, model or "?", size, gen_mode, edits_skipped, e))

    dst = _save_image_bytes(raw, os.path.join(shots_dir, "镜%03d" % int(shot)))
    return dst


def _ok_desc_with_balance(base, key, ms, nmodels):
    """连通成功时的描述：顺手把余额也读出来。

    ⭐ 为什么必须查余额：`GET /models` **不校验余额**。
       实测 boft.ai 的 /models 返回 200 + 3 个模型，界面显示「✅ 连通正常」，
       可真正出图时却 403 insufficient balance ——
       「测试通过但跑不出图」是最误导人的状态，用户会去怀疑提示词。
       所以只要中转暴露了余额接口，就把它一并显示出来。
    """
    desc = "连通正常（%d ms，%d 个模型）" % (ms, nmodels)
    bal = _probe_balance(base, key)
    if not bal:
        return desc
    try:
        num = float(str(bal).split()[0])
    except Exception:
        return desc + "；余额 %s" % bal
    if num <= 0:
        return ("⚠ 地址和 Key 正常，但**余额不足**（%s）—— "
                "能读到模型列表，真正出图会被拒绝。去中转后台充值。" % bal)
    return desc + "；余额 %s" % bal


def _probe_balance(base, key, timeout=10):
    """尽力读一次中转站的余额（`/usage`），拿到就返回可读字符串。

    ⭐ 只在中转返回 `insufficient balance` 时才调，属于**诊断辅助**：
       不同中转的余额接口五花八门（/usage、/credits、/me…），
       所以这里逐个试、**任何失败都静默返回空串**，绝不影响主流程。
    """
    for path in ("/usage", "/credits", "/balance", "/me"):
        try:
            req = urllib.request.Request(
                (base or "").rstrip("/") + path,
                headers={"Authorization": "Bearer " + str(key or "").strip(),
                         "User-Agent": "drama-desktop/1.0"})
            with _urlopen_via_proxy_fallback(req, timeout=timeout, url=base) as r:
                j = json.loads(r.read().decode("utf-8", "replace"))
            for k in ("balance", "remaining", "credits", "quota"):
                if k in j:
                    unit = str(j.get("unit") or "")
                    return ("%s %s" % (j[k], unit)).strip()
        except Exception:
            continue
    return ""


# ══════════════════════════════════════════════════════════════════
#   仙宫云（Xiangongyun）GPU 算力控制台
#   ══════════════════════════════════════════════════════════════════
# 官方开放接口（见 api-playground.xiangongyun.com）：
#   GET  /open/instances                        实例列表
#   GET  /open/instance/{id}                    单个实例详情
#   GET  /open/instance/{id}/images             实例已存镜像
#   POST /open/instance/deploy                  部署新实例
#   POST /open/instance/boot                    开机
#   POST /open/instance/shutdown                关机（保留 GPU/磁盘，继续计费）
#   POST /open/instance/shutdown_release_gpu    关机并释放 GPU（停算力费）
#   POST /open/instance/shutdown_destroy        关机并销毁
#   POST /open/instance/destroy                 直接销毁
#
# 鉴权：`Authorization: Bearer <访问令牌>`（实测无令牌时返回
#       {"code":1000,"msg":"访问令牌为空"}）。
#
# ⚠️ 只做**代理**，不在这里做任何「自动关机」之类的定时逻辑：
#    算力是按秒计费的，自动操作一旦判断错就是真金白银的损失。
#    所有会花钱的动作都必须由用户在界面上显式点击。

#: 允许的动作 → (HTTP 方法, 路径模板, 是否危险)
#: ⚠️ 白名单制。不这么做的话这个接口就是个「任意 URL 转发器」（SSRF）。
XGC_ACTIONS = {
    "list":        ("GET",  "/open/instances", False),
    "get":         ("GET",  "/open/instance/{id}", False),
    "images":      ("GET",  "/open/instance/{id}/images", False),
    # ⭐ 部署新实例：请求成功后是**异步**的，状态要轮询 /open/instances 看。
    "deploy":      ("POST", "/open/instance/deploy", True),
    "boot":        ("POST", "/open/instance/boot", True),
    "shutdown":    ("POST", "/open/instance/shutdown", True),
    "release_gpu": ("POST", "/open/instance/shutdown_release_gpu", True),
    "shutdown_destroy": ("POST", "/open/instance/shutdown_destroy", True),
    "destroy":     ("POST", "/open/instance/destroy", True),
}

#: 危险动作 → 中文说明（前端拿来做二次确认弹窗的文案）
XGC_DANGER_HINT = {
    "deploy": "部署会立刻创建实例并**开始计费**（GPU 型号 × 时长），直到关机释放 GPU。",
    "boot": "开机会开始计费（按 GPU 型号 × 时长）。",
    "shutdown": "关机但保留 GPU 与磁盘，**GPU 仍可能继续计费**；想停算力费请用「关机并释放 GPU」。",
    "release_gpu": "关机并释放 GPU，算力费停止；磁盘与数据保留，下次开机需重新分配 GPU。",
    "shutdown_destroy": "关机并销毁实例，**磁盘数据会一并删除**，不可恢复。",
    "destroy": "直接销毁实例，**磁盘数据会一并删除**，不可恢复。",
}


def _xgc_request(base, token, method, path, payload=None, timeout=40):
    """调一次仙宫云开放接口，返回 (ok, data_or_err)。"""
    base = _norm_api_base(base or "https://api.xiangongyun.com")
    # 仙宫云的开放接口挂在裸域名下，没有 /v1 之类的版本前缀，
    # 而 _norm_api_base 会补 /v1 —— 这里把误补的版本段去掉。
    base = re.sub(r"/v\d+$", "", base.rstrip("/"))
    url = base + path
    data = None
    headers = {
        "Authorization": "Bearer " + str(token or "").strip(),
        "Content-Type": "application/json",
        "Accept": "application/json",
        # 与文本模型那边同样的教训：空 UA 会被前置的 WAF 拦成 403/1010
        "User-Agent": "drama-desktop/1.0",
    }
    if method.upper() == "POST":
        data = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method=method.upper())
    try:
        with _urlopen_via_proxy_fallback(req, timeout=timeout, url=base) as r:
            raw = r.read().decode("utf-8", "replace")
        j = json.loads(raw) if raw.strip() else {}
        # 仙宫云用 {code, msg, success} 包装；success=false 也算业务失败
        if isinstance(j, dict) and j.get("success") is False:
            return False, j.get("msg") or ("错误码 %s" % j.get("code"))
        return True, j
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:400]
        except Exception:
            pass
        if e.code in (401, 403):
            return False, ("访问令牌无效或已过期（HTTP %d）。"
                           "到仙宫云后台「API / 访问令牌」重新生成一个。原文：%s"
                           % (e.code, body))
        return False, "HTTP %d：%s" % (e.code, body or e.reason)
    except Exception as e:
        return False, "%s：%s" % (type(e).__name__, e)


def _xgc_friendly(err):
    """把仙宫云的业务报错翻成「用户下一步该做什么」。

    ⭐ 实测踩到：账号没实名时，`POST /open/instance/deploy` 返回的
       msg 是「请完成实名认证后再创建实例」。这句话本身能看懂，
       但界面上如果不点出来，用户只会看到「部署失败」四个字，
       然后去怀疑令牌、余额、GPU 型号 —— 全是白费功夫。
    """
    s = str(err or "")
    low = s.lower()
    if "实名" in s or "real name" in low or "realname" in low or "kyc" in low:
        return (s + "\n→ 到仙宫云官网「个人中心 → 实名认证」完成认证后，"
                    "就能创建/开机实例了（只需一次）。")
    if "余额" in s or "balance" in low or "insufficient" in low or "欠费" in s:
        return (s + "\n→ 账户余额不足，去仙宫云后台充值后再试。")
    if "访问令牌" in s or "token" in low:
        return (s + "\n→ 到仙宫云后台「API / 访问令牌」重新生成一个，"
                    "粘贴到本页「访问令牌」后点保存。")
    if "no available" in low or "无可用" in s or "库存" in s:
        return (s + "\n→ 当前机房该 GPU 型号暂时没有库存，"
                    "换个型号或稍后再试。")
    return s


def _xgc_token(self, token=""):
    """令牌优先用显式传入的（界面刚填还没保存），否则读已存设置。"""
    return str(token or self.settings.get("xgc_token") or "").strip()


def _xgc_base(self):
    return str(self.settings.get("xgc_base") or "https://api.xiangongyun.com").strip()


def _xgc_instances(self, token=""):
    """实例列表（最常用的一个，单独开个接口方便前端轮询）。"""
    tok = _xgc_token(self, token)
    if not tok:
        return {"ok": False, "stage": "config",
                "desc": "还没填仙宫云访问令牌"}
    ok, data = _xgc_request(_xgc_base(self), tok, "GET", "/open/instances")
    if not ok:
        return {"ok": False, "stage": "auth", "desc": _xgc_friendly(data)}
    rows = data.get("data") if isinstance(data, dict) else data
    if isinstance(rows, dict):
        rows = rows.get("list") or rows.get("items") or []
    # ⭐ 顺手把余额带上：界面能直接显示「还剩多少钱」，
    #    避免用户等到部署时才因为余额不足失败一次。
    bal = None
    okb, datab = _xgc_request(_xgc_base(self), tok, "GET", "/open/balance", timeout=15)
    if okb and isinstance(datab, dict):
        d = datab.get("data")
        if isinstance(d, dict) and "balance" in d:
            bal = d.get("balance")
    return {"ok": True, "stage": "ok", "instances": rows or [],
            "count": len(rows or []), "balance": bal}


def _xgc_call(self, action="", token="", payload=None):
    """统一的动作代理。action 必须在白名单里。"""
    action = str(action or "").strip()
    spec = XGC_ACTIONS.get(action)
    if not spec:
        return {"ok": False, "stage": "config",
                "desc": "不支持的动作：%s（可用：%s）"
                        % (action or "(空)", "、".join(sorted(XGC_ACTIONS)))}
    method, tmpl, danger = spec
    tok = _xgc_token(self, token)
    if not tok:
        return {"ok": False, "stage": "config",
                "desc": "还没填仙宫云访问令牌"}

    body = dict(payload or {})
    iid = str(body.pop("id", "") or "").strip()
    # ⭐ 动作类接口（boot/shutdown/destroy…）的实例 ID 走 **body**，
    #    查询类（get/images）走 URL 模板 —— 官方就是这么设计的。
    #    ⚠️ 这里不能只把 id 从 body 里 pop 掉就完事：pop 之后如果不写回去，
    #       `POST /open/instance/boot` 会发一个空 body，服务端根本不知道
    #       要给哪台机器开机（实测踩到：点「开机」返回成功但实例没动）。
    if iid:
        body["id"] = iid
    if "{id}" in tmpl and not iid:
        return {"ok": False, "stage": "config", "desc": "缺少实例 ID"}
    if method == "POST" and action != "deploy" and not iid:
        # 部署是唯一不需要 ID 的动作；其余动作缺 ID 一律本地拦下
        return {"ok": False, "stage": "config", "desc": "缺少实例 ID"}
    path = tmpl.replace("{id}", urllib.parse.quote(iid, safe=""))
    if action == "images" and "{id}" not in tmpl:
        path = "/open/instance/%s/images" % urllib.parse.quote(iid, safe="")

    ok, data = _xgc_request(_xgc_base(self), tok, method, path,
                            payload=body if method == "POST" else None)
    if not ok:
        return {"ok": False, "stage": "http", "desc": _xgc_friendly(data),
                "action": action, "danger": danger,
                "hint": XGC_DANGER_HINT.get(action, "")}
    return {"ok": True, "stage": "ok", "action": action, "danger": danger,
            "data": data,
            "hint": XGC_DANGER_HINT.get(action, "")}


def _api_probe(self, kind="img", base="", key=""):
    """探测 OpenAI 兼容接口是否可达（生图 / 生视频 / 文本 / 配音）。

    ⭐ 为什么值得做：第三方中转站最常见的坑是「Key 填对了但 base_url 少写 /v1」
    或「中转不支持 /models」。跑一整轮分镜才发现鉴权失败，浪费的是几十次
    云端调用。这里在**填完就测**，一次 GET 就能定位问题。

    ⚠️ 只发 `GET {base}/models` —— 这是 OpenAI 兼容规范里**唯一不产生计费**
    的读接口。绝不在这里发 images/generations（那会真扣钱）。
    ⚠️ 失败也返回 200 + ok:false，让前端统一走「显示错误」而不是 catch。
    """
    kind = (kind or "img").lower()
    pref = {"img": "img", "vid": "vid", "llm": "llm", "tts": "tts"}.get(kind, "img")

    # 没显式传就用已存的设置（界面上「测试」按钮不传值）
    if not base:
        base = self.settings.get("%s_api_base" % pref) or ""
        if pref == "llm":
            base = self.settings.get("llm_base_url") or ""
    if not key:
        key = self.settings.get("%s_api_key" % pref) or ""
        if pref == "llm":
            key = self.settings.get("llm_api_key") or ""

    base = _norm_api_base(base)
    key = str(key or "").strip()
    if not base:
        return {"ok": False, "stage": "config", "base": "",
                "desc": "还没填接口地址（base_url）"}
    if not key:
        return {"ok": False, "stage": "config", "base": base,
                "desc": "还没填 API Key"}

    url = base + "/models"
    req = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + key,
        "Content-Type": "application/json",
        # 部分中转会按 UA 拦截空 UA 请求
        "User-Agent": "drama-desktop/1.0",
    })
    t0 = time.time()
    # ⭐ 代理：Python 的 urllib **不读 Windows 系统代理**，只认环境变量。
    #    实测本机开着 Clash（系统代理 127.0.0.1:7897）时，后端直连
    #    api.openai.com 必然 15 秒超时，而浏览器里却是通的 —— 这种
    #    「浏览器能开、程序连不上」的差异极难排查，所以这里显式读系统代理。
    try:
        with _urlopen_via_proxy_fallback(req, timeout=15, url=base) as r:
            raw = r.read()
            ms = int((time.time() - t0) * 1000)
            models = []
            try:
                j = json.loads(raw.decode("utf-8", "replace"))
                raw_list = j.get("data")
                if not isinstance(raw_list, list):
                    raw_list = j.get("models") if isinstance(j.get("models"), list) else []
                for m in raw_list:
                    mid = m.get("id") if isinstance(m, dict) else m
                    if mid:
                        models.append(str(mid))
            except Exception:
                pass
            return {"ok": True, "stage": "ok", "base": base, "url": url,
                    "ms": ms, "models": models[:80], "model_count": len(models),
                    "desc": _ok_desc_with_balance(base, key, ms, len(models))}
    except urllib.error.HTTPError as e:
        ms = int((time.time() - t0) * 1000)
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        # 401/403 = 地址通了、Key 不对；这是最需要区分的两种情况
        if e.code in (401, 403):
            # ⭐⭐ 403 有两种完全不同的原因，必须分开说：
            #    ① Key 不对 → 用户改 Key
            #    ② 余额不足 → 用户改 Key 没用，得去充值
            #    实测 boft.ai 欠费时返回的是
            #    `403 {"message":"insufficient balance","type":"billing_error"}`，
            #    如果只说「鉴权失败，检查 Key」，用户会一直以为 Key 填错了。
            low = (body or "").lower()
            if "insufficient" in low or "billing" in low or "balance" in low \
                    or "quota" in low or "credit" in low:
                stage = "billing"
                desc = ("地址和 Key 都正常，但**账户余额不足**（HTTP 403）。"
                        "去中转站后台充值后即可出图 —— 改 Key 没用。")
                bal = _probe_balance(base, key)
                if bal:
                    desc += " 当前余额：%s" % bal
            else:
                stage, desc = "auth", "地址可达，但鉴权失败（HTTP %d）—— 检查 Key" % e.code
        elif e.code == 404:
            stage, desc = "url", ("地址可达但没有 /models（HTTP 404）—— "
                                  "多半是 base_url 少了 /v1 或多了路径")
        else:
            stage, desc = "http", "HTTP %d" % e.code
        return {"ok": False, "stage": stage, "base": base, "url": url,
                "ms": ms, "status": e.code, "detail": body, "desc": desc}
    except Exception as e:
        ms = int((time.time() - t0) * 1000)
        # ⚠️ 只有**外部地址**才可能用到代理；本地地址是直连的，
        #    这里若一律提示「已尝试系统代理」会误导用户去查 Clash。
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        is_local = host in ("127.0.0.1", "localhost", "::1", "0.0.0.0") \
            or host.startswith(("192.168.", "10.", "172.16.", "172.17.",
                                "172.18.", "172.19."))
        if is_local:
            hint = "（本地地址，直连、不走代理）"
            px = None
        else:
            px = _system_proxy()
            hint = ("（已尝试系统代理 %s）" % px) if px else "（未检测到系统代理）"
        return {"ok": False, "stage": "net", "base": base, "url": url, "ms": ms,
                "proxy": px,
                "desc": "连不上（%d ms）%s：%s" % (ms, hint, e)}



def _storyboard_grounding_text(self, settings=None, max_chars=4500):
    """最新分镜表 + shots_meta 摘要，供角色/场景提取 grounding。

    extract-calib：用户要求仔细研究最新分镜，而不是只看剧本对白。
    """
    s = settings if settings is not None else self.settings
    bits = []
    try:
        csvp = self.csv_path(s)
    except Exception:
        csvp = ""
    if csvp and os.path.isfile(csvp):
        try:
            rows = storyboard.read_shots(csvp)
        except Exception:
            rows = []
        if rows:
            bits.append("【最新分镜表·画面提示词与台词摘要】")
            for i, r in enumerate(rows, 1):
                prompt = str(r.get("画面提示词") or "").strip()
                line = str(r.get("台词") or "").strip()
                people = r.get("people") or []
                scene = str(r.get("scene") or "").strip()
                head = "镜%d" % i
                if scene:
                    head += "·场:%s" % scene
                if people:
                    if isinstance(people, list):
                        head += "·人:%s" % "/".join(str(x) for x in people)
                    else:
                        head += "·人:%s" % people
                chunk = head + "｜画面：" + prompt
                if line:
                    chunk += "｜台词：" + line[:80]
                bits.append(chunk)
        try:
            meta = storyboard.read_meta(csvp) or {}
            sc = meta.get("_scenes")
            if sc:
                bits.append("【shots_meta._scenes 旧清单·仅供对照勿照抄对白】")
                if isinstance(sc, list):
                    bits.extend(str(x) for x in sc[:8])
                else:
                    bits.append(str(sc)[:500])
        except Exception:
            pass
    text = "\n".join(bits).strip()
    if len(text) > max_chars:
        text = text[:max_chars]
    return text


def _extract_characters(self, script="", drama_name="", genre="", custom_genre=""):
    """从剧本里抽出主要角色，返回可直接填进「角色设定」的多行文本。

    ⭐ 为什么需要这个：角色设定是**手动文本框**，换剧之后旧角色会一直留着。
       拆镜时它会被整段拼进 system 提示词，于是新剧本里写着「沈知微」，
       模型却被告知「苏晚、陆砚舟、林晚」—— 画面和台词必然对不上。
       实测事故：换剧本后角色设定仍是上一部剧的三个人。

    ⚠️ 输出可直接用于定妆照的外形 LOOK（可按题材合理补全外形，禁止分析套话）。
       年龄/体态/五官/发型/服装装备五段必须齐；剧本未写的外形按题材/时代/身份合理补全，
       禁止「未提及」等分析套话。缺真实服装会重试一次，仍缺则拒绝该行。
    """
    s = self.settings
    txt = str(script or s.get("script") or "").strip()
    if not txt:
        return {"ok": False, "error": "剧本是空的，没有可提取的内容"}

    base = _norm_api_base(s.get("llm_base_url") or "")
    key = str(s.get("llm_api_key") or "").strip()
    model = str(s.get("llm_model") or "").strip()
    if not (base and key and model):
        return {"ok": False,
                "error": "还没配文本模型（llm_base_url / llm_api_key / llm_model）"}

    # 剧本可能很长，只截前 6000 字 —— 角色基本都在开头出场，够用且省 token
    excerpt = txt[:6000]
    board = ""
    try:
        board = self._storyboard_grounding_text(s)
    except Exception as _e:
        board = ""
    _r3 = ""
    try:
        if prompts_loader is not None:
            _r3 = (prompts_loader.charsheet_round3() or "").strip()
    except Exception:
        _r3 = ""
    _look_spec = ""
    try:
        _look_spec = getattr(charsheet, "EXTRACT_LOOK_SPEC", "") or ""
    except Exception:
        _look_spec = ""
    sys_prompt = (
        (("【四轮·第3轮 定妆照提示词规范】\n" + _r3 + "\n\n") if _r3 else "")
        + "你是漫剧「定妆照 / 角色设定」提取助手。目标：为**纯白背景人物定妆照**写 LOOK bible（角色外形说明书）。\n"
        + ((_look_spec + "\n") if _look_spec else "")
        + "输出格式：每行一个角色，严格写成「名字：年龄感，体态，五官，发型发饰，服装装备」。\n"
        "五段必须齐。剧本未写外貌时按题材/时代/身份合理补全可出图外形；禁止写「未提及」「未写」「剧本只交代」等分析套话。服装装备段不可省略。\n"
        "禁止句子中途切断（不要停在「眉」「发」「碎发」等处却不写服装）。\n"
        "描述必须面向定妆照相片，只写可见外形；可加外观负向约束（如禁止现代装）。\n"
        "硬性禁止：剧情身世债务买卖抵债、对白内心独白、动作场面、场景地点叙事。\n"
        "规则：\n"
        "1. 名字必须是剧本/分镜里真实出现的称呼，不要改写。\n"
        "2. 剧本有的外形照写；没有的按身份合理发明（新娘髻、旧棉袄穷书生等），可吸收分镜画面提示词里的服装/发型线索。禁止「未提及」。\n"
        "3. 只列主要人物，路人不要。按出场顺序最多 8 个。\n"
        "4. 只输出角色行，不要标题解释编号 Markdown。\n"
        "5. 每个角色描述至少 40 个汉字，写完五段（必须以服装装备收尾）再换行。\n"
        "6. 多时空妆造若输出子行，子行也必须含服装/装备。"
    )
    user = ("剧名：%s\n题材：%s\n\n"
            "【任务】提取定妆照用角色 LOOK（纯白背景，不要剧情）。\n\n"
            "%s\n\n剧本：\n%s"
            % (str(drama_name or "").strip() or "(未命名)",
               _resolve_genre_label(genre, custom_genre, script),
               (board + "\n") if board else "",
               excerpt))
    body = {
        "model": model,
        "messages": [{"role": "system", "content": sys_prompt},
                     {"role": "user", "content": user}],
        "temperature": 0.2,
        "max_tokens": 2500,
        "stream": False,
    }
    req = urllib.request.Request(
        base + "/chat/completions", data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key,
                 "User-Agent": "drama-desktop/1.0"})
    try:
        with _urlopen_via_proxy_fallback(req, timeout=180, url=base) as r:
            raw = r.read().decode("utf-8", "replace")
        out = _parse_chat_text(raw) or ""
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:200]
        except Exception:
            pass
        return {"ok": False, "error": "文本模型调用失败（HTTP %d）：%s"
                                      % (e.code, detail or "无详情")}
    except Exception as e:
        return {"ok": False, "error": "文本模型调用失败：%s" % e}

    def _parse_char_look_lines(raw_text, reject_no_cloth=False):
        """Parse LLM lines → (lines, truncated_names, missing_clothing_names)."""
        lines_out, trunc_out, no_cloth = [], [], []
        main_count = 0
        for raw_ln in str(raw_text).splitlines():
            ln = raw_ln.strip().lstrip("-*0123456789.、 ").strip()
            if not ln:
                continue
            if "：" not in ln and ":" not in ln:
                continue
            ln = ln.replace(":", "：", 1)
            name, desc = ln.split("：", 1)
            name, desc = name.strip(), desc.strip()
            # era / look subline
            if name[:1] in ("·", "-", "•", "･") or name.startswith("·"):
                era = name.lstrip("·•･- ").strip()
                if not lines_out:
                    continue
                try:
                    ok_c = charsheet.has_clothing_segment(desc)
                except Exception:
                    ok_c = False
                if not ok_c:
                    parent = lines_out[-1].split("：", 1)[0].strip()
                    tag = "%s·%s" % (parent, (era or "?")[:12])
                    no_cloth.append(tag)
                    if reject_no_cloth:
                        continue
                lines_out.append("·%s：%s" % (era, desc))
                continue
            if not name or len(name) > 12:
                continue
            if re.fullmatch(r"[A-Za-z][A-Za-z\s\-']{1,40}", name):
                continue
            try:
                desc2, was_trunc = charsheet.ensure_full_look_desc(desc)
                if was_trunc:
                    trunc_out.append(name)
                fields = charsheet.structure_look_fields(desc2)
                structured = charsheet.format_structured_look(fields, fallback=desc2)
                if structured and len(structured) > len(desc2):
                    desc2 = structured
                has_c = charsheet.has_clothing_segment(desc2)
                if not has_c:
                    no_cloth.append(name)
                    if reject_no_cloth:
                        continue
                try:
                    desc2 = charsheet.fill_look_defaults(
                        desc2, name=name,
                        genre=_resolve_genre_label(genre, custom_genre, script))
                except Exception:
                    pass
                ln2 = charsheet.format_character_line(name, desc2)
            except Exception:
                try:
                    desc = charsheet.fill_look_defaults(
                        desc, name=name,
                        genre=_resolve_genre_label(genre, custom_genre, script))
                except Exception:
                    pass
                ln2 = ("%s：%s" % (name, desc)) if desc else name
                try:
                    if not charsheet.has_clothing_segment(desc):
                        no_cloth.append(name)
                        if reject_no_cloth:
                            continue
                except Exception:
                    pass
            if not ln2 or "：" not in ln2:
                continue
            if main_count >= 8:
                continue
            lines_out.append(ln2)
            main_count += 1
        return lines_out, trunc_out, no_cloth

    lines, truncated, missing_cloth = _parse_char_look_lines(out, reject_no_cloth=False)

    retried = False
    if missing_cloth:
        retried = True
        retry_user = (
            user
            + "\n\n【重试·服装装备硬约束】上轮以下角色缺少服装/装备描写："
            + "、".join(missing_cloth)
            + "。请重写全部角色行，每人必须以服装装备收尾；"
            + "每人补全五官发型服装，禁止「未提及」。多时空子行也必须含服装。"
            + "禁止停在发型发饰。"
        )
        body2 = dict(body)
        body2["messages"] = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": retry_user},
        ]
        body2["temperature"] = 0.15
        try:
            req2 = urllib.request.Request(
                base + "/chat/completions", data=json.dumps(body2).encode("utf-8"),
                headers={"Content-Type": "application/json",
                         "Authorization": "Bearer " + key,
                         "User-Agent": "drama-desktop/1.0"})
            with _urlopen_via_proxy_fallback(req2, timeout=180, url=base) as r2:
                raw2 = r2.read().decode("utf-8", "replace")
            out2 = _parse_chat_text(raw2) or ""
            if out2.strip():
                out = out2
        except Exception as _re:
            try:
                self._log("角色提取服装重试失败：%s" % str(_re)[:120], "warn")
            except Exception:
                pass
        lines, truncated, missing_cloth = _parse_char_look_lines(out, reject_no_cloth=True)

    # 最终清洗：去掉「未提及」分析套话，补全可出图五段
    _genre_lbl = _resolve_genre_label(genre, custom_genre, script)
    _enriched = []
    for _ln in lines:
        if "：" not in str(_ln):
            _enriched.append(_ln)
            continue
        _n, _d = str(_ln).split("：", 1)
        _ns = str(_n).lstrip()
        if _ns[:1] in ("·", "-", "•") or _ns.startswith("·"):
            try:
                _d2 = charsheet.fill_look_defaults(_d, name=_ns.lstrip("·-• "), genre=_genre_lbl)
                _enriched.append("%s：%s" % (_n, _d2))
            except Exception:
                _enriched.append(_ln)
            continue
        try:
            _enriched.append(charsheet.enrich_character_line(_n, _d, genre=_genre_lbl))
        except Exception:
            try:
                _enriched.append(charsheet.format_character_line(
                    _n, charsheet.fill_look_defaults(_d, name=_n, genre=_genre_lbl)))
            except Exception:
                _enriched.append(_ln)
    lines = []
    for _ln in _enriched:
        if "未提及" in str(_ln) and "：" in str(_ln):
            _n, _d = str(_ln).split("：", 1)
            try:
                lines.append(charsheet.format_character_line(
                    _n, charsheet.fill_look_defaults(_d, name=_n, genre=_genre_lbl)))
            except Exception:
                lines.append(str(_ln).replace("未提及", "").strip("，, "))
        else:
            lines.append(_ln)

    if not lines:
        err = "模型没有返回可用的角色行"
        if missing_cloth:
            err += "（均缺服装装备：%s）" % "、".join(missing_cloth)
        err += "。原始输出：%s" % str(out)[:300]
        return {"ok": False, "error": err,
                "missing_clothing": missing_cloth or []}
    result = {"ok": True, "characters": "\n".join(lines), "count": len(lines),
              "raw_preview": str(out)[:800], "clothing_retried": retried}
    warns = []
    if truncated:
        result["truncated"] = truncated
        warns.append(
            "以下角色描写疑似被截断，请点「从剧本提取」重试或手补五官/发型/服装：%s"
            % "、".join(truncated))
    if missing_cloth:
        result["missing_clothing"] = missing_cloth
        warns.append(
            "以下角色仍缺服装/装备，已拒绝写入（请手补「服装装备…」或重提）：%s"
            % "、".join(missing_cloth))
        main_n = len([x for x in lines if not str(x).lstrip().startswith("·")])
        if main_n == 0:
            return {"ok": False, "error": warns[-1],
                    "missing_clothing": missing_cloth,
                    "raw_preview": str(out)[:800]}
    if warns:
        result["warning"] = "；".join(warns)
    return result


def _extract_scenes(self, script="", drama_name="", genre="", custom_genre="",
                     apply_meta=True, use_llm=True, mock_text=""):
    """P1-3：从剧本抽出主要场景 + 轻量道具槽。

    返回可直接填进「场景设定」的多行文本（名：描述｜道具：…），
    并可选写入 shots_meta.scene / props / _scenes。

    use_llm=False 或缺密钥时走场标结构化解析；mock_text 供离线冒烟。
    """
    s = self.settings
    txt_script = str(script or s.get("script") or "").strip()
    if not txt_script and not mock_text:
        return {"ok": False, "error": "剧本是空的，没有可提取的内容"}

    # 1) 结构化兜底（场标【…】）—— 永远可跑，不花 token
    try:
        struct_items = scenesheet.structured_parse_scenes(txt_script)
    except Exception as e:
        struct_items = []
        self._log("场景结构化解析跳过：%s" % str(e)[:120], "warn")

    llm_items = []
    llm_error = ""
    llm_raw = ""
    used_llm = False

    # 2) mock 或真 LLM
    mock = str(mock_text or "").strip()
    if mock:
        used_llm = False
        llm_raw = mock
        try:
            llm_items = scenesheet.scene_items_from_lines(mock)
        except Exception:
            llm_items = []
    elif use_llm:
        base = _norm_api_base(s.get("llm_base_url") or "")
        key = str(s.get("llm_api_key") or "").strip()
        model = str(s.get("llm_model") or "").strip()
        if not (base and key and model):
            llm_error = "还没配文本模型（llm_base_url / llm_api_key / llm_model）；已用场标解析兜底"
        else:
            excerpt = txt_script[:6000]
            board = ""
            try:
                board = self._storyboard_grounding_text(s)
            except Exception:
                board = ""
            sys_prompt = scenesheet.EXTRACT_SCENE_SPEC
            user = ("剧名：%s\n题材：%s\n\n"
                    "【任务】提取无人场景设定（不要人物不要对白）。\n"
                    "每条必须覆盖：布局与建筑；材质与表面；光照与时段；陈设道具；氛围色调。"
                    "核心描述至少约 48 字，禁止只写两三个短语。\n\n"
                    "%s\n\n剧本：\n%s"
                    % (str(drama_name or "").strip() or "(未命名)",
                       _resolve_genre_label(genre, custom_genre, txt_script),
                       (board + "\n") if board else "",
                       excerpt))
            body = {
                "model": model,
                "messages": [{"role": "system", "content": sys_prompt},
                             {"role": "user", "content": user}],
                "temperature": 0.2,
                "max_tokens": 1600,
                "stream": False,
            }
            req = urllib.request.Request(
                base + "/chat/completions", data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json",
                         "Authorization": "Bearer " + key,
                         "User-Agent": "drama-desktop/1.0"})
            try:
                with _urlopen_via_proxy_fallback(req, timeout=180, url=base) as r:
                    raw = r.read().decode("utf-8", "replace")
                llm_raw = _parse_chat_text(raw) or ""
                llm_items = scenesheet.scene_items_from_lines(llm_raw)
                used_llm = True
            except urllib.error.HTTPError as e:
                detail = ""
                try:
                    detail = e.read().decode("utf-8", "replace")[:200]
                except Exception:
                    pass
                llm_error = "文本模型调用失败（HTTP %d）：%s" % (e.code, detail or "无详情")
            except Exception as e:
                llm_error = "文本模型调用失败：%s" % e

    items = scenesheet.merge_scene_items(llm_items, struct_items, max_scenes=8)
    # 若 LLM 行解析失败但 raw 有内容，再尝试按角色提取同款清行
    if not items and llm_raw:
        items = scenesheet.scene_items_from_lines(llm_raw)
        items = scenesheet.merge_scene_items(items, struct_items, max_scenes=8)
    try:
        items = scenesheet.clean_scene_items(items)
    except Exception:
        pass

    thin_names = []
    scene_retried = False
    polished_names = []
    try:
        thin_names = scenesheet.missing_thin_scene_names(items)
    except Exception:
        thin_names = []

    # 过粗 → 若本轮走了真 LLM，重试一次
    if thin_names and used_llm and use_llm and not mock:
        scene_retried = True
        retry_user = (
            user
            + "\n\n【重试·场景描述加细】上轮以下场景过粗："
            + "、".join(thin_names)
            + "。请重写全部场景行；每条必须含布局与建筑、材质、光照与时段、陈设、氛围；"
            + "核心描述至少约 48 字；禁止人物对白。"
        )
        body2 = {
            "model": model,
            "messages": [{"role": "system", "content": sys_prompt},
                         {"role": "user", "content": retry_user}],
            "temperature": 0.2,
            "max_tokens": 1800,
            "stream": False,
        }
        try:
            req2 = urllib.request.Request(
                base + "/chat/completions", data=json.dumps(body2).encode("utf-8"),
                headers={"Content-Type": "application/json",
                         "Authorization": "Bearer " + key,
                         "User-Agent": "drama-desktop/1.0"})
            with _urlopen_via_proxy_fallback(req2, timeout=180, url=base) as r2:
                raw2 = r2.read().decode("utf-8", "replace")
            llm_raw = _parse_chat_text(raw2) or llm_raw
            llm_items = scenesheet.scene_items_from_lines(llm_raw)
            items = scenesheet.merge_scene_items(llm_items, struct_items, max_scenes=8)
            items = scenesheet.clean_scene_items(items)
            thin_names = scenesheet.missing_thin_scene_names(items)
        except Exception as e:
            llm_error = (llm_error + "；加细重试失败：" + str(e)[:120]).strip("；")

    # 小云雀式自动加细：过粗行扩成五段空镜板（提取始终可覆写前端）
    try:
        items, polished_names = scenesheet.polish_scene_items(items)
    except Exception as e:
        polished_names = []
        self._log("场景自动加细跳过：%s" % str(e)[:120], "warn")

    # 若仍空：场标兜底再加细（避免拒收后 UI 留旧短句）
    if not items and struct_items:
        try:
            items, more = scenesheet.polish_scene_items(
                scenesheet.clean_scene_items(struct_items))
            polished_names = list(dict.fromkeys(list(polished_names) + list(more)))
        except Exception:
            items = scenesheet.clean_scene_items(struct_items)

    rejected_thin = []
    thin_warning_names = []
    try:
        thin_names = scenesheet.missing_thin_scene_names(items)
    except Exception:
        thin_names = []
    if thin_names:
        thin_warning_names = list(thin_names)

    if not items:
        err = llm_error or "没有解析出场景（场标与模型皆空）"
        if llm_raw:
            err += "。原始输出：%s" % str(llm_raw)[:300]
        return {"ok": False, "error": err, "struct_count": len(struct_items or []),
                "rejected_thin": rejected_thin, "scene_retried": scene_retried,
                "polished": polished_names}

    lines = scenesheet.lines_from_scene_items(items)
    props_total = sorted({p for it in items for p in (it.get("props") or [])})

    meta_stats = None
    # 提取后写回 settings.scenes（强制覆写磁盘短句，避免前端未 setSetting 时仍显示旧粗描述）
    try:
        self.save_settings({"scenes": "\n".join(lines)})
    except Exception as e:
        self._log("提取场景写 settings 失败：%s" % str(e)[:120], "warn")
    if apply_meta:
        try:
            csvp = self.csv_path(s)
            if csvp and os.path.isfile(csvp):
                meta_stats = storyboard.write_scene_props(
                    csvp, scenes_text="\n".join(lines), overwrite=False)
        except Exception as e:
            meta_stats = {"ok": False, "error": str(e)[:200]}

    out = {
        "ok": True,
        "scenes": "\n".join(lines),
        "count": len(lines),
        "items": items,
        "props": props_total,
        "used_llm": used_llm,
        "struct_count": len(struct_items or []),
        "llm_count": len(llm_items or []),
        "rejected_thin": rejected_thin,
        "scene_retried": scene_retried,
        "polished": polished_names,
    }
    if polished_names:
        out["warning"] = (
            "已按小云雀空镜板标准自动加细："
            + "、".join(polished_names)
            + "。请确认后点「生成场景图」。"
        )
    if thin_warning_names:
        out["thin_names"] = thin_warning_names
        prev = out.get("warning") or ""
        tip = (
            "以下场景加细后仍偏粗（建议手补布局/材质/光照/陈设/氛围）："
            + "、".join(thin_warning_names)
        )
        out["warning"] = (prev + "；" + tip).strip("；") if prev else tip
    if rejected_thin:
        out["rejected_thin"] = rejected_thin
        prev = out.get("warning") or ""
        tip = (
            "以下场景描述过粗已拒收（请手补或重提）："
            + "、".join(rejected_thin)
        )
        out["warning"] = (prev + "；" + tip).strip("；") if prev else tip
    if llm_error:
        out["llm_warning"] = llm_error
    if meta_stats is not None:
        out["meta"] = meta_stats
    return out


#: 剧本里出现这些词，基本就是古装；反之是现代。用于「题材留空＝自动判断」。
#: 只做兜底，用户手选永远优先 —— 判错也不会覆盖用户的选择。
_SCRIPT_ANCIENT_MARKERS = (
    "老爷", "夫人", "丫鬟", "公子", "姑娘", "少爷", "府上", "衙门", "书生",
    "花轿", "盖头", "红妆", "嫁衣", "拜堂", "妾", "王爷", "皇帝", "贵妃",
    "宫中", "朝堂", "江湖", "侠客", "修仙", "灵根", "客栈", "厢房", "灯笼",
)
_SCRIPT_MODERN_MARKERS = (
    "手机", "微信", "短信", "公司", "老板", "总裁", "办公室", "会议室", "地铁",
    "咖啡", "外卖", "直播", "网红", "合同", "楼盘", "房贷", "医院", "警察",
    "学校", "大学", "高考", "相亲", "离婚", "银行", "汽车", "电脑",
)


def _infer_genre_from_script(script, fallback=""):
    """从剧本正文猜题材（只在用户没选题材时用）。

    命中古装词明显多于现代词 → 古风；反之 → 都市。词数太少就不猜，
    返回 fallback，避免把一部剧硬塞进一个不相关的题材。
    """
    text = str(script or "")
    if not text.strip():
        return fallback
    ancient = sum(text.count(m) for m in _SCRIPT_ANCIENT_MARKERS)
    modern = sum(text.count(m) for m in _SCRIPT_MODERN_MARKERS)
    if ancient >= 3 and ancient > modern:
        if any(text.count(m) >= 2 for m in ("修仙", "灵根", "仙", "妖", "门派")):
            return "仙侠玄幻"
        if any(text.count(m) >= 2 for m in ("江湖", "侠客", "剑", "武功")):
            return "武侠江湖"
        return "古风权谋"
    if modern >= 3 and modern > ancient:
        return "都市逆袭"
    return fallback


def _resolve_genre_label(genre, custom_genre, script=""):
    """题材显示名：选了「自定义」时用用户填的那个；都没填就从剧本推断。"""
    g = str(genre or "").strip()
    c = str(custom_genre or "").strip()
    if g.startswith("✎") or g == "自定义":
        return c or "自定义"
    if g:
        return g
    return _infer_genre_from_script(script) or c or "(未指定)"


#: 定妆照落盘子目录 —— 必须与上传/素材库/取镜节点一致：
#:   refs/character/（见 handle_ref_list、DramaStoryboardLoad._resolve_ref_file）
#:   以前写成剧集根下的 character/，生成了图但素材库扫不到、分镜卡也挂不上。
CHARSHEET_SUBDIR = os.path.join("refs", "character")


def _characters_genre_hint(genre, custom_genre, script=""):
    """题材 → 画面倾向英文串（复用 ComfyUI 节点里的同一张表）。

    ⚠️ 走 nodes.py 的 DRAMA_GENRE_HINT 而不是另抄一份：
       抄一份 = 以后改表只改一处，定妆照和分镜的风格会慢慢分叉。
       拿不到就返回空串，提示词里少一段倾向而已，不影响出图。
    题材留空时先按剧本推断 —— 否则会退回节点里写死的「都市逆袭」，
    古装剧本的定妆造型会被带成都市剧。
    """
    _g = str(genre or "").strip() or _infer_genre_from_script(script)
    try:
        import importlib.util
        p = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "ComfyUI", "custom_nodes", "comfyui_drama_pipeline", "nodes.py")
        spec = importlib.util.spec_from_file_location("_dn_charsheet", p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        g = m.resolve_genre(_g or "", custom_genre or "")
        return g, (m.genre_hint(g) or "")
    except Exception:
        return _resolve_genre_label(genre, custom_genre, script), ""


# 定妆/场景图：与区二出图相同的官方 API 通道，不得走 Comfy/仙宫云
_SHEET_OFFICIAL_CHANNELS = ("direct", "doubao", "jimeng", "liblib", "qwen_image")


def sheet_image_route(ch):
    """定妆/场景出图路由：official=官方 API 直连，comfy=本机或仙宫云。"""
    c = str(ch or "").strip().lower()
    return "official" if c in _SHEET_OFFICIAL_CHANNELS else "comfy"


def _gen_sheet_via_official(params, prompt, ch, negative_prompt=""):
    """定妆照 / 无人场景图走官方 API（豆包/即梦/Liblib/直连），不经过 Comfy。"""
    p = params or {}
    size, aspect = resolve_direct_size(p, None)
    neg = str(negative_prompt or "").strip()
    ch = str(ch or "").strip().lower()
    if ch == "doubao":
        try:
            return doubao.generate_image(p, prompt, size=size, negative_prompt=neg)
        except Exception as e:
            msg = str(e)
            if size and size != "2K" and ("size" in msg.lower() or "invalid" in msg.lower()):
                return doubao.generate_image(p, prompt, size="2K", negative_prompt=neg)
            raise
    if ch == "jimeng":
        return jimeng.generate_image(p, prompt, size=size, aspect=aspect, negative_prompt=neg)
    if ch == "liblib":
        return liblib.generate_image(p, prompt, size=size, aspect=aspect, negative_prompt=neg)
    if ch == "qwen_image":
        return qwen_image.generate_image(p, prompt, size=size, aspect=aspect, seed=None, negative_prompt=neg)
    if ch == "direct":
        return _gen_one_image(
            p, prompt, aspect or p.get("img_aspect"),
            negative_prompt=neg or None, size=size)
    raise RuntimeError("内部错误：非官方通道不应调用 _gen_sheet_via_official（ch=%s）" % ch)


def _gen_character_sheets(self, characters="", names=None, overwrite=False):
    """按「角色设定」生成定妆照，落盘并登记到参考素材库。

    ⭐ 走的是**区二同一条出图通道**（`_run_stage` 里的 zone2 分支），
       所以云端 / 本地 / 直连 / 远端服务器四种配置都能直接用，
       不需要用户再去 ComfyUI 里手工接采样节点。

    参数
      characters : 「角色设定」多行文本（`名字：描述` 每行一个）
      names      : 只生成这几个人（None = 全部）
      overwrite  : 已存在同名定妆照时是否覆盖

    返回 {"ok", "items":[{name, path, url, skipped}], "errors":[...]}
    """
    params = dict(self.settings or {})
    chars = charsheet.parse_characters(characters or params.get("characters"))
    if not chars:
        return {"ok": False,
                "error": "没有解析出角色。角色设定要写成「名字：外貌描述」，每行一个。"}
    # 性别档案：设定里看不出男女时，用文本 LLM 从剧本提取（性别/外形/服装），
    # 合并进描述——否则出图模型对中性名字会画错性别。
    try:
        _need = [c["name"] for c in chars
                 if charsheet._infer_gender_blob(c.get("name"), c.get("desc")) == "u"]
        _script = str(params.get("script") or "").strip()
        if _need and _script:
            _sys = """你是选角导演。从剧本中提取指定角色的档案，只输出严格 JSON，形如 {"角色名":{"性别":"女|男","年龄段":"如二十岁上下","外形":"一句话含脸型发型身量","服装":"一句话"}}，剧本没写的字段按剧情合理推断，不要输出其它内容。"""
            _usr = "角色名单：%s\n\n剧本：\n%s" % ("、".join(_need), _script[:6000])
            _pr = self.llm_chat({
                "messages": [
                    {"role": "system", "content": _sys},
                    {"role": "user", "content": _usr},
                ],
                "max_tokens": 900,
                "temperature": 0.2,
            })
            import re as _re
            _txt = str(_pr.get("text") or "")
            _m = _re.search(r"\{.*\}", _txt, _re.S)
            _prof = json.loads(_m.group(0)) if _m else {}
            _hit = 0
            for c in chars:
                pj = _prof.get(c["name"]) or {}
                g = str(pj.get("性别") or "").strip()
                look = "；".join(x for x in (str(pj.get("年龄段") or "").strip(),
                                             str(pj.get("外形") or "").strip(),
                                             str(pj.get("服装") or "").strip()) if x)
                if g in ("女", "男"):
                    c["desc"] = ("%s，%s" % (g, look)) if look else ("%s性，%s" % (g, str(c.get("desc") or "")))
                    _hit += 1
            if _hit:
                self._log("角色性别档案已从剧本提取：%s" % "、".join(
                    c["name"] for c in chars
                    if charsheet._infer_gender_blob(c.get("name"), c.get("desc")) != "u"), "info")
    except Exception as _pe:
        try:
            self._log("性别档案提取跳过：%s" % str(_pe)[:120], "warn")
        except Exception:
            pass
    # 定妆照硬门槛：主描述与多时空妆造都必须含服装/装备
    try:
        _miss_c = charsheet.missing_clothing_names(chars)
    except Exception:
        _miss_c = []
    if _miss_c:
        return {"ok": False,
                "error": "定妆照要求每人必须有服装/装备描写（含 ·时空 妆造）：%s。请补全后重试，或重新「从剧本提取」。" % "、".join(_miss_c),
                "missing_clothing": _miss_c, "items": [], "errors": []}
    if names:
        want = {str(x).strip() for x in names if str(x).strip()}
        chars = [c for c in chars if c["name"] in want]
        if not chars:
            return {"ok": False, "error": "指定的角色名在角色设定里找不到：%s"
                                           % "、".join(sorted(want))}

    if str(params.get("img_channel") or "").strip().lower() == "direct" and not _img_direct_ready(params):
        _ch, why = img_channel(params)
        return {"ok": False, "items": [], "errors": [],
                "error": why or (
                    "直连中转站未配置完整（需同时填写接口地址、Key、模型名），未回落到 Comfy / 仙宫云。"
                    "请到系统设置 → 模型配置补上模型名后再生成定妆照。"
                )}
    genre, hint = _characters_genre_hint(
        params.get("genre"), params.get("custom_genre"), params.get("script"))
    style = str(params.get("style") or "").strip()
    ep = self.episode_dir(params)
    out_dir = os.path.join(ep, CHARSHEET_SUBDIR)
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as e:
        return {"ok": False, "error": "定妆照目录建不出来：%s" % e}

    rows = charsheet.sheet_rows(chars, style=style, hint=hint)
    items, errors = [], []
    for row in rows:
        name = row["_name"]
        dst = os.path.join(out_dir, charsheet.safe_filename(name) + ".png")
        if os.path.isfile(dst) and not overwrite:
            items.append({"name": name, "path": dst, "skipped": True,
                          "url": self.artifact_url(dst)})
            continue
        pos = row["画面提示词"]
        try:
            # ⭐ 中文 → 英文：本地/远端 SD 的 CLIP 只认英文（与区二同款处理）。
            #    直连与云端厂商原生支持中文，翻了反而可能丢细节。
            ch, _why = img_channel(params)
            pos_use = pos
            if ch in ("local", "remote") and _has_cjk(pos):
                pos_use = _translate_for_sd(pos, params) or pos
            # 媒婆等配角：注入反年轻 negative（直连尽力；Comfy 写入 params）
            char_obj = next((c for c in chars if c.get("name") == name), {"name": name})
            neg_sheet = ""
            try:
                neg_sheet = charsheet.sheet_negative(char_obj, style=style, hint=hint)
            except Exception:
                neg_sheet = ""
            if ch in _SHEET_OFFICIAL_CHANNELS:
                raw = _gen_sheet_via_official(params, pos_use, ch,
                                              negative_prompt=neg_sheet or "")
            else:
                if neg_sheet:
                    params = dict(params)
                    prev_neg = str(params.get("negative_prompt") or "").strip()
                    params["negative_prompt"] = (
                        (prev_neg + ", " + neg_sheet) if prev_neg else neg_sheet)
                raw = self._gen_sheet_via_comfy(params, pos_use, name, ch)
            dst = _save_image_bytes(raw, os.path.splitext(dst)[0])
            items.append({"name": name, "path": dst, "skipped": False,
                          "url": self.artifact_url(dst)})
        except Exception as e:
            errors.append({"name": name, "error": str(e)[:400]})

    return {"ok": bool(items), "items": items, "errors": errors,
            "dir": out_dir, "genre": genre}


def _gen_sheet_via_comfy(self, params, prompt, name, ch, ref_pick=""):
    """用 ComfyUI 的**区二出图链**出一张图，返回图片字节。

    ? 复用 build_prompt 而不是自己拼一份工作流：
       模型 / 步数 / 分辨率 / 采样器 / LoRA 全部跟随用户当前配置，
       定妆照和分镜画面才会是同一种画风。
    ? 做法：临时合成一张只有 1 行的分镜表，让 DramaStoryboardLoad
       读到定妆照提示词；不改工作流 JSON，也不碰用户剧集分镜表。

    ?? 实测坑（2026-10-31，定妆照 E2E 前必修）────────────────────
    1. `App.csv_path(params)` **忽略** params["csv_path"]，只按剧名拼路径。
       以前把临时表路径塞进 params 后，`detach_zone1_dependency` 仍把
       剧集「旧花轿/分镜表.csv」写进节点 → 定妆照画成了某镜剧情，不是人设。
    2. remote 时 `_push_sheet_to_remote` 推到 `漫剧/_charsheet/`，但节点
       仍指向剧集远端 CSV → 同上。
    3. 未按区二剪枝就 `queue_prompt` 整图：远端缺 LTX 等节点时整单失败，
       且可能顺带跑区一覆盖用户分镜表。
    正确做法：上传临时表 → build → detach → **强制覆写所有 csv_path** →
    剥 example.png → prune 到 zone2 → 再校验 / 提交。
    """
    import tempfile

    p = dict(params or {})
    # 定妆照默认不引用参考图 —— 它本身就是用来当参考图的。
    # P1-4 多视图可传入既有定妆绝对路径："1=C:\\...\\角色.png"
    # 以锁外形（IP-Adapter / 双参考槽会吃到）。
    p["ref_pick"] = (ref_pick or "").strip()
    p["ref_pick_scene"] = ""
    p["ref_pick_video"] = ""
    p["pos_en"] = prompt if not _has_cjk(prompt) else ""
    p["shot_index"] = 1
    # 与区二一致：remote/local 都走本机 checkpoint 链路开关
    p["img_channel"] = ch
    p["image_local"] = (ch in ("local", "remote"))

    # 合成一张只有 1 行的分镜表，让取镜节点读到定妆照提示词
    tmpdir = tempfile.mkdtemp(prefix="charsheet_")
    csvp = os.path.join(tmpdir, "分镜表.csv")
    with open(csvp, "w", encoding="utf-8-sig", newline="") as f:
        import csv as _csv
        w = _csv.writer(f)
        w.writerow(["镜号", "画面提示词", "台词", "时长", "运镜"])
        w.writerow(["1", prompt, "", "4.0", "固定"])

    # 本机 / 远端 Comfy 实际要读的 csv 字面量
    sheet_csv = csvp
    if ch == "remote":
        sheet_csv = self._push_sheet_to_remote(csvp, p)

    prompt_api, doc, roles, report, errors, applied, skipped = \
        self.build_prompt(p)

    # 切断区一连线（会先写入剧集 CSV 路径），紧接着强制改成定妆照临时表
    self.detach_zone1_dependency(prompt_api, p)
    n_csv = 0
    for node in (prompt_api or {}).values():
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        if "csv_path" in inputs:
            inputs["csv_path"] = sheet_csv
            n_csv += 1
    if n_csv <= 0:
        raise RuntimeError("工作流里找不到 csv_path 输入，无法注入定妆照提示词")

    self._drop_placeholder_refs(prompt_api)

    stage = STAGE_BY_KEY.get("zone2")
    if not stage:
        raise RuntimeError("内部错误：找不到 zone2 阶段定义")
    targets = resolve_stage_targets(stage, doc)
    if not targets:
        raise RuntimeError("工作流里找不到区二出图落盘节点")
    sub = prune_to_ancestors(prompt_api, targets)
    if not sub:
        raise RuntimeError("定妆照剪枝后没有可执行节点")

    # 必须剪枝后再校验（与 _run_stage 同款）：否则远端缺 LTX 会误杀定妆照
    oi = self.object_info(url=str(p.get("comfy_url") or "").strip() or None)
    v_errors = wfcore.validate_prompt(sub, oi, report["allowed_inputs"])
    blockers = wfcore.blocking(v_errors)
    if blockers:
        raise RuntimeError("工作流校验失败：%s"
                           % "；".join(map(str, blockers[:3])))

    client = self.comfy_client(p)
    # queue_prompt 返回 (prompt_id, node_errors) —— 以前整包当 prompt_id，
    # 进 history 时 `"%s" % (uuid, errs)` 触发
    # TypeError: not all arguments converted during string formatting
    prompt_id, node_errors = client.queue_prompt(
        sub, "charsheet-%s" % os.getpid())
    if node_errors:
        raise RuntimeError("ComfyUI 节点错误：%s" % str(node_errors)[:400])
    if not prompt_id:
        raise RuntimeError("ComfyUI 未返回 prompt_id")
    hist = self._wait_history(client, prompt_id)
    imgs = _images_from_history(hist)
    if not imgs:
        raise RuntimeError("ComfyUI 跑完了但没有图片输出")
    return self._download_comfy_image(p, imgs[0])



def _images_from_history(hist):
    """从 ComfyUI history 里取出所有输出图片（filename/subfolder/type）。"""
    out = []
    for _nid, node in ((hist or {}).get("outputs") or {}).items():
        for im in (node.get("images") or []):
            if im.get("filename"):
                out.append(im)
    return out


# ══════════════════════════════════════════════════════════════════
# 定妆照链路的 5 个支撑方法
# --------------------------------------------------------------
# ⚠️ 这几个方法**一直不存在**，而 `_gen_sheet_via_comfy` 里全都在调用：
#    于是 /api/characters/sheets 每个角色都报
#    `'App' object has no attribute '_push_sheet_to_remote'` ——
#    「根据人物设定生成定妆照」整个功能不可用（只返回 errors，items 为空）。
#    这里按 ComfyClient / 现有下载器补齐，行为与区二出图保持一致。
# ══════════════════════════════════════════════════════════════════

def _comfy_client(self, params):
    """按当前参数建一个 ComfyClient（remote 走云端地址，local 走本机）。"""
    url = str((params or {}).get("comfy_url") or "").strip()
    if not url:
        url = str(self.settings.get("comfy_url") or "http://127.0.0.1:8188")
    return ComfyClient(url)


def _push_sheet_to_remote(self, csvp, params):
    """把定妆照用的临时分镜表推到远端 output，返回远端路径。

    ⭐ 为什么要传：远端取镜节点只读**它自己磁盘**上的 CSV。
       定妆照链路会在本机临时生成一张只有 1 行的分镜表，
       不推上去的话远端读不到 ⇒ 出图用的还是旧分镜 ⇒ 定妆照画面完全无关。
    """
    tail = "漫剧/_charsheet/分镜表.csv"
    dst = "%s/output/%s" % (self.REMOTE_COMFY_ROOT, tail)
    try:
        with open(csvp, "rb") as f:
            data = f.read()
        boundary = "----drama" + uuid.uuid4().hex
        body = []
        for k, v in (("type", "output"), ("subfolder", "漫剧/_charsheet"),
                     ("overwrite", "true")):
            body.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                         % (boundary, k, v)).encode("utf-8"))
        body.append(("--%s\r\nContent-Disposition: form-data; name=\"image\"; "
                     "filename=\"分镜表.csv\"\r\nContent-Type: text/csv\r\n\r\n"
                     % boundary).encode("utf-8"))
        body.append(data)
        body.append(("\r\n--%s--\r\n" % boundary).encode("utf-8"))
        url = "%s/upload/image" % str(params.get("comfy_url") or "").rstrip("/")
        req = urllib.request.Request(url, data=b"".join(body), headers={
            "Content-Type": "multipart/form-data; boundary=%s" % boundary,
            "User-Agent": "drama/1.0",
        }, method="POST")
        with _urlopen_via_proxy_fallback(req, timeout=120, url=url) as r:
            if not (200 <= r.status < 300):
                raise RuntimeError("HTTP %s" % r.status)
        return dst
    except Exception as e:
        raise RuntimeError("定妆照分镜表上传远端失败：%s" % str(e)[:160])


def _wait_history(self, client, prompt_id, timeout=900, interval=2.0):
    """轮询 history 直到该 prompt 结束，返回它的 history 记录。"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        h = client.history(prompt_id)
        if h:
            st = (h.get("status") or {})
            if st.get("completed") or st.get("status_str") in ("success", "error"):
                if st.get("status_str") == "error":
                    msg = ""
                    for m in (st.get("messages") or []):
                        if m and m[0] == "execution_error":
                            msg = str((m[1] or {}).get("exception_message") or "")
                            break
                    raise RuntimeError("ComfyUI 执行失败：%s" % (msg or "未知错误")[:400])
                return h
        time.sleep(interval)
    raise RuntimeError("等待 ComfyUI 出图超时（%d 秒）" % timeout)


def _download_comfy_image(self, params, img):
    """按 ComfyUI /view 约定下载一张图，返回图片字节。"""
    base = str((params or {}).get("comfy_url") or "").rstrip("/")
    q = urllib.parse.urlencode({
        "filename": img.get("filename") or "",
        "subfolder": img.get("subfolder") or "",
        "type": img.get("type") or "output",
    })
    url = "%s/view?%s" % (base, q)
    req = urllib.request.Request(url, headers={"User-Agent": "drama/1.0"})
    with _urlopen_via_proxy_fallback(req, timeout=180, url=url) as r:
        return r.read()


def _artifact_url(self, path):
    """把本机产物**绝对路径**转成前端可访问的 URL。

    ⚠️ `/api/artifact` 收的是绝对路径，且校验必须在输出根目录内 ——
       所以这里直接原样传绝对路径，不要做 relpath。
    路径斜杠统一成 /，避免 Windows 混用反斜杠时前端预览拼出来 404/无法加载。
    """
    norm = str(path or "").replace("\\", "/")
    return "/api/artifact?path=%s" % urllib.parse.quote(norm)


App.comfy_client = _comfy_client
App._push_sheet_to_remote = _push_sheet_to_remote
App._wait_history = _wait_history
App._download_comfy_image = _download_comfy_image
App.artifact_url = _artifact_url


def _save_image_bytes(raw, stem):
    """字节 → 图片文件。自动补扩展名（中转站返回的可能是 jpg/webp）。"""
    if isinstance(raw, str):
        raw = base64.b64decode(raw)
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        ext = ".png"
    elif raw[:2] == b"\xff\xd8":
        ext = ".jpg"
    elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        ext = ".webp"
    else:
        ext = ".png"
    path = stem + ext
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        _archive_existing_before_write(path)
    except Exception:
        pass
    with open(path, "wb") as f:
        f.write(raw)
    return path


def _llm_probe(self):
    """真实探一次「文本模型」能不能用 —— 发一条最小的 chat 请求。

    ⭐ 为什么不用 GET /models：很多中转（包括本机的 WorkBuddy 代理）
       `/models` 是通的，但 `/chat/completions` 有额外的风控/渠道校验
       （实测 code 11128「未通过渠道校验」）。只测 /models 会给出
       **假的「连通正常」**，用户以为配好了，跑区一才失败。

    ⚠️ 会产生一次极小计费（约几十 token）。所以返回里明确写出来，
       由用户主动点按钮触发，绝不自动跑。
    """
    s = self.settings
    base = _norm_api_base(s.get("llm_base_url") or "")
    key = str(s.get("llm_api_key") or "").strip()
    model = str(s.get("llm_model") or "").strip()
    if not base:
        return {"ok": False, "stage": "config", "desc": "还没填接口地址（base_url）"}
    if not key:
        return {"ok": False, "stage": "config", "desc": "还没填 API Key"}
    if not model:
        return {"ok": False, "stage": "config", "desc": "还没填模型名"}

    url = base + "/chat/completions"
    body = {
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 8,
        "stream": False,
    }
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key,
            "User-Agent": "drama-desktop/1.0",
        })
    t0 = time.time()
    try:
        with _urlopen_via_proxy_fallback(req, timeout=60, url=base) as r:
            raw = r.read().decode("utf-8", "replace")
            ms = int((time.time() - t0) * 1000)
            txt = ""
            try:
                j = json.loads(raw)
                ch = (j.get("choices") or [{}])[0]
                txt = ((ch.get("message") or {}).get("content") or "").strip()
            except Exception:
                pass
            return {"ok": True, "stage": "ok", "base": base, "url": url, "ms": ms,
                    "model": model, "reply": txt[:80],
                    "desc": "模型可用（%d ms）" % ms}
    except urllib.error.HTTPError as e:
        ms = int((time.time() - t0) * 1000)
        raw = ""
        try:
            raw = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        # 把上游 code 提出来 —— 11128 这类必须原样告诉用户，
        # 否则他只会看到「HTTP 400」，完全不知道该改什么。
        code = None
        try:
            code = json.loads(raw).get("code")
        except Exception:
            pass
        if code == 11128 or "渠道校验" in raw or "request illegal" in raw:
            stage = "channel"
            desc = ("上游拒绝了这次调用（code 11128：未通过渠道校验）。"
                    "接口地址和 Key 本身是通的，但这个端点不接受第三方客户端调用。"
                    "→ 换一个可直连的 OpenAI 兼容端点，或先开「空跑」验证流程。")
        elif e.code in (401, 403):
            stage, desc = "auth", "鉴权失败（HTTP %d）—— 检查 API Key" % e.code
        elif e.code == 404:
            stage, desc = "url", "路径不对（HTTP 404）—— 检查 base_url 是否需要 /v1"
        elif e.code == 429:
            stage, desc = "rate", "被限流或额度用尽（HTTP 429）"
        else:
            stage, desc = "http", "HTTP %d" % e.code
        return {"ok": False, "stage": stage, "base": base, "url": url, "ms": ms,
                "status": e.code, "code": code,
                "detail": raw[:400], "desc": desc}
    except Exception as e:
        ms = int((time.time() - t0) * 1000)
        return {"ok": False, "stage": "net", "base": base, "url": url, "ms": ms,
                "desc": "连不上（%d ms）：%s" % (ms, e)}


def _bootstrap(self):
    ok, desc = False, "未检测"
    try:
        ok, desc = self.client().ping()
    except Exception as e:
        desc = str(e)
    presets = {}
    warn = None
    try:
        presets = self.presets()
    except Exception as e:
        warn = "读不到 ComfyUI 预设（%s）" % e
    doc, mt = None, 0
    wf_info = {}
    try:
        doc, mt = self.workflow()
        wf_info = {"path": self.settings.get("workflow"),
                   "nodes": len(doc.nodes), "links": len(doc.links_by_id),
                   "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(mt))}
    except Exception as e:
        warn = (warn + "；" if warn else "") + "读不到工作流（%s）" % e
    shots = self.shot_count(self.settings)
    # 剧集 CSV 缺失硬提示：root/drama_name 拼错或空目录时 shots=0，首屏必须说清路径
    try:
        _csv_chk = self.csv_path(self.settings)
        if not os.path.isfile(_csv_chk):
            _ep_msg = (
                "当前剧集分镜表不存在：%s（root=%s · drama_name=%s）。"
                "请把输出根目录指到含该剧文件夹的父目录（默认 ComfyUI/output/漫剧），"
                "或先「开始原创」创建剧集。"
                % (_csv_chk,
                   self.settings.get("root"),
                   self.settings.get("drama_name"))
            )
            warn = (warn + "；" if warn else "") + _ep_msg
    except Exception:
        pass
    try:
        shot_data = self.shots_payload()
    except Exception as e:
        shot_data = {"ok": False, "error": str(e), "shots": [], "count": 0}
    # ⭐ 出图通道裁决（唯一真值来源，见 img_channel 的说明）
    _img_ch, _img_why = img_channel(self.settings)
    _txt_ch, _txt_why = txt_channel(self.settings)
    _vid_ch, _vid_why = video_channel(self.settings)
    try:
        _curated = curated_loras.curated_loras()
    except Exception:
        _curated = []
    return {
        "ok": True,
        "settings": self.settings,
        "comfy": {"ok": ok, "desc": desc, "url": self.settings.get("comfy_url")},
        "presets": presets,
        "style_map": style_presets(),
        "style_packs": stylepacks.pack_choices(),
        "style_pack_detail": {k: {
                                   "ckpt": v.get("ckpt"),
                                   "lora": ((v.get("loras") or [{}])[0].get("name") if v.get("loras") else ""),
                                   "lora_strength": ((v.get("loras") or [{}])[0].get("strength") if v.get("loras") else 0.7),
                                   "trigger": (
                        v.get("trigger")
                        or ((v.get("loras") or [{}])[0].get("trigger") if v.get("loras") else "")
                        or ""
                    ),
                                   "loras": v.get("loras"),
                                   "i2v_engine": v.get("i2v_engine"),
                                   "visual_tags": v.get("visual_tags") or v.get("genre_hints"),
                    "negative": v.get("negative"),
                    "note": v.get("note"),
                    "style_preset_ui": v.get("style_preset_ui")}
                              for k, v in stylepacks.STYLE_PACKS.items()},
        # ⭐ 运镜词表 + 语速：前端下拉框与「一集多少秒」估算都用这两个（不硬编码）
        "curated_loras": _curated,
        "camera_vocab": camera_vocab(),
        "cps": pace_cps(),
        "current": self.current_values(),
        "missing_roles": self.missing_roles(),
            "settings_driven_roles": self.settings_driven_roles(),
        # ⭐ 出图模型 × 画风的冲突提示（空串 = 无冲突）。
        #    动漫模型 + 「电影质感」会把民国实景画成抽象色块，
        #    这是「图完全不按提示词出」的头号原因，必须在界面上说清楚。
        "ckpt_warn": ckpt_style_conflict(self.settings),
        # ⭐ 本地出图节点的原始参数（比例/像素量/multiple）—— 前端据此
        #    精确算「预计输出 w×h」，不写死 9:16 与 10⁶（见 local_image_res）。
        "local_img": self.local_image_res(),
        "workflow": wf_info,
        "stages": [{"key": s["key"], "name": s["name"], "desc": s["desc"],
                    "loop": s["loop"]} for s in STAGES],
        "episode": {"dir": self.episode_dir(self.settings),
                    "csv": self.csv_path(self.settings),
                    "shots": shots},
        "shot_data": shot_data,
        # ⭐ 云端 API 配置状态：界面据此提示「未配置 Key，云端引擎会失败」
        "cloud": {
            "ready": self.cloud_ready(),
            "has_key": bool(str(self.settings.get("api_key") or "").strip()),
            "has_token": bool(str(self.settings.get("api_token") or "").strip()),
            "tts_ready": bool(str(self.settings.get("tts_api_base") or "").strip()
                              and str(self.settings.get("tts_api_key") or "").strip()),
            # ⭐ OpenAI 兼容生图 / 生视频接口（预留）是否已填齐。
            #    判据与 tts_ready 一致：base_url + key 都有才算就绪。
            "img_api_ready": bool(str(self.settings.get("img_api_base") or "").strip()
                                  and str(self.settings.get("img_api_key") or "").strip()),
            # ⭐ 出图通道（四选一）的**实际裁决结果**。
            #    channel 是真正会执行的通道；requested 是用户选的；
            #    fallback 非空说明「选了但跑不了」，界面必须把原因显示出来。
            "img_channel": _img_ch,
            "img_channel_requested": str(self.settings.get("img_channel") or ""),
            "img_channel_fallback": _img_why,
            "txt_channel": _txt_ch,
            "txt_channel_requested": str(self.settings.get("txt_channel") or self.settings.get("llm_provider") or ""),
            "txt_channel_fallback": _txt_why,
            "txt_channels": dict(TXT_CHANNELS),
            # 三个选项各自的可用性 —— 界面据此禁用不可选项（而不是让人选了才报错）
            # ⚠️ cloud 也需要 Comfy 账号（api_key/api_token 至少一个），
            #    否则 Krea/Gemini 这些 partner 节点会在执行时报鉴权失败。
            #    以前这里恒为 True，界面就一直让人选云端 —— 正是用户踩的坑。
            "img_channels_ready": {
                "cloud": bool(str(self.settings.get("api_key") or "").strip()
                              or str(self.settings.get("api_token") or "").strip()),
                "local": bool(str(self.settings.get("ckpt") or "").strip()),
                "direct": _img_direct_ready(self.settings),
                # ⭐ remote 必须有：漏了它，前端拿不到这个通道的就绪状态，
                #    只能自己猜（历史上就因此出现过「界面说不可用、实际能用」）。
                "remote": bool(str(self.settings.get("comfy_url") or "").strip()),
                "doubao": doubao.key_ready(self.settings) or bool(
                    self.settings.get("doubao_dry_run") or self.settings.get("mock")),
                "jimeng": jimeng.key_ready(self.settings) or bool(
                    self.settings.get("jimeng_dry_run") or self.settings.get("mock")),
                "liblib": liblib.key_ready(self.settings) or bool(
                    self.settings.get("liblib_dry_run") or self.settings.get("mock")),
                "qwen_image": qwen_image.key_ready(self.settings) or bool(
                    self.settings.get("qwen_img_dry_run") or self.settings.get("mock")),
            },
            "doubao": doubao.status_blob(self.settings),
            "kling": kling.status_blob(self.settings),
            "jimeng": jimeng.status_blob(self.settings),
            "liblib": liblib.status_blob(self.settings),
            "qwen_image": qwen_image.status_blob(self.settings),
            "minimax_h3": minimax_h3.status_blob(self.settings),
            "qwen_tts": qwen_tts.status_blob(self.settings),
            "minimax_music": minimax_music.status_blob(self.settings),
            "video_channel": _vid_ch,
            "video_channel_requested": str(self.settings.get("video_channel") or ""),
            "video_channel_fallback": _vid_why,
            "video_channels": VIDEO_CHANNELS,
            "video_channels_ready": {
                "local": True,
                "remote": bool(str(self.settings.get("comfy_url") or "").strip()),
                "doubao": doubao.key_ready(self.settings) or bool(
                    self.settings.get("doubao_dry_run") or self.settings.get("mock")),
                "kling": kling.key_ready(self.settings) or bool(
                    self.settings.get("kling_dry_run") or self.settings.get("mock")),
                "jimeng": jimeng.key_ready(self.settings) or bool(
                    self.settings.get("jimeng_dry_run") or self.settings.get("mock")),
                "cloud": bool(str(self.settings.get("api_key") or "").strip()
                              or str(self.settings.get("api_token") or "").strip()),
                "vid_direct": _vid_direct_active(self.settings),
                "minimax_h3": minimax_h3.key_ready(self.settings) or bool(
                    self.settings.get("minimax_h3_dry_run") or self.settings.get("mock")),
            },

            # ⭐ 直连是否真的生效（= 裁决结果就是 direct）。
            #    ⚠️ 与 _run_stage / cost_report 同源（img_channel），
            #       三处各写一套条件会互相打架 —— 实测已踩过两次。
            "img_direct": _img_ch == "direct",
            "vid_api_ready": _vid_direct_ready(self.settings),
            # P1-6：不再写死 False。仅当 vid_direct_enable 且配置齐才 True。
            "vid_direct": _vid_direct_active(self.settings),
            "vid_direct_enable": bool(self.settings.get("vid_direct_enable")),
            # ⚠️ 必须有兜底：ComfyUI 没起时 object_info() 会抛 ComfyError，
            #    而这行若裸调用会让**整个首屏 502**（实测：78 秒后返回 502，
            #    界面白屏）。缺 ComfyUI 时这里给 0 即可，不影响其他字段。
            # ⚠️⚠️ 必须是「**当前工作流里**用到的计费节点数」。
            #    `wfcore.billing_nodes(object_info)` 返回的是**全部可用类型**
            #    （实测 233 个），直接 len() 会让界面显示「233 个计费节点」——
            #    而这份工作流其实只有 8 个云端节点。数字一错，警告就失去意义。
            "billing_nodes": self._billing_nodes_in_workflow(),
        },
        "warn": warn,
        "busy": self.busy(),
    }

def _check_workflow(self):
    prompt, doc, roles, report, errors, applied, skipped = self.build_prompt(self.settings)
    return {
        "ok": not wfcore.blocking(errors),
        "errors": errors,
        "warnings": [e for e in errors if e.get("severity") == "warn"],
        "report": {
            "widget_source_inputs": sum(1 for v in report["widget_source"].values() if v == "inputs"),
            "widget_source_object_info": sum(1 for v in report["widget_source"].values() if v == "object_info"),
            "renamed_dynamic": report["renamed_dynamic"][:20],
            "filled_defaults": [list(x) for x in report["filled_defaults"][:20]],
            "dropped_widget_values": [list(x) for x in report["dropped_widget_values"]],
            "muted": report["muted"], "bypassed": report["bypassed"],
        },
        "roles": {k: v for k, v in roles.items() if not str(k).startswith("_")},
        "nodes": len(prompt),
    }


_AUDIO_MAGIC = ((b"RIFF", ".wav"), (b"ID3", ".mp3"), (b"\xff\xfb", ".mp3"),
                (b"OggS", ".ogg"), (b"fLaC", ".flac"), (b"ftyp", ".m4a"))


def _audio_ext(raw):
    """按文件头猜音频扩展名（三家接口回的格式不统一）。"""
    head = bytes(raw[:12])
    for magic, ext in _AUDIO_MAGIC:
        if magic in head:
            return ext
    return ".wav"


def _save_audio_bytes(self, raw, stem):
    """把音频字节写进剧集目录的 tts/ 子目录，返回 (path, url)。"""
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    out_dir = os.path.join(self.episode_dir(self.settings), "tts")
    os.makedirs(out_dir, exist_ok=True)
    name = "%s-%s%s" % (stem, time.strftime("%Y%m%d-%H%M%S"), _audio_ext(raw))
    path = os.path.join(out_dir, name)
    with open(path, "wb") as f:
        f.write(raw)
    return path, self.artifact_url(path)


def _oss_tts_synth(self, body):
    """POST /api/tts/qwen/synthesize —— 试合成一条 Qwen3-TTS 音频。

    ⚠️ 这个函数名是前端 `AudioModelsPage` 的「试合成」按钮约定的入口，
    之前只在 do_POST 里被调用、整个后端没有定义 ⇒ 按钮必然 500，
    而且错误信息是 Python traceback。现在接到 qwen_tts.synthesize。
    """
    body = body or {}
    text = str(body.get("text") or "").strip()
    if not text:
        return {"ok": False, "error": "合成文本为空"}
    s = dict(self.settings or {})
    if body.get("voice"):
        s["qwen_tts_voice"] = str(body["voice"])
    if _truthy(body.get("dry_run")):
        s["qwen_tts_dry_run"] = True
    try:
        raw = qwen_tts.synthesize(s, text)
    except Exception as e:
        return {"ok": False, "error": "Qwen3-TTS 合成失败：%s" % e}
    if not raw:
        return {"ok": False, "error": "Qwen3-TTS 没有返回音频"}
    path, url = _save_audio_bytes(self, raw, "tts-trial")
    return {"ok": True, "path": path, "url": url, "bytes": len(raw),
            "desc": "试合成完成"}


def _oss_tts_clone(self, body):
    """POST /api/tts/qwen/clone —— 上传参考音频做音色克隆，返回 voice_id。"""
    body = body or {}
    audio = str(body.get("audio_path") or body.get("audio") or "").strip()
    if not audio:
        return {"ok": False, "error": qwen_tts.MISSING_REF_AUDIO}
    s = dict(self.settings or {})
    if _truthy(body.get("dry_run")):
        s["qwen_tts_dry_run"] = True
    try:
        vid = qwen_tts.clone_voice(s, audio, ref_text=body.get("ref_text"))
    except Exception as e:
        return {"ok": False, "error": "音色克隆失败：%s" % e}
    return {"ok": True, "voice_id": vid, "desc": "音色克隆请求已完成"}


def _oss_music_generate(self, body):
    """POST /api/music/music3/generate —— 试生成一段配乐。"""
    body = body or {}
    s = dict(self.settings or {})
    if _truthy(body.get("dry_run")):
        s["minimax_music_dry_run"] = True
    lyrics = str(body.get("lyrics") or "").strip() \
        or minimax_music.default_instrumental_lyrics()
    try:
        raw = minimax_music.generate(
            s, lyrics,
            instructions=str(body.get("instructions") or ""),
            is_instrumental=_truthy(body.get("is_instrumental", True)))
    except Exception as e:
        return {"ok": False, "error": "配乐生成失败：%s" % e}
    if not raw:
        return {"ok": False, "error": "MiniMax Music3 没有返回音频"}
    path, url = _save_audio_bytes(self, raw, "music-trial")
    return {"ok": True, "path": path, "url": url, "bytes": len(raw),
            "desc": "配乐试生成完成"}


def _preview(self, stage_key):
    """只转换 + 裁剪，不提交。给界面看「这一步会跑哪些节点」。"""
    stage = STAGE_BY_KEY.get(stage_key)
    if not stage:
        raise WorkflowError("未知阶段：%s" % stage_key)
    _saved_url = self.settings.get("comfy_url")
    try:
        if stage_key not in REMOTE_ELIGIBLE_STAGES:
            self.settings["comfy_url"] = self.local_comfy_url()
        try:
            prompt, doc, roles, report, errors, applied, skipped = self.build_prompt(self.settings)
        except ComfyError as e:
            return {
                "ok": False, "offline": True,
                "errors": [{"severity": "warn", "detail": "ComfyUI 不可用：%s" % e}],
                "stage": stage["name"], "nodes": [], "count": 0, "total": 0,
                "note": "Comfy 离线，无法预览节点（实例可能关机；可切本机或开机后再试）",
            }
    finally:
        self.settings["comfy_url"] = _saved_url
    # ⭐ 必须和 _run_stage 用同一套剪枝前提：非区一阶段要把 csv_path 的
    #    连线换成字面量，否则预览里会把「区一拆镜节点」算进来 —— 用户会
    #    以为点区二会连带重跑区一（真烧钱、还会覆盖手改的分镜表）。
    #    预览与实际执行不一致，本身就是缺陷（界面在骗人）。
    if stage_key != "zone1":
        self.detach_zone1_dependency(prompt, self.settings)
    targets = resolve_stage_targets(stage, doc)
    sub = prune_to_ancestors(prompt, targets)
    rows = []
    for nid in sorted(sub, key=lambda x: int(x)):
        node = sub[nid]
        rows.append({"id": nid, "type": node["class_type"],
                     "title": (node.get("_meta") or {}).get("title", "")})
    # ⭐⭐ 预览的校验也必须只看**剪枝后**的节点，理由同 _run_stage：
    #     整份工作流里有静转动用的 LTX 模型，区一根本用不到。
    #     校验整份会让「预览区一」也报「缺 ltxv-2b」，
    #     与实际执行不一致 —— 预览在骗人。
    # 与 _run_stage 一致：非 REMOTE 阶段强制本机 object_info；
    # 远端关机时不得让 /api/preview 整段 502。
    oi = None
    offline_note = ""
    try:
        if stage_key not in REMOTE_ELIGIBLE_STAGES:
            oi = self.object_info(url=self.local_comfy_url())
        else:
            oi = self.object_info()
    except ComfyError as e:
        offline_note = "ComfyUI 不可用：%s" % e
        return {
            "ok": False, "offline": True,
            "errors": [{"severity": "warn", "detail": offline_note}],
            "stage": stage["name"], "nodes": rows, "count": len(rows),
            "total": len(prompt),
            "note": "Comfy 离线，仅返回节点清单，未做校验（实例可能关机）",
        }
    errors = wfcore.validate_prompt(sub, oi, report["allowed_inputs"])
    return {"ok": not wfcore.blocking(errors), "errors": errors, "stage": stage["name"],
            "nodes": rows, "count": len(rows), "total": len(prompt)}


def _handle_upload(self, body):
    """上传剧本文件 → 纯文本（与粘贴同一管道）。

    支持 .txt / .md / .docx / .pdf。docx/pdf 在服务端抽文本；
    坏文件 / 扫描件 PDF 抛 WorkflowError，前端直接展示。
    """
    name = body.get("name") or "script.txt"
    b64 = body.get("b64")
    if b64:
        try:
            raw = base64.b64decode(b64)
        except Exception:
            raise WorkflowError("文件内容解码失败")
        try:
            text, kind = script_extract.extract_script(
                name, raw, decode_text_fn=decode_text)
        except script_extract.ScriptExtractError as e:
            raise WorkflowError(str(e))
    else:
        # 纯文本粘贴路径（无文件名约束）
        text = body.get("text") or ""
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = re.sub(r"\n{4,}", "\n\n\n", text).strip()
        kind = "text"
    return {"ok": True, "name": name, "chars": len(text),
            "text": text, "kind": kind}


#: 参考素材允许的扩展名
#  - 图片：与 LoadImage 认的一致
#  - 视频：参考生视频用（D 组），由取镜节点自己读文件（走 VideoFromFile）
REF_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
REF_VIDEO_EXTS = (".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v")
REF_EXTS = REF_IMAGE_EXTS + REF_VIDEO_EXTS
#: kind 名 → refs 子目录名（与 REF_KINDS 的第二个元素一致）
REF_KIND_SUBDIR = {"char": "character", "character": "character",
                   "scene": "scene", "video": "video"}
#: kind 名 → 元数据键名
REF_KIND_METAKEY = {"char": "ref_image", "character": "ref_image",
                    "scene": "ref_scene", "video": "ref_video"}


def _handle_ref_upload(self, body):
    """⭐ 上传参考素材 → 落到剧集目录 refs/<kind>/，并记进该镜的旁挂元数据。

    为什么单独一个接口而不是复用 /api/upload：那个是**文本**上传（读成 str），
    而参考图是二进制。混在一起会把二进制当文本 decode，得到一个乱码字符串。

    落盘位置 = <剧集目录>/refs/<kind>/<文件名>，取镜节点按这个约定去找
    （见 DramaStoryboardLoad._resolve_ref_file 的查找顺序）。

    kind: "char"=定妆照 / "scene"=场景图 / "video"=参考视频。
    ⭐ 定妆照一律存成 **list**（一个场景可能有多个人物）：
       · `index=<n>`  → 替换第 n 个角色槽（多张里换掉其中一张）
       · `append=True`→ 追加一个新角色槽（界面尾部「＋ 新增角色」）
       · 两者都不给   → 整体替换成单张（旧前端兼容路径）
       场景图 / 参考视频恒为单张，忽略 index/append。
    """
    shot = body.get("shot")
    name = str(body.get("name") or "").strip()
    b64 = body.get("b64") or ""
    kind = str(body.get("kind") or "char").strip().lower()
    append = bool(body.get("append"))
    index = body.get("index")
    if kind not in REF_KIND_SUBDIR:
        raise WorkflowError("未知的参考素材类型：%s（只认 char / scene / video）" % kind)
    if not name:
        raise WorkflowError("缺少文件名")
    ext = os.path.splitext(name)[1].lower()
    # 视频只允许视频扩展名，图片只允许图片扩展名 —— 防串台
    if kind == "video":
        if ext not in REF_VIDEO_EXTS:
            raise WorkflowError("参考视频格式不支持：%s（支持 %s）"
                                % (ext or "无扩展名", "、".join(REF_VIDEO_EXTS)))
        size_cap = 200 * 1024 * 1024
    else:
        if ext not in REF_IMAGE_EXTS:
            raise WorkflowError("不支持的图片格式：%s（支持 %s）"
                                % (ext or "无扩展名", "、".join(REF_IMAGE_EXTS)))
        size_cap = 24 * 1024 * 1024
    try:
        raw = base64.b64decode(b64)
    except Exception:
        raise WorkflowError("素材内容解码失败")
    if not raw:
        raise WorkflowError("素材内容为空")
    if len(raw) > size_cap:
        raise WorkflowError("素材超过 %d MB" % (size_cap // 1024 // 1024))

    # ⚠️ 文件名只留基名，挡掉 ../ 之类的路径穿越
    safe = re.sub(r"[\\/:*?\"<>|]+", "_", os.path.basename(name)).strip() or "ref.bin"
    sub = REF_KIND_SUBDIR[kind]
    refs = os.path.join(self.episode_dir(self.settings), "refs", sub)
    os.makedirs(refs, exist_ok=True)
    full = os.path.join(refs, safe)
    tmp = full + ".tmp"
    with open(tmp, "wb") as f:
        f.write(raw)
    os.replace(tmp, full)          # 原子写：避免半个文件被当成有效参考素材

    # 记进该镜的旁挂元数据（ref_pick_spec 从这里读）
    csvp = self.csv_path(self.settings)
    meta = storyboard.read_meta(csvp)
    sid = str(int(shot)) if shot else "1"
    entry = dict(meta.get(sid) or {})
    mkey = REF_KIND_METAKEY[kind]
    if kind in ("char", "character"):
        # 多张定妆照：一律 list（一个场景多个人物）
        cur = entry.get(mkey)
        cur = list(cur) if isinstance(cur, (list, tuple)) else ([cur] if cur else [])
        if append:
            # 追加一个新角色槽（去重，保序）
            if safe not in cur:
                cur.append(safe)
        elif index is not None:
            # 替换第 n 个角色槽（界面按槽上传；换图时旧文件仍留在磁盘，无害）
            try:
                pos = int(index)
            except (TypeError, ValueError):
                pos = -1
            if 0 <= pos < len(cur):
                cur[pos] = safe
            elif pos >= 0:
                # 槽位越界（界面与磁盘不同步）→ 追加，保证不丢图
                cur.append(safe)
            else:
                cur = [safe]
        else:
            # 旧前端：整体替换成单张
            cur = [safe]
        entry[mkey] = cur
    else:
        entry[mkey] = safe
    meta[sid] = entry
    storyboard.write_meta(csvp, meta)
    return {"ok": True, "name": safe, "path": full, "shot": sid,
            "kind": sub, "size": len(raw),
            "value": entry.get(mkey)}




def _handle_refs_autobind(self, body):
    """P0-1：出场角色/场景自动写入 shots_meta.ref_image / ref_scene。

    body.overwrite=True 全量重绑；默认也会 repair_mismatch（剔除 people 外错挂）。
    body.mode=safe 同默认（显式语义，便于前端按钮）。
    """
    overwrite = bool((body or {}).get("overwrite"))
    mode = str((body or {}).get("mode") or "").strip().lower()
    if mode == "force":
        overwrite = True
    params = dict(self.settings)
    params.update((body or {}).get("params") or {})
    for k in ("characters", "scenes", "drama_name", "root"):
        if (body or {}).get(k) not in (None, ""):
            params[k] = body[k]
    stats = self.auto_bind_shot_refs(params, overwrite=overwrite)
    gate = {"ok": True}
    try:
        gate = self.assert_zone2_refs(params, shot=(body or {}).get("shot"))
    except WorkflowError as e:
        gate = {"ok": False, "error": str(e)}
    return {"ok": True, "bind": stats, "gate": gate}

def _handle_ref_list(self):
    """列出剧集目录 refs/ 里已有的参考素材（界面下拉用）。

    返回按 kind 分组：{"character": [...], "scene": [...], "video": [...], "files": 全部}。
    `files` 保留全部（含历史平铺在 refs/ 根下的图），向后兼容旧前端。
    ⭐ `clips` = 本剧集**已生成的视频片段**（output/漫剧/<剧名>/clips/），
       供「复用已生成片段」当参考视频 —— 不复制文件，只回相对路径供选择。
    """
    ep = self.episode_dir(self.settings)
    base = os.path.join(ep, "refs")
    out = {"character": [], "scene": [], "video": [], "files": [], "clips": []}
    if os.path.isdir(base):
        for fn in sorted(os.listdir(base)):
            if os.path.splitext(fn)[1].lower() in REF_EXTS:
                out["files"].append(fn)
        for kind, exts in (("character", REF_IMAGE_EXTS),
                           ("scene", REF_IMAGE_EXTS),
                           ("video", REF_VIDEO_EXTS)):
            d = os.path.join(base, kind)
            if os.path.isdir(d):
                for fn in sorted(os.listdir(d)):
                    fp = os.path.join(d, fn)
                    if os.path.isfile(fp) and os.path.splitext(fn)[1].lower() in exts:
                        out[kind].append(fn)
                    # P1-4：多视图落在 refs/character/<名>_mv/ 子目录
                    elif kind == "character" and os.path.isdir(fp):
                        for sub in sorted(os.listdir(fp)):
                            if os.path.splitext(sub)[1].lower() in exts:
                                out[kind].append("%s/%s" % (fn, sub))
    # ⭐ 复用已生成片段：剧集目录/clips/ 下的 mp4
    clips_dir = os.path.join(ep, "clips")
    if os.path.isdir(clips_dir):
        for fn in sorted(os.listdir(clips_dir)):
            if os.path.splitext(fn)[1].lower() in REF_VIDEO_EXTS:
                out["clips"].append({"name": fn, "path": os.path.join(clips_dir, fn)})
    # mtime 映射：前端缩略图 cache-bust（同名定妆重生后必须换 URL）
    character_mtimes, scene_mtimes = {}, {}
    try:
        for fn in out.get("character") or []:
            fp = os.path.join(base, "character", fn.replace("/", os.sep))
            if os.path.isfile(fp):
                character_mtimes[fn] = int(os.path.getmtime(fp))
        for fn in out.get("scene") or []:
            fp = os.path.join(base, "scene", fn)
            if os.path.isfile(fp):
                scene_mtimes[fn] = int(os.path.getmtime(fp))
    except Exception:
        pass
    character_urls, scene_urls = {}, {}
    try:
        for fn in out.get("character") or []:
            fp = os.path.join(base, "character", str(fn).replace("/", os.sep))
            if os.path.isfile(fp):
                character_urls[fn] = self.artifact_url(fp)
        for fn in out.get("scene") or []:
            fp = os.path.join(base, "scene", str(fn).replace("/", os.sep))
            if os.path.isfile(fp):
                scene_urls[fn] = self.artifact_url(fp)
    except Exception:
        pass
    return {"ok": True, "dir": base, "episode_dir": ep,
            "character_mtimes": character_mtimes, "scene_mtimes": scene_mtimes,
            "character_urls": character_urls, "scene_urls": scene_urls,
            **out}


# ── 云链路自愈：桌面一跑批，先确保 仙宫云隧道→网关→上游服务 通 ──────────
# 背景：12-23/25 两次大翻车都是「桌面这边看起来在跑，其实隧道/网关早就死了」，
# 26 镜全部画在墙上。根因有三，对应三招：
#   ① 盒上网关 healthz 曾在事件循环里同步探测 6 个上游 → 整个网关卡死（已修，缓存版）
#   ② 本机隧道进程死亡 / SSH banner 抖动（已修，指数退避 + keepalive）
#   ③ 桌面此前对链路死亡毫无感知 → 本函数：跑批前置体检，不通就自愈到通为止
XGC_TUNNEL_PY = r"C:\Users\13905\.capy\work\xgc-ssh\tunnel9100.py"
XGC_INST_JSON = r"C:\Users\13905\.capy\work\xgc_inst.json"
XGC_TUNNEL_LOG = r"C:\Users\13905\.capy\work\xgc-ssh\tunnel9100.log"


def _chain_healthz(timeout=4.0):
    """GET http://127.0.0.1:9100/healthz。200 即通（网关 healthz 已缓存化，正常毫秒级）。"""
    try:
        req = urllib.request.Request("http://127.0.0.1:9100/healthz",
                                     headers={"Connection": "close"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(4096).decode("utf-8", "replace")
            if r.status == 200:
                try:
                    ups = (json.loads(body).get("upstreams") or {})
                except Exception:
                    ups = {}
                return True, ups
            return False, {"http": r.status}
    except Exception as e:
        return False, {"err": "%s: %s" % (type(e).__name__, str(e)[:100])}


def _kill_tunnel_procs():
    """杀掉所有 tunnel9100 隧道进程（曾出过 5 个僵尸隧道引发 SSH 重连风暴）。

    ⚠️ 必须限定 python.exe + tunnel9100.py：powershell 自身命令行也含
    'tunnel9100'，宽匹配会把 powershell 自己算进去/杀掉（实测踩坑）。
    """
    pids = []
    try:
        ps = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "
              "'python.exe' -and $_.CommandLine -match 'tunnel9100.py' } "
              "| ForEach-Object { $_.ProcessId }")
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, text=True, timeout=30)
        pids = [int(x) for x in (out.stdout or "").split()
                if x.strip().isdigit()]
    except Exception:
        pass
    me = os.getpid()
    killed = []
    for pid in pids:
        if pid == me:
            continue
        try:
            subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                           capture_output=True, timeout=15)
            killed.append(pid)
        except Exception:
            pass
    return killed


def _start_tunnel():
    """用当前解释器（自带 paramiko）把隧道拉起为独立进程。"""
    if not os.path.isfile(XGC_TUNNEL_PY):
        return False, "找不到隧道脚本 %s" % XGC_TUNNEL_PY
    try:
        logf = open(XGC_TUNNEL_LOG, "ab")
        flags = 0
        if os.name == "nt":
            flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
                     | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        subprocess.Popen([sys.executable, XGC_TUNNEL_PY],
                         stdout=logf, stderr=logf,
                         creationflags=flags, close_fds=True)
        return True, "tunnel 已重启"
    except Exception as e:
        return False, "拉起隧道失败：%s" % str(e)[:120]


def _xgc_ssh_run(cmd, timeout=120):
    """SSH 到盒上执行命令（paramiko，读 XGC_INST_JSON；绝不打印密码）。"""
    import paramiko  # ComfyUI python 自带
    with open(XGC_INST_JSON, encoding="utf-8") as f:
        inst = json.load(f)
    cli = paramiko.SSHClient()
    cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    cli.connect(str(inst["ssh_domain"]), port=int(inst["ssh_port"]),
                username=str(inst["ssh_user"]), password=str(inst["password"]),
                timeout=20, banner_timeout=30, auth_timeout=30)
    try:
        _, out, err = cli.exec_command(cmd, timeout=timeout)
        o = (out.read() or b"").decode("utf-8", "replace")[-1500:]
        e = (err.read() or b"").decode("utf-8", "replace")[-600:]
        return o, e
    finally:
        try:
            cli.close()
        except Exception:
            pass


def _preflight_chain(self, label="跑批", stage_key=None):
    """云链路体检+自愈（每个跑批/生成入口先走这里，目标：一跑就通）。

    链路：桌面 → 本机隧道(127.0.0.1:9100) → 盒上网关(:9100) → 上游(9101 出图/9102 h3/...)。
    自愈三步：① 重启本机隧道 ② SSH 拉起盒上网关+服务 ③ 轮询 healthz 至通。
    ⭐ 显存编排（2026-12-26 新增）：24G 卡装不下「出图(15-17G)+TTS(7G)」两个模型，
       同时在卡上出图必 CUDA OOM（曾让 26 镜全 500）。按阶段换模型上卡：
         · 出图/视频类阶段 → 确保出图服务在卡上，**停 TTS**
         · 配音阶段 → 确保 TTS 在卡上，**停出图**
       切换代价 ~2 分钟模型加载，换 26 镜全部能出图。
    返回 (ok: bool, detail: str)；全程写 pipeline_log，让用户看得见。
    """
    def _log(level, text):
        with self.lock:
            self.pipeline_log.append({"level": level, "text": text})

    ok, ups = _chain_healthz()
    if not ok:
        _log("warn", "[链路体检] 仙宫云链路不通（%s）→ 自动自愈中，请稍候…" % json.dumps(ups, ensure_ascii=False)[:120])

        # ① 本机隧道：杀干净再拉起（避免僵尸隧道叠加）
        killed = _kill_tunnel_procs()
        _log("info", "[链路自愈①] 本机隧道进程 %s → 用当前解释器重启隧道"
             % (("已杀 " + ",".join(map(str, killed))) if killed else "本来就没有"))
        _start_tunnel()
        time.sleep(12)
        ok, ups = _chain_healthz(timeout=6)
        if ok:
            _log("info", "[链路自愈①] 隧道重启后链路已通 ✔")

        # ② 盒上服务：SSH 拉起网关 + 需要的上游（banner 抖动要重试）
        if not ok:
            last_err = ""
            for attempt in (1, 2, 3):
                try:
                    o, e = _xgc_ssh_run(
                        "bash /root/deploy/service_start.sh; "
                        "bash /root/deploy/service_start.sh images >/dev/null 2>&1; echo done",
                        timeout=90)
                    _log("info", "[链路自愈②] 已 SSH 拉起盒上网关+出图服务（第 %d 次）%s"
                         % (attempt, ("→ " + o.strip()[-120:]) if o.strip() else ""))
                    break
                except Exception as e:
                    last_err = "%s: %s" % (type(e).__name__, str(e)[:120])
                    _log("warn", "[链路自愈②] SSH 第 %d 次失败：%s，5s 后重试" % (attempt, last_err))
                    time.sleep(5)
            else:
                _log("error", "[链路自愈②] SSH 三次都失败（%s）→ 请检查仙宫云实例是否还在运行" % last_err)
                return False, "ssh heal failed: %s" % last_err

            # ③ 等链路变绿（出图服务冷启动加载模型要 1~2 分钟）
            deadline = time.time() + 240
            while time.time() < deadline:
                ok, ups = _chain_healthz(timeout=6)
                if ok:
                    _log("info", "[链路自愈③] 链路已通 ✔")
                    break
                time.sleep(8)
            if not ok:
                _log("error", "[链路自愈③] 等了 4 分钟链路仍不通 → 请到仙宫云控制台看实例状态/日志")
                return False, "heal timeout"

    # ── 显存编排：按阶段决定谁在卡上 ─────────────────────────────
    _VIDEO_KEYS = ("zone2", "t2v", "r2v", "vid_direct", "i2v", "full")
    try:
        if stage_key in _VIDEO_KEYS:
            # 出图/视频要 15-17G：TTS 在卡上就停掉
            if str(ups.get("tts_custom")) == "ok" or str(ups.get("tts_base")) == "ok":
                _log("info", "[显存编排] 出图需要 ~17G，停掉 TTS 释放 7G（配音时会自动拉回）")
                try:
                    _xgc_ssh_run("bash /root/deploy/service_stop.sh tts >/dev/null 2>&1; echo stopped",
                                 timeout=45)
                    _log("info", "[显存编排] TTS 已停 ✔")
                except Exception as e:
                    _log("warn", "[显存编排] 停 TTS 失败（%s）→ 出图可能因显存不足 500" % str(e)[:80])
            # 出图服务不在卡上则拉起（healthz 的上游状态有 ~15s 缓存延迟）
            if str(ups.get("images")) != "ok":
                _log("info", "[显存编排] 出图服务不在卡上 → SSH 拉起（加载约 2 分钟）")
                _xgc_ssh_run("bash /root/deploy/service_start.sh images >/dev/null 2>&1; echo started",
                             timeout=60)
                deadline = time.time() + 240
                while time.time() < deadline:
                    ok2, ups2 = _chain_healthz(timeout=6)
                    if str((ups2 or {}).get("images")) == "ok":
                        _log("info", "[显存编排] 出图服务已就绪 ✔")
                        break
                    time.sleep(8)
                else:
                    _log("error", "[显存编排] 等了 4 分钟出图服务仍未就绪 → 请看盒上 /root/deploy/logs/images.log")
                    return False, "images service not ready"
        elif stage_key == "voice":
            # TTS 要 ~7G：出图在卡上就停掉
            if str(ups.get("images")) == "ok":
                _log("info", "[显存编排] 配音需要 7G，停掉出图服务释放 17G（出图时会自动拉回）")
                try:
                    _xgc_ssh_run("bash /root/deploy/service_stop.sh images >/dev/null 2>&1; echo stopped",
                                 timeout=60)
                    _log("info", "[显存编排] 出图服务已停 ✔")
                except Exception as e:
                    _log("warn", "[显存编排] 停出图失败（%s）→ 配音可能因显存不足失败" % str(e)[:80])
            if str(ups.get("tts_custom")) != "ok" and str(ups.get("tts_base")) != "ok":
                _log("info", "[显存编排] TTS 不在卡上 → SSH 拉起（加载约 1 分钟）")
                _xgc_ssh_run("bash /root/deploy/service_start.sh tts >/dev/null 2>&1; echo started",
                             timeout=60)
                deadline = time.time() + 180
                while time.time() < deadline:
                    ok2, ups2 = _chain_healthz(timeout=6)
                    if str((ups2 or {}).get("tts_custom")) == "ok" or str((ups2 or {}).get("tts_base")) == "ok":
                        _log("info", "[显存编排] TTS 已就绪 ✔")
                        break
                    time.sleep(8)
                else:
                    _log("error", "[显存编排] 等了 3 分钟 TTS 仍未就绪 → 配音会失败，可单独重跑配音")
                    return False, "tts service not ready"
    except WorkflowError:
        raise
    except Exception as e:
        # 编排失败不拦跑批（旧机无 SSH 配置等情况），只记日志
        _log("warn", "[显存编排] 跳过：%s" % str(e)[:120])

    if ok:
        return True, "healthz ok"
    return True, "chain ok after heal"


def _handle_run(self, body):
    if self.busy():
        raise WorkflowError("已有任务在跑，请先等它结束或点「停止」")
    # ⭐ 云链路体检+自愈：任何跑批入口先确保 仙宫云隧道→网关→上游 通，
    #    「桌面端一跑就能接通」——链路断了自动修，修不好才报错。
    try:
        chain_ok, chain_msg = self._preflight_chain()
        if not chain_ok:
            raise WorkflowError(
                "仙宫云链路自愈失败：%s\n"
                "→ 请检查云实例是否还在运行（设置 → 仙宫云 → 实例）。" % chain_msg)
    except WorkflowError:
        raise
    except Exception as e:
        # 体检本身炸了不应拦住跑批（旧机无 SSH 配置等情况），只记日志
        with self.lock:
            self.pipeline_log.append({"level": "warn",
                                      "text": "[链路体检] 跳过：%s" % str(e)[:120]})
    mode = str(body.get("mode") or "stage").strip()
    # ⚠️ 必须白名单校验：下面是 if/elif 结构，任何不认识的值都会掉进
    #    最后那段「全流程」——一条前端笔误（mode:"batch"）就会启动
    #    区一→区二→静转动→配音→字幕→合成 这条最贵的链路，而用户以为
    #    只是重跑一步。
    if mode not in ("stage", "full", "retry_failed"):
        raise WorkflowError(
            "未知的 mode：%r（只支持 stage / full / retry_failed）" % mode)
    params = dict(self.settings)
    params.update(body.get("params") or {})
    # 参数落盘（下次打开就是上次的设置）
    self.save_settings({k: v for k, v in (body.get("params") or {}).items()
                        if k in DEFAULT_SETTINGS})

    shots = self.shot_count(params)

    # ── P1-2：一键只重试最近失败的镜级步骤 ─────────────────────────
    if mode == "retry_failed":
        stage_filter = body.get("stage") or None
        if stage_filter == "":
            stage_filter = None
        with self.lock:
            failed = list(self.last_failed_steps or [])
        if not failed:
            raise WorkflowError(
                "没有可重试的失败镜（最近一次任务没有失败步骤）。\n"
                "→ 先跑批量阶段；若某镜失败，再点「只重试失败镜」。")
        plan = []
        for item in failed:
            if isinstance(item, dict):
                sk, sh = item.get("stage"), item.get("shot")
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                sk, sh = item[0], item[1]
            else:
                continue
            if stage_filter and sk != stage_filter:
                continue
            if sk not in STAGE_BY_KEY:
                continue
            # 只重试镜级步骤；全局步失败请用原阶段按钮
            if sh is None:
                continue
            try:
                sh = int(sh)
            except (TypeError, ValueError):
                continue
            plan.append((sk, sh))
        if not plan:
            raise WorkflowError(
                "没有匹配的失败镜可重试"
                + ("（过滤阶段 %s）" % stage_filter if stage_filter else "")
                + "。")
        # P1-1：批量 zone2/i2v 仍受资产门闸；恰好 1 镜旁路
        gate_ids = sorted({s for (k, s) in plan
                           if k in ("zone2", "i2v") and s is not None})
        if gate_ids:
            self.assert_direct_img_ready(params)
            self.assert_batch_asset_sheets(
                params, gate_ids, stage=stage_filter or "retry_failed")
            self.assert_asset_approval(
                params, gate_ids,
                stage=stage_filter or "retry_failed")
        if any(k == "i2v" for (k, _s) in plan):
            sd = os.path.join(self.episode_dir(params), "shots")
            have = 0
            if os.path.isdir(sd):
                have = len([f for f in os.listdir(sd)
                            if os.path.splitext(f)[1].lower()
                            in (".png", ".jpg", ".jpeg", ".webp")])
            if have == 0:
                raise WorkflowError(
                    "还没有任何出图（%s 里没有图片），静转动没有可用的首帧。\n"
                    "→ 先重试失败的区二，或跑「区二 · 逐镜出图」。" % sd)
        self.start_plan(plan, mode, params)
        try:
            with self.lock:
                self.pipeline_log.append({
                    "level": "info",
                    "text": "P1-2 只重试失败镜：%s"
                             % (", ".join(
                                 "%s#%s" % (k, s) for k, s in plan)),
                })
        except Exception:
            pass
        return {
            "ok": True,
            "mode": "retry_failed",
            "steps": len(plan),
            "plan": [{"stage": k, "shot": s} for k, s in plan],
            "skipped_ok": True,
        }

    if mode == "stage":
        key = body.get("stage")
        # P0-D：纯文生视频已接到「文生视频落盘」。默认走真·t2v stage。
        # 无厂商额度时 Comfy 会诚实失败；若显式 degrade/fallback 才降级 zone2→i2v。
        if key == "t2v":
            want_degrade = bool(body.get("degrade")) or str(
                body.get("fallback") or "").strip().lower() in (
                "1", "true", "yes", "zone2_i2v", "i2v", "degrade")
            if want_degrade:
                which = body.get("shots") or "all"
                if which == "all":
                    if shots <= 0:
                        raise WorkflowError(
                            "还没有分镜表（%s），请先跑「区一 · 剧本 → 分镜表」"
                            % self.csv_path(params))
                    ids = list(range(1, shots + 1))
                else:
                    try:
                        ids = [int(i) for i in (which if isinstance(which, list) else [which])]
                    except (TypeError, ValueError):
                        raise WorkflowError("shots 参数不合法：%r" % (which,))
                    if not ids:
                        raise WorkflowError("没有指定要跑的镜头")
                    if shots <= 0:
                        raise WorkflowError(
                            "还没有分镜表（%s），请先跑「区一 · 剧本 → 分镜表」"
                            % self.csv_path(params))
                plan = []
                for sid in ids:
                    plan.append(("zone2", sid))
                    plan.append(("i2v", sid))
                self.assert_direct_img_ready(params)
                self.assert_batch_asset_sheets(params, ids, stage="t2v")
                self.assert_asset_approval(params, ids, stage="t2v")
                self.start_plan(plan, mode, params)
                try:
                    with self.lock:
                        self.pipeline_log.append({
                            "level": "warn",
                            "text": (
                                "「文生视频」已按请求降级为：区二出静图 → 静转动"
                                "（未跑 Flux3/Seedance/Grok；真·t2v 请去掉 degrade/fallback）。"
                            ),
                        })
                except Exception:
                    pass
                return {"ok": True, "mode": mode, "steps": len(plan),
                        "degraded_from": "t2v", "via": ["zone2", "i2v"]}
            # 真·t2v：落入下方 STAGE_BY_KEY["t2v"] 正常剪枝「文生视频落盘」
        if key not in STAGE_BY_KEY:
            raise WorkflowError("未知阶段：%s" % key)
        stage = STAGE_BY_KEY[key]
        plan = []
        if stage["loop"]:
            which = body.get("shots") or "all"
            if which == "all":
                if shots <= 0:
                    raise WorkflowError(
                        "还没有分镜表（%s），请先跑「区一 · 剧本 → 分镜表」"
                        % self.csv_path(params))
                plan = [(key, i) for i in range(1, shots + 1)]
            else:
                try:
                    plan = [(key, int(i)) for i in
                            (which if isinstance(which, list) else [which])]
                except (TypeError, ValueError):
                    raise WorkflowError("shots 参数不合法：%r" % (which,))
                if not plan:
                    raise WorkflowError("没有指定要跑的镜头")
                # ⭐ 单镜分支原来漏了这道守卫：分镜表为空时照样提交，
                #    取镜节点拿不到提示词 ⇒ 生成一张「只有画风词」的废图，
                #    还标记成成功。宁可这里直接拦下。
                if shots <= 0:
                    raise WorkflowError(
                        "还没有分镜表（%s），请先跑「区一 · 剧本 → 分镜表」"
                        % self.csv_path(params))
        else:
            plan = [(key, None)]
        # ⭐⭐ i2v 的前置检查：静转动需要「每镜已有一张图」。
        #    工作流里 Kling 的 start_frame 连在出图链（SaveImage 上游）上，
        #    所以 i2v 阶段**会连带跑一遍出图** —— 用户看到「Krea 2 Image」
        #    计费提示其实是对的，但他往往以为自己已经出过图了。
        #    这里在**提交前**把真实情况说清楚，避免他花了一轮云端出图的钱
        #    才发现方向不对。
        # P1-1 asset gate：批量 zone2 / i2v 须资产已批准；单镜旁路
        if key in ("zone2", "i2v", "t2v", "r2v", "vid_direct"):
            gate_ids = [s for (_k, s) in plan if s is not None]
            if key in ("zone2", "i2v", "t2v"):
                self.assert_direct_img_ready(params)
                self.assert_batch_asset_sheets(params, gate_ids, stage=key)
            self.assert_asset_approval(params, gate_ids, stage=key)
        if key == "i2v":
            sd = os.path.join(self.episode_dir(params), "shots")
            have = 0
            if os.path.isdir(sd):
                have = len([f for f in os.listdir(sd)
                            if os.path.splitext(f)[1].lower()
                            in (".png", ".jpg", ".jpeg", ".webp")])
            if have == 0:
                direct = _img_direct_ready(params)
                raise WorkflowError(
                    "还没有任何出图（%s 里没有图片），静转动没有可用的首帧。\n"
                    "→ 先跑「区二 · 逐镜出图」把画面生成出来。\n"
                    "→ 当前区二%s。"
                    % (sd, "会直连你的中转站出图（不扣 Comfy 额度）" if direct
                       else "会走 ComfyUI 云端引擎（**会扣 Comfy 额度**）"))
        if key == "r2v":
            missing = []
            try:
                meta = storyboard.read_meta(self.csv_path(params)) or {}
            except Exception:
                meta = {}
            for (_k, sid) in plan:
                if sid is None:
                    continue
                m = meta.get(str(int(sid))) or meta.get(str(sid)) or {}
                refv = str((m or {}).get("ref_video") or "").strip()
                if not refv:
                    missing.append(str(sid))
            if missing:
                raise WorkflowError(
                    "参考生视频需要每镜已挂「参考视频」（shots_meta.ref_video）。\n"
                    "→ 缺参考的镜：%s\n"
                    "→ 在分镜卡上传/挂载参考视频后再跑 stage=r2v；"
                    "不要与静转动 i2v 混用（防双计费）。"
                    % (", ".join(missing[:20])))
        if key == "vid_direct":
            if not _vid_direct_active(params):
                raise WorkflowError(
                    "生视频直连未启用或配置不齐。\n"
                    "→ 填齐 vid_api_* 并打开 vid_direct_enable 后再跑；"
                    "或改用 i2v / t2v / r2v（Comfy 路径）。")
        # ⭐ 配音阶段：把「只重配这几镜」透传给 DramaVoiceAll.only_shots。
        #    它是个**非连线**输入，不参与缓存签名，所以必须显式写值。
        sel = body.get("shots")
        if key == "voice" and sel and sel != "all":
            ids = sel if isinstance(sel, list) else [sel]
            params["only_shots"] = ",".join(str(int(i)) for i in ids)
        self.start_plan(plan, mode, params)
        return {"ok": True, "mode": mode, "steps": len(plan)}

    # 全流程（mode 已在入口白名单校验，走到这里只剩 "full"）
    csv_exists = count_csv_rows(self.csv_path(params)) is not None
    need_zone1 = not (params.get("reuse_csv") and csv_exists)
    shots = self.shot_count(params)
    if need_zone1:
        shots = 0          # 分镜表还没生成，后面按生成结果来
    if shots <= 0 and not need_zone1:
        raise WorkflowError(
            "分镜表不存在或为空（%s）。请取消「复用已有分镜表」，让全流程先跑区一。"
            % self.csv_path(params))

    plan = []
    for key in FULL_ORDER:
        if key == "zone1":
            if need_zone1:
                plan.append((key, None))
            continue
        if key in ("zone2", "i2v"):
            n = shots if not need_zone1 else 0
            if n <= 0:
                # 区一 刚跑完才知道镜头数，这一步留给「分步执行」更可控
                continue
            plan.extend([(key, i) for i in range(1, n + 1)])
            continue
        plan.append((key, None))

    if not plan:
        raise WorkflowError("没有可执行的步骤")
    # P1-1 asset gate：全流程含批量 zone2/i2v 时同样要求批准
    full_ids = sorted({s for (k, s) in plan
                       if k in ("zone2", "i2v") and s is not None})
    if full_ids:
        self.assert_direct_img_ready(params)
        self.assert_batch_asset_sheets(params, full_ids, stage="full")
        self.assert_asset_approval(params, full_ids, stage="full")
    self.start_plan(plan, mode, params)
    return {"ok": True, "mode": mode, "steps": len(plan)}


def _has_shot_image(episode_dir):
    """episode_dir/shots 里是否已有出图（png/jpg/webp）。"""
    sd = os.path.join(episode_dir, "shots")
    try:
        return any(os.path.splitext(f)[1].lower()
                   in (".png", ".jpg", ".jpeg", ".webp")
                   for f in os.listdir(sd))
    except OSError:
        return False


def _cut_i2v_first_frame(prompt):
    """把 i2v 的首帧入口从「出图链」剪成「读磁盘」，模拟真实执行。

    提交前 `_rewire_i2v_first_frame` 会把 `Kling.start_frame` 改成指向一个
    新加的 `LoadImage`（读 shots/镜NNN），所以出图链根本不会执行。
    成本护栏必须按同样的接线算，否则有图时仍把出图厂商算进去。

    ⚠️ 不能直接改原 prompt：`cost_report` 拿到的是临时副本，
       但上层调用方可能还在用同一份对象。
    """
    out = {}
    for nid, node in (prompt or {}).items():
        ct = str(node.get("class_type") or "")
        ins = node.get("inputs")
        if not isinstance(ins, dict):
            out[nid] = node
            continue
        cut = []
        if "Kling" in ct and "start_frame" in ins:
            cut.append("start_frame")
        if "LTXVImgToVideo" in ct and "image" in ins:
            cut.append("image")
        # ⚠️ 本地 Wan 引擎的首帧入口是 `start_image`（不是 start_frame）。
        #    漏了它 → 有图时护栏仍把整条出图链算成「会执行」，
        #    而真实提交前 _use_existing_shot_for_i2v 已经把它剪掉了。
        if ("Wan22ImageToVideoLatent" in ct or "WanImageToVideo" in ct) \
                and "start_image" in ins:
            cut.append("start_image")
        if not cut:
            out[nid] = node
            continue
        node2 = dict(node)
        node2["inputs"] = {k: v for k, v in ins.items() if k not in cut}
        out[nid] = node2
    return out


def _prune_inactive_branches(prompt, targets):
    """只保留「从 targets 出发、沿被选中的 switch 分支」真正会执行的节点。

    ⭐ 为什么按类型黑名单删是错的：旧实现把 `ImpactSwitch` / `KSampler`
    等类型整类划进 kill 集合，再沿上游闭包扩一圈，结果把 Kling 的出图
    上游连同共享主干一起删掉 —— 实测 61 个节点只剩 2 个，护栏报 0 成本；
    而它只回填一跳，留下的连线全是悬空的。

    正确做法是从输出节点正向走一遍，只走 `wfcore.active_inputs` 认定的
    那条边（switch 的 lazy 语义）。走不到的自然就是不会执行的。
    """
    try:
        keep = set()
        stack = [str(t) for t in (targets or ()) if str(t) in prompt]
        while stack:
            nid = stack.pop()
            if nid in keep:
                continue
            keep.add(nid)
            for up in wfcore.active_inputs(prompt[nid]):
                if up in prompt:
                    stack.append(up)
        return {k: v for k, v in prompt.items() if str(k) in keep}
    except Exception:
        return prompt


def _handle_stop(self):
    with self.lock:
        job = self.job
        active = self._active
        self.job_plan = []
    if job:
        job.stop()
    with self.lock:
        # ⚠️ 没有任务在跑时不要把状态改成「已停止」——那会让界面显示
        #    一次并不存在的停止，而 _drive 已经结束（状态是 done/error）。
        if active or job is not None:
            self.pipeline_state = "stopped"
            self.pipeline_log.append({"level": "warn", "text": "已停止"})
    return {"ok": True}


def _handle_ref_pick_clip(self, body):
    """⭐ 把「已生成的视频片段」注册为某镜的参考视频（复用，不复制文件）。

    与 _handle_ref_upload 的区别：这里不传二进制，只传片段文件名。
    片段在 剧集目录/clips/ 下，但取镜节点的 `_resolve_ref_file` 找的是
    `refs/video/` 与剧集目录 —— 所以这里**建一个硬链接/复制到 refs/video/**，
    让查找优先级统一，避免为「片段」再开一条查找分支。
    """
    shot = body.get("shot")
    name = str(body.get("name") or "").strip()
    if not name:
        raise WorkflowError("缺少片段文件名")
    ep = self.episode_dir(self.settings)
    src = os.path.join(ep, "clips", os.path.basename(name))
    if not os.path.isfile(src):
        raise WorkflowError("找不到片段：%s" % src)
    refs = os.path.join(ep, "refs", "video")
    os.makedirs(refs, exist_ok=True)
    safe = re.sub(r"[\\/:*?\"<>|]+", "_", os.path.basename(name)).strip() or "clip.mp4"
    dst = os.path.join(refs, safe)
    if not os.path.isfile(dst):
        try:
            os.link(src, dst)          # 硬链接：不占额外空间
        except OSError:
            import shutil
            shutil.copy2(src, dst)     # 跨盘/不支持硬链接时回退复制
    csvp = self.csv_path(self.settings)
    meta = storyboard.read_meta(csvp)
    sid = str(int(shot)) if shot else "1"
    entry = dict(meta.get(sid) or {})
    entry["ref_video"] = safe
    meta[sid] = entry
    storyboard.write_meta(csvp, meta)
    return {"ok": True, "name": safe, "path": dst, "shot": sid, "from": src}



#: 场景图落盘子目录 —— 必须与上传/素材库/取镜一致：refs/scene/
SCENESHEET_SUBDIR = os.path.join("refs", "scene")


def _gen_scene_sheets(self, scenes="", names=None, overwrite=False):
    """按「场景设定」生成场景图，落盘到 refs/scene/。

    复用定妆照的 `_gen_sheet_via_comfy`（临时 1 行分镜表 + detach + 强制 csv +
    prune zone2），不改工作流 JSON。
    """
    params = dict(self.settings or {})
    items_src = scenesheet.parse_scenes(scenes or params.get("scenes"))
    if not items_src:
        return {"ok": False,
                "error": "没有解析出场景。场景设定要写成「场景名：环境描述」，每行一个。"}
    # 过粗 → 先按小云雀空镜板自动加细；仍粗才拒生成
    polished_names = []
    try:
        items_src, polished_names = scenesheet.polish_scene_items(items_src)
    except Exception:
        polished_names = []
    try:
        _thin = scenesheet.missing_thin_scene_names(items_src)
    except Exception:
        _thin = []
    if _thin:
        return {"ok": False,
                "error": "以下场景描述过粗，请先补布局/材质/光照/陈设/氛围（约 48 字以上）再生成："
                         + "、".join(_thin),
                "rejected_thin": _thin, "items": [], "errors": [],
                "polished": polished_names}
    if names:
        want = {str(x).strip() for x in names if str(x).strip()}
        items_src = [c for c in items_src if c["name"] in want]
        if not items_src:
            return {"ok": False, "error": "指定的场景名在场景设定里找不到：%s"
                                           % "、".join(sorted(want))}

    if str(params.get("img_channel") or "").strip().lower() == "direct" and not _img_direct_ready(params):
        _ch, why = img_channel(params)
        return {"ok": False, "items": [], "errors": [],
                "error": why or (
                    "直连中转站未配置完整（需同时填写接口地址、Key、模型名），未回落到 Comfy / 仙宫云。"
                    "请到系统设置 → 模型配置补上模型名后再生成无人场景图。"
                )}
    genre, hint = _characters_genre_hint(
        params.get("genre"), params.get("custom_genre"), params.get("script"))
    # 场景参考图与成片画风解耦：参考图是几何/材质一致性锚点，
    # 带上 ARRI 等电影调色会把参考图整体压暗（实测），故用中性描述。
    style = "真实感材质细节，清晰对焦，均匀布光，场景设定参考"
    ep = self.episode_dir(params)
    out_dir = os.path.join(ep, SCENESHEET_SUBDIR)
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as e:
        return {"ok": False, "error": "场景图目录建不出来：%s" % e}

    rows = scenesheet.sheet_rows(items_src, style=style, hint=hint)
    items, errors = [], []
    for row in rows:
        name = row["_name"]
        dst = os.path.join(out_dir, scenesheet.safe_filename(name) + ".png")
        if os.path.isfile(dst) and not overwrite:
            items.append({"name": name, "path": dst, "skipped": True,
                          "url": self.artifact_url(dst)})
            continue
        pos = row["画面提示词"]
        try:
            ch, _why = img_channel(params)
            pos_use = pos
            if ch in ("local", "remote") and _has_cjk(pos):
                pos_use = _translate_for_sd(pos, params) or pos
            if ch in _SHEET_OFFICIAL_CHANNELS:
                raw = _gen_sheet_via_official(params, pos_use, ch)
            else:
                raw = self._gen_sheet_via_comfy(params, pos_use, name, ch)
            dst = _save_image_bytes(raw, os.path.splitext(dst)[0])
            try:
                _br = scenesheet.brighten_ref_image(dst)
                if _br and _br.get("changed"):
                    self._log("场景参考图自动提亮 %s：%.1f → %.1f" % (
                        name, _br.get("mean_before") or 0, _br.get("mean_after") or 0), "info")
            except Exception:
                pass
            items.append({"name": name, "path": dst, "skipped": False,
                          "url": self.artifact_url(dst)})
        except Exception as e:
            errors.append({"name": name, "error": str(e)[:400]})

    polished_text = "\n".join(scenesheet.lines_from_scene_items(items_src))
    out = {"ok": bool(items), "items": items, "errors": errors,
           "dir": out_dir, "genre": genre,
           "polished": polished_names,
           "scenes": polished_text}
    # 场景图重生后补绑：只填空槽 + 修错挂（overwrite=False，
    # 不冲掉用户在分镜台手动挑选的参考图；定稿文件名不变，新图按名字解析即得）
    try:
        if out.get("ok"):
            self.auto_bind_shot_refs(params, overwrite=False)
            out["rebind"] = {"ok": True}
    except Exception as _re:
        out["rebind"] = {"ok": False, "error": str(_re)[:200]}
    return out


def generate_scene_sheets(self, scenes="", names=None, overwrite=False):
    """`/api/scenes/sheets` 入口 —— names 归一化同定妆照。"""
    nm = names
    if isinstance(nm, str):
        nm = [x.strip() for x in re.split(r"[,，、;；\n]+", nm) if x.strip()]
    elif isinstance(nm, (list, tuple)):
        nm = [str(x).strip() for x in nm if str(x).strip()]
    else:
        nm = None
    _st = self.side_task_begin("无人场景图生成", detail="、".join(nm or [])[:120])
    try:
        out = _gen_scene_sheets(self, scenes=scenes or "",
                                names=nm or None,
                                overwrite=bool(overwrite))
    except Exception as e:
        out = {"ok": False, "error": "场景图生成失败：%s" % str(e)[:300],
               "items": [], "errors": [{"name": "", "error": str(e)[:300]}]}
    finally:
        self.side_task_end(_st, ok=bool(out.get("ok")),
                           err=str(out.get("error") or "")[:200])
    return out


def generate_character_sheets(self, characters="", names=None, overwrite=False):
    """`/api/characters/sheets` 的实现 —— 生成定妆照。

    ⚠️ 这里只做**入口适配**，真正干活的是 `_gen_character_sheets`：
       它走区二同一条出图链，云端 / 本地 / 直连 / 远端四种通道都支持。
       之所以要包一层：`names` 从 HTTP 过来可能是字符串（单个角色名），
       而内部按 list 处理，不归一化会变成「按字符遍历」——
       传 "苏小满" 会去找「苏」「小」「满」三个角色，然后一个都匹配不上。
    """
    nm = names
    if isinstance(nm, str):
        nm = [x.strip() for x in re.split(r"[,，、;；\n]+", nm) if x.strip()]
    elif isinstance(nm, (list, tuple)):
        nm = [str(x).strip() for x in nm if str(x).strip()]
    else:
        nm = None
    _st = self.side_task_begin("角色定妆照生成", detail="、".join(nm or [])[:120])
    try:
        out = _gen_character_sheets(self, characters=characters or "",
                                    names=nm or None,
                                    overwrite=bool(overwrite))
    except Exception as e:
        out = {"ok": False, "error": "定妆照生成失败：%s" % str(e)[:300],
               "items": [], "errors": [{"name": "", "error": str(e)[:300]}]}
    finally:
        self.side_task_end(_st, ok=bool(out.get("ok")),
                           err=str(out.get("error") or "")[:200])
    # 定妆重生后：清掉旧 ref_image 绑定并以 overwrite 重挂最新 PNG（mtime 优先）
    try:
        made_names = []
        for it in (out.get("items") or []):
            if it and not it.get("skipped") and it.get("name"):
                made_names.append(str(it["name"]))
        if made_names and out.get("ok"):
            csvp = self.csv_path(self.settings)
            if csvp and os.path.isfile(csvp):
                try:
                    inv = refbind.invalidate_char_sheet_refs(csvp, made_names)
                    out["invalidate"] = inv
                except Exception as _ie:
                    out["invalidate"] = {"ok": False, "error": str(_ie)[:200]}
                try:
                    rebind = self.auto_bind_shot_refs(
                        {"characters": characters or self.settings.get("characters") or ""},
                        overwrite=True)
                    out["rebind"] = rebind
                except Exception as _re:
                    out["rebind"] = {"ok": False, "error": str(_re)[:200]}
    except Exception as _e:
        out["rebind_error"] = str(_e)[:200]
    return out


App.bootstrap = _bootstrap


def _api_prompts(self, qs=None):
    """返回四轮沟通法 / 写作公式提示词（只读，无密钥）。"""
    out = {"ok": True, "prompts": {}}
    try:
        import prompts_loader as pl
    except Exception as e:
        return {"ok": False, "error": "prompts_loader 不可用：%s" % e}
    for key, name in (
        ("zone1_round1", "zone1_round1_text_to_storyboard"),
        ("zone1_round2", "zone1_round2_av_optimize"),
        ("zone1_round3", "zone1_round3_charsheet"),
        ("zone1_round4", "zone1_round4_shot_prompts"),
        ("writing_formula", "writing_formula"),
    ):
        try:
            out["prompts"][key] = pl.load_prompt(name) or ""
        except Exception as e:
            out["prompts"][key] = ""
            out.setdefault("warnings", []).append("%s: %s" % (key, e))
    try:
        out["dirs"] = [str(p) for p in pl.prompt_dirs()]
    except Exception:
        out["dirs"] = []
    return out


def _llm_chat(self, body=None):
    """文案 AI 改写 / 爆款开头：复用 llm_* 设定发 chat.completions。

    不回显 API Key；失败返回 ok=False + desc。body.messages 必填。
    """
    body = body or {}
    messages = body.get("messages") or []

    # 注入短剧写作公式（若磁盘有 packing）；画面提示词草稿等可 skip
    try:
        _skip_wf = bool(body.get("skip_writing_formula") or body.get("skip_formula"))
        _wf = "" if _skip_wf else ((prompts_loader.writing_formula() if prompts_loader else "") or "")
        if _wf and isinstance(messages, list):
            _snip = _wf[:3500]
            messages = ([{"role": "system", "content": "【短剧写作公式】\n" + _snip}] + list(messages))
    except Exception:
        pass
    if not isinstance(messages, list) or not messages:
        return {"ok": False, "stage": "config", "desc": "messages 不能为空", "error": "messages 不能为空"}
    s = self.settings
    base = _norm_api_base(s.get("llm_base_url") or "")
    key = str(s.get("llm_api_key") or "").strip()
    model = str(s.get("llm_model") or "").strip()
    if not base:
        return {"ok": False, "stage": "config", "desc": "还没填接口地址（base_url）", "error": "还没填接口地址（base_url）"}
    if not key:
        return {"ok": False, "stage": "config", "desc": "还没填 API Key", "error": "还没填 API Key"}
    if not model:
        return {"ok": False, "stage": "config", "desc": "还没填模型名", "error": "还没填模型名"}
    try:
        temperature = float(body.get("temperature", s.get("llm_temperature") or 0.7))
    except Exception:
        temperature = 0.7
    try:
        max_tokens = int(body.get("max_tokens") or 2048)
    except Exception:
        max_tokens = 2048
    url = base + "/chat/completions"
    payload = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": False,
    }
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key,
            "User-Agent": "drama-desktop/1.0",
        })
    try:
        _to = int(body.get("timeout") or body.get("timeout_sec") or 90)
    except Exception:
        _to = 90
    _to = max(30, min(420, _to))
    t0 = time.time()
    try:
        with _urlopen_via_proxy_fallback(req, timeout=_to, url=base) as r:
            raw = r.read().decode("utf-8", "replace")
            ms = int((time.time() - t0) * 1000)
            txt = ""
            try:
                j = json.loads(raw)
                ch = (j.get("choices") or [{}])[0]
                txt = ((ch.get("message") or {}).get("content") or "").strip()
            except Exception:
                txt = ""
            if not txt:
                return {"ok": False, "stage": "empty", "model": model, "ms": ms,
                        "desc": "模型返回空内容", "error": "模型返回空内容"}
            return {"ok": True, "stage": "ok", "text": txt, "model": model, "ms": ms,
                    "desc": "ok"}
    except urllib.error.HTTPError as e:
        ms = int((time.time() - t0) * 1000)
        raw = ""
        try:
            raw = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        desc = "上游 HTTP %d" % e.code
        try:
            j = json.loads(raw)
            desc = str(j.get("error") or j.get("message") or j.get("desc") or desc)
            if isinstance(j.get("error"), dict):
                desc = str(j["error"].get("message") or desc)
        except Exception:
            if raw:
                desc = raw[:200]
        return {"ok": False, "stage": "http", "model": model, "ms": ms,
                "desc": desc, "error": desc}
    except Exception as e:
        ms = int((time.time() - t0) * 1000)
        desc = "网络错误：" + (str(e) or "unknown")
        return {"ok": False, "stage": "net", "model": model, "ms": ms,
                "desc": desc, "error": desc}


App.llm_probe = _llm_probe
App.llm_chat = _llm_chat
App.api_prompts = _api_prompts
App.extract_characters = _extract_characters

def _polish_scenes(self, scenes="", force=False):
    """`/api/scenes/polish`：把过粗场景设定加细成小云雀空镜板，供前端覆写。"""
    text = str(scenes or (self.settings or {}).get("scenes") or "").strip()
    if not text:
        return {"ok": False, "error": "场景设定是空的"}
    try:
        new_text, polished = scenesheet.polish_scenes_text(text, force=bool(force))
    except Exception as e:
        return {"ok": False, "error": "加细失败：%s" % str(e)[:200]}
    try:
        self.save_settings({"scenes": new_text})
    except Exception:
        pass
    thin = []
    try:
        thin = scenesheet.missing_thin_scene_names(
            scenesheet.scene_items_from_lines(new_text))
    except Exception:
        pass
    return {
        "ok": True,
        "scenes": new_text,
        "polished": polished,
        "count": len([ln for ln in new_text.splitlines() if ln.strip()]),
        "thin_names": thin,
        "warning": (
            ("已自动加细：" + "、".join(polished)) if polished
            else "当前描述已够细，无需加细"
        ),
    }


App.extract_scenes = _extract_scenes
App.polish_scenes = _polish_scenes

def _normalize_name_list(names):
    """HTTP names → list[str] | None（与定妆入口同款归一化）。"""
    nm = names
    if isinstance(nm, str):
        nm = [x.strip() for x in re.split(r"[,，、;；\n]+", nm) if x.strip()]
    elif isinstance(nm, (list, tuple)):
        nm = [str(x).strip() for x in nm if str(x).strip()]
    else:
        nm = None
    return nm or None


def _gen_character_multiview(self, characters="", names=None, overwrite=False,
                             view_mode="", use_sheet_ref=True):
    """P1-4：按角色设定生成多视图 turnaround，落盘 refs/character/<名>_mv/。

    ? **opt-in**：不改默认「生成定妆照」行为；须显式调本接口 / UI 按钮。
    ? 复用 `_gen_sheet_via_comfy`（区二剪枝），提示词走 `charsheet.multiview_prompt`
      （与 Comfy 节点 DramaMultiView 同文）。
    ? 若已有单视图定妆 `refs/character/<名>.png` 且 use_sheet_ref：
      以绝对路径注入 ref_pick，尽量锁外形（云端/本机看通道是否吃参考）。
    """
    params = dict(self.settings or {})
    chars = charsheet.parse_characters(characters or params.get("characters"))
    if not chars:
        return {"ok": False,
                "error": "没有解析出角色。角色设定要写成「名字：外貌描述」，每行一个。"
                         "（多视图是定妆的下一步，请先填人设。）"}
    if names:
        want = {str(x).strip() for x in names if str(x).strip()}
        chars = [c for c in chars if c["name"] in want]
        if not chars:
            return {"ok": False, "error": "指定的角色名在角色设定里找不到：%s"
                                           % "、".join(sorted(want))}

    vm = charsheet.normalize_view_mode(view_mode)
    genre, hint = _characters_genre_hint(
        params.get("genre"), params.get("custom_genre"), params.get("script"))
    style = str(params.get("style") or "").strip()
    ep = self.episode_dir(params)
    base_dir = os.path.join(ep, CHARSHEET_SUBDIR)
    try:
        os.makedirs(base_dir, exist_ok=True)
    except OSError as e:
        return {"ok": False, "error": "定妆照目录建不出来：%s" % e}

    rows = charsheet.multiview_rows(chars, style=style, hint=hint, view_mode=vm)
    items, errors = [], []
    for row in rows:
        name = row["_name"]
        safe = charsheet.safe_filename(name)
        mv_dir = os.path.join(base_dir, charsheet.multiview_dir_name(name))
        try:
            os.makedirs(mv_dir, exist_ok=True)
        except OSError as e:
            errors.append({"name": name, "error": "多视图目录建不出来：%s" % e})
            continue
        dst_in_dir = os.path.join(mv_dir, "turnaround.png")
        dst_flat = os.path.join(base_dir, safe + "_mv.png")
        if (os.path.isfile(dst_in_dir) or os.path.isfile(dst_flat)) and not overwrite:
            items.append({
                "name": name, "path": dst_in_dir if os.path.isfile(dst_in_dir) else dst_flat,
                "dir": mv_dir, "skipped": True,
                "view_mode": vm,
                "url": self.artifact_url(
                    dst_in_dir if os.path.isfile(dst_in_dir) else dst_flat),
            })
            continue

        pos = row["画面提示词"]
        # 既有单视图定妆作参考（绝对路径，临时 CSV 不在剧集目录也能解析）
        ref_spec = ""
        sheet_path = os.path.join(base_dir, safe + ".png")
        if use_sheet_ref and os.path.isfile(sheet_path):
            ref_spec = "1=%s" % sheet_path.replace("\\", "/")

        try:
            ch, _why = img_channel(params)
            pos_use = pos
            if ch in ("local", "remote") and _has_cjk(pos):
                pos_use = _translate_for_sd(pos, params) or pos
            if ch in _SHEET_OFFICIAL_CHANNELS:
                # 官方 API 通道暂不喂本地 ref 文件；靠多视图提示词扩角度
                raw = _gen_sheet_via_official(params, pos_use, ch)
            else:
                raw = self._gen_sheet_via_comfy(
                    params, pos_use, name + "_mv", ch, ref_pick=ref_spec)
            # 落盘：子目录主文件 + 扁平别名（素材库下拉可直接选）
            dst_in_dir = _save_image_bytes(raw, os.path.splitext(dst_in_dir)[0])
            try:
                import shutil as _sh
                _sh.copy2(dst_in_dir, dst_flat)
            except Exception:
                # 扁平别名失败不致命
                dst_flat = ""
            items.append({
                "name": name,
                "path": dst_in_dir,
                "alias": dst_flat or None,
                "dir": mv_dir,
                "skipped": False,
                "view_mode": vm,
                "used_sheet_ref": bool(ref_spec),
                "url": self.artifact_url(dst_in_dir),
            })
        except Exception as e:
            errors.append({"name": name, "error": str(e)[:400]})

    return {
        "ok": bool(items),
        "items": items,
        "errors": errors,
        "dir": base_dir,
        "view_mode": vm,
        "genre": genre,
        "stage": "multiview",
    }


def generate_character_multiview(self, characters="", names=None,
                                 view_mode="", overwrite=False,
                                 use_sheet_ref=True):
    """`/api/characters/multiview` 入口 —— 多视图 opt-in。"""
    nm = _normalize_name_list(names)
    try:
        return _gen_character_multiview(
            self,
            characters=characters or "",
            names=nm,
            overwrite=bool(overwrite),
            view_mode=view_mode or "",
            use_sheet_ref=bool(use_sheet_ref)
            if use_sheet_ref is not None else True,
        )
    except Exception as e:
        return {"ok": False, "error": "多视图生成失败：%s" % str(e)[:300],
                "items": [], "errors": [{"name": "", "error": str(e)[:300]}]}




def script_summary(self, body=None):
    """导入后剧本摘要确认。默认本地启发式；use_llm 时尽力润色（失败回落）。"""
    body = body or {}
    script = str(body.get("script") or self.settings.get("script") or "").strip()
    title_hint = str(body.get("title_hint") or self.settings.get("drama_name") or "").strip()
    try:
        target = int(body.get("target_shots") or self.settings.get("shots") or 0)
    except Exception:
        target = 0
    use_llm = bool(body.get("use_llm"))

    text = script.replace("\r\n", "\n").replace("\r", "\n").strip()
    lines = [l.strip() for l in text.split("\n") if l.strip()] if text else []
    chars = len(text)
    title = title_hint
    if not title and lines:
        first = lines[0]
        if len(first) <= 24 and not re.search(r"[。！？!?;；]$", first) and "：" not in first and ":" not in first:
            title = first.lstrip("#*- \t")[:32]
    if not title:
        title = "未命名漫剧"
    est = target or len(lines) or 4
    if (not target) and len(lines) <= 1 and len(text) > 80:
        est = max(4, len(re.split(r"(?<=[。！？!?；;])", text)))
    est = max(4, min(120, int(est) or 4))
    who = []
    for l in lines[:40]:
        m = re.match(r"^(.{1,8})[：:]", l)
        if not m:
            continue
        n = m.group(1).strip()
        if n and n not in who and not re.search(r"(旁白|场景|地点|环境|道具)", n):
            who.append(n)
        if len(who) >= 6:
            break
    head = "\n".join(lines[:6])
    bits = [
        "字数约 %s，正文 %d 行，粗估 %d 镜。" % (format(chars, ","), len(lines), est),
        ("疑似出场：%s。" % "、".join(who)) if who else "未从行首冒号解析到角色名（可稍后「从剧本提取」）。",
        ("开篇：%s%s" % (head[:180], "…" if len(head) > 180 else "")) if head else "",
    ]
    summary = "\n".join([b for b in bits if b])
    preview = head
    if len(lines) > 8:
        preview = head + ("\n…（共 %d 行）" % len(lines))
    source = "local"
    if use_llm and text:
        try:
            r = self.llm_chat({
                "messages": [
                    {"role": "system", "content": "你是短剧策划。用中文写 3~6 句剧情摘要，不要标题，不要列举镜号。"},
                    {"role": "user", "content": ("剧名提示：%s\n\n剧本：\n%s" % (title, text[:6000]))},
                ],
                "max_tokens": 400,
                "temperature": 0.4,
            })
            if r.get("ok") and str(r.get("text") or "").strip():
                summary = str(r.get("text") or "").strip()[:4000]
                source = "llm"
        except Exception:
            pass
    return {
        "ok": True,
        "title": title,
        "summary": summary,
        "preview": (preview or "")[:800],
        "chars": chars,
        "lines": len(lines),
        "est_shots": est,
        "source": source,
    }


#: 这份工作流**真正依赖**的自定义节点包（换电脑时必须一起过去）。
#  ⭐ 来源不是猜的：用 ComfyUI 自己的 /object_info 里每个节点的
#     `python_module` 反查出来的（2026-11-30 实测）。其余类型都属于
#     ComfyUI 自带（nodes / comfy_extras / comfy_api_nodes，其中
#     comfy_api_nodes 是云端 Partner 节点，需要联网+API Key）。
#  ⚠️ 加节点时记得同步这张表，否则换电脑体检会漏报。
NODE_PACKS = [
    {
        "pack": "comfyui_drama_pipeline",
        "label": "漫剧流水线（本项目自带，不在插件市场）",
        "install": "把 ComfyUI/custom_nodes/comfyui_drama_pipeline 整个文件夹复制到目标机器的 custom_nodes/ 下，重启 ComfyUI",
        "types": ["DramaScriptToStoryboard", "DramaStoryboardLoad", "DramaCharacterSheet",
                  "DramaMultiView", "DramaVoiceAll", "DramaBuildSRT", "DramaComposeEpisode",
                  "DramaCameraSelect", "DramaCameraLoRA", "DramaShowText"],
    },
    {
        "pack": "ComfyUI-Impact-Pack",
        "label": "Impact Pack（提供引擎切换开关）",
        "install": "ComfyUI Manager 里搜 Impact Pack 安装，或 git clone 到 custom_nodes/",
        "types": ["ImpactSwitch"],
    },
    {
        "pack": "ComfyUI-VideoHelperSuite",
        "label": "VideoHelperSuite（视频合成/预览）",
        "install": "ComfyUI Manager 里搜 VideoHelperSuite 安装",
        "types": ["VHS_VideoCombine"],
    },
    {
        "pack": "ComfyUI-Easy-Use",
        "label": "Easy-Use（IPAdapter 参考图）",
        "install": "ComfyUI Manager 里搜 Easy-Use 安装",
        "types": ["easy ipadapterApply"],
    },
]

#: ComfyUI 自带、但老版本可能没有的内置扩展（不是插件，是版本问题）
CORE_EXTRAS = {
    "ComfySwitchNode": "comfy_extras/nodes_logic.py（ComfyUI 0.3.0+）",
    "LTXVImgToVideo": "comfy_extras/nodes_lt.py",
    "Wan22ImageToVideoLatent": "comfy_extras/nodes_wan.py",
    "ResolutionSelector": "comfy_extras/nodes_resolution.py",
}

#: 模型类控件 → 它在 ComfyUI 里的默认目录（体检时直接告诉用户"放哪"）
ENV_MODEL_DIRS = {
    "ckpt_name": "ComfyUI/models/checkpoints",
    "unet_name": "ComfyUI/models/diffusion_models",
    "clip_name": "ComfyUI/models/text_encoders",
    "clip_name1": "ComfyUI/models/text_encoders",
    "clip_name2": "ComfyUI/models/text_encoders",
    "vae_name": "ComfyUI/models/vae",
    "lora_name": "ComfyUI/models/loras",
    "control_net_name": "ComfyUI/models/controlnet",
    "upscale_model": "ComfyUI/models/upscale_models",
    "model_name": "ComfyUI/models/upscale_models",
}


def _env_preflight(self):
    """环境体检：这份工作流放到**这台机器**上能不能跑，缺什么。

    ⭐ 目标：换电脑后「配好模型 / 指向云端」就能用。要做到这点，
       必须先把两类「换机器就会断」的东西查出来：
         1. **插件没装** —— 工作流用到的自定义节点包不在了。
            ComfyUI 加载时会**整块丢节点、连线全断**，比缺模型更难查；
            所以这一层必须在最前面，且不依赖工作流能否解析。
         2. **模型没装** —— 工作流里写死的文件名在这台机器上不存在。

    ⚠️ 只读：不改工作流、不下载任何东西。
    ⚠️ 模型层取值一律从 `to_api_prompt` 解析后的 inputs 读，
       不要自己拆 widgets_values —— 那个数组和控件并不总一一对应。
    """
    out = {"ok": True, "missing": [], "missing_packs": [], "missing_core": [],
           "checked": 0, "comfy": "", "stages": {}}
    try:
        doc, _mt = self.workflow()
        oi = self.object_info_fast()
        out["comfy"] = str(self.settings.get("comfy_url") or "")
        if not oi:
            out["ok"] = False
            out["error"] = "连不上 ComfyUI，读不到这台机器的模型/节点列表"
            return out

        # ── ⓪ 算力层：本机 ComfyUI 到底有没有 NVIDIA 显卡 ──────────────
        #    换电脑最容易踩的坑：插件齐、模型齐，机器却没 N 卡。
        #    本地出图/出视频慢到不可用，而界面上一切正常 —— 查出来直接说。
        try:
            _st = ComfyClient(self.settings.get("comfy_url")
                              or "http://127.0.0.1:8188").system_stats(timeout=6)
            _devs = (_st or {}).get("devices") or []
            out["devices"] = [{"name": str(d.get("name") or ""),
                               "type": str(d.get("type") or "")} for d in _devs]
            _gpu = [d["name"] for d in out["devices"]
                    if d["type"].lower() == "cuda"]
            out["gpu"] = _gpu[0] if _gpu else ""
            if not _gpu:
                _dn = out["devices"][0]["name"] if out["devices"] else "未知"
                out["gpu_warning"] = (
                    "本机 ComfyUI 没有可用的 NVIDIA 显卡（当前设备：%s）。"
                    "本地出图 / 出视频会极慢或直接不可用 —— 请把出图、视频通道"
                    "切到云端（豆包 / 可灵 / 云服务器）。" % _dn)
        except Exception:
            pass

        used_types = {str(n.get("type")) for n in doc.nodes if n.get("type")}
        known_types = set(oi.keys())

        # ── ① 插件层（先查，且不依赖 to_api_prompt 是否成功）──────────────
        for spec in NODE_PACKS:
            want = [t for t in spec["types"] if t in used_types]
            if not want:
                continue
            miss = [t for t in want if t not in known_types]
            if not miss:
                continue
            out["missing_packs"].append({
                "pack": spec["pack"],
                "label": spec["label"],
                "install": spec["install"],
                "missing_types": miss,
                "partial": len(miss) < len(want),
            })

        for t, hint in CORE_EXTRAS.items():
            if t in used_types and t not in known_types:
                out["missing_core"].append({"type": t, "hint": hint})

        # ── ② 模型层 ──────────────────────────────────────────────────────
        try:
            prompt_all, _rep = wfcore.to_api_prompt(doc, oi)
        except Exception as e:
            out["model_check_error"] = str(e)[:160]
            return out

        # 每个阶段真正会提交的节点集合（只为标「影响哪些阶段」）
        stage_nodes = {}
        for st in (getattr(self, "STAGES", None) or STAGES):
            try:
                tgt = resolve_stage_targets(st, doc)
                if not tgt:
                    continue
                sub = prune_to_ancestors(prompt_all, tgt)
                for nid in sub:
                    stage_nodes.setdefault(str(nid), []).append(st.get("key"))
            except Exception:
                continue
        out["stages"] = {k: len(v) for k, v in stage_nodes.items()}

        for nid, nd in (prompt_all or {}).items():
            ct = str((nd or {}).get("class_type") or "")
            spec = (oi.get(ct) or {}).get("input") or {}
            ins = (nd or {}).get("inputs") or {}
            decls = {}
            for sec in ("required", "optional"):
                decls.update(spec.get(sec) or {})
            for name, decl in decls.items():
                if name not in ins:
                    continue
                if not (isinstance(decl, (list, tuple)) and decl):
                    continue
                opts = decl[0]
                if not (isinstance(opts, list) and opts
                        and all(isinstance(x, str) for x in opts)):
                    continue
                val = ins.get(name)
                if not isinstance(val, str) or not val:
                    continue
                out["checked"] += 1
                if val in opts:
                    continue
                node = doc.by_id.get(int(nid)) if str(nid).isdigit() else None
                out["missing"].append({
                    "node": nid,
                    "type": ct,
                    "title": str((node or {}).get("title") or ""),
                    "field": name,
                    "value": val,
                    "dir": ENV_MODEL_DIRS.get(name) or "",
                    "stages": stage_nodes.get(str(nid), []),
                    "alternatives": list(opts)[:6],
                })
    except Exception as e:
        out["ok"] = False
        out["error"] = str(e)[:200]
    return out


def _migrate_checklist(self):
    """生成「换电脑迁移清单」（Markdown）。

    ⭐ 为什么要有：用户的验收标准是「换电脑、配好模型或指向云端就能用」。
       真到那一刻，他需要一张单子照着做，而不是自己去翻 96 个节点猜。
       这份清单 = 体检结果 + 必须一起带走的设置项 + 不带密钥的提醒。

    ⚠️ **绝不含任何密钥**：只导出「地址/模型名/通道」这类可公开的配置。
       密钥必须在新机器上重新填 —— 写进文件再传出去是最常见的泄露路径。
    """
    r = self._env_preflight()
    lines = ["# 漫剧工作流 · 换电脑迁移清单", ""]
    lines.append("- ComfyUI 地址（当前机器）：`%s`" % (r.get("comfy") or "未设置"))
    if not r.get("ok"):
        lines.append("- ⚠️ 体检失败：%s" % (r.get("error") or ""))
    if r.get("gpu"):
        lines.append("- 本机显卡：`%s`" % r["gpu"])
    elif r.get("gpu_warning"):
        lines.append("- ⚠️ %s" % r["gpu_warning"])
    lines.append("")

    packs = r.get("missing_packs") or []
    lines.append("## 一、要装的插件（%d）" % len(packs))
    if not packs:
        lines.append("这台机器上已经齐了；新机器按同样清单装一遍即可。")
        lines.append("")
        lines.append("这份工作流依赖的插件（新机器必须有）：")
        for spec in NODE_PACKS:
            lines.append("- **%s** — %s" % (spec["pack"], spec["label"]))
            lines.append("  - 装法：%s" % spec["install"])
    else:
        for p_ in packs:
            lines.append("- **%s** — %s" % (p_["pack"], p_["label"]))
            lines.append("  - 缺的节点：`%s`" % ", ".join(p_["missing_types"]))
            lines.append("  - 装法：%s" % p_["install"])
    lines.append("")

    core = r.get("missing_core") or []
    if core:
        lines.append("## 二、ComfyUI 版本")
        for c in core:
            lines.append("- `%s` 需要 %s —— 升级 ComfyUI 本体" % (c["type"], c["hint"]))
        lines.append("")

    miss = r.get("missing") or []
    lines.append("## 三、要装的模型文件（%d）" % len(miss))
    if not miss:
        lines.append("全部就位。")
    for m in miss:
        lines.append("- `%s`" % m["value"])
        lines.append("  - 节点 #%s %s%s" % (m["node"], m["type"], ("（%s）" % m["title"]) if m.get("title") else ""))
        if m.get("dir"):
            lines.append("  - 放：`%s`" % m["dir"])
        if m.get("stages"):
            lines.append("  - 影响阶段：%s" % " / ".join(m["stages"]))
        if m.get("alternatives"):
            lines.append("  - 这台机器已有的替代：%s" % "、".join(m["alternatives"][:3]))
    lines.append("")

    keep = ("workflow", "comfy_url", "img_channel", "video_channel", "ckpt",
            "vid_unet", "vid_clip", "vid_vae", "vid_local_engine",
            "img_model", "vid_model", "llm_base_url", "llm_model",
            "style_pack", "storyboard_mode", "img_steps", "img_cfg",
            "img_megapixels", "img_sampler", "vid_fps", "vid_duration")
    lines.append("## 四、要填的设置（新机器「系统设置」里对齐）")
    for k in keep:
        v = self.settings.get(k)
        if v in (None, ""):
            continue
        lines.append("- `%s` = `%s`" % (k, v))
    lines.append("")
    lines.append("## 五、必须重新填、且**不要**写进这份文件的")
    lines.append("- 各类 API Key / 令牌（LLM、出图、云机）。新机器上现填。")
    lines.append("")
    lines.append("## 六、验证")
    lines.append("1. 新机器启动 ComfyUI，把地址填进「系统设置 → ComfyUI 地址」")
    lines.append("2. 模型页点「开始体检」，应显示插件齐全、模型齐全")
    lines.append("3. 跑「区一拆镜」→「区二出图」各一次")
    return "\n".join(lines)


App._migrate_checklist = _migrate_checklist
App._env_preflight = _env_preflight

def assets_readiness(self, body=None):
    """全局资产门闸只读：角色/场景文本 + refs 定妆/场景图计数。"""
    body = body or {}
    require_sheets = body.get("require_sheets", True)
    if require_sheets in (0, "0", "false", "False", "no"):
        require_sheets = False
    else:
        require_sheets = bool(require_sheets)
    params = body.get("params") if isinstance(body.get("params"), dict) else {}
    s = dict(self.settings or {})
    s.update(params or {})
    characters = str(s.get("characters") or "").strip()
    scenes = str(s.get("scenes") or "").strip()

    def _count_names(text):
        n = 0
        for raw in str(text or "").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if re.match(r"^[·•\-]\s*\S+[:：]", line):
                continue
            if "：" in line or ":" in line or len(line) <= 16:
                n += 1
        return n

    char_names = _count_names(characters)
    scene_names = _count_names(scenes)
    try:
        ep = self.episode_dir(s)
    except Exception:
        ep = ""
    char_files = refbind.list_ref_files(ep, "character") if ep else []
    scene_files = refbind.list_ref_files(ep, "scene") if ep else []
    # 磁盘已有定妆/场景图时，用文件名补齐「已有资产」语义（勿因前端 settings 暂空误拦）
    if char_names <= 0 and char_files:
        char_names = len(char_files)
    if scene_names <= 0 and scene_files:
        scene_names = len(scene_files)
    blockers = []
    if char_names <= 0 and not char_files:
        blockers.append("尚未提取/填写角色设定")
    if scene_names <= 0 and not scene_files:
        blockers.append("尚未提取/填写场景设定")
    if require_sheets:
        if (char_names > 0 or char_files) and not char_files:
            blockers.append("还没有定妆照（refs/character）")
        if (scene_names > 0 or scene_files) and not scene_files:
            blockers.append("还没有无人场景图（refs/scene）")
    ready = len(blockers) == 0
    hint = (
        "资产已齐：可批量出图（仍须每镜资产已批准或单镜调试）"
        if ready else
        "请先：确认摘要 → 提取角色/场景 → 定妆照 + 无人场景图"
    )
    return {
        "ok": True,
        "ready": ready,
        "characters_text": char_names > 0 or bool(char_files),
        "scenes_text": scene_names > 0 or bool(scene_files),
        "char_names": char_names,
        "scene_names": scene_names,
        "char_sheet_count": len(char_files),
        "scene_sheet_count": len(scene_files),
        "char_files": char_files,
        "scene_files": scene_files,
        "blockers": blockers,
        "hint": hint,
        "episode_dir": ep or "",
    }



App.script_summary = script_summary


def _script_draft_prompts(self, body=None):
    """剧本 → 预览用画面提示词草稿（Doubao/文本通道）v3。

    强制五条铁律；注入角色定妆外貌；拒绝集标题/剧本粘贴；不合格自动重试一次。
    """
    import script_draft_prompts as sdp
    body = body or {}
    script = str(body.get("script") or "").strip()
    if not script:
        script = str((self.settings or {}).get("script") or "").strip()
    if not script:
        return {"ok": False, "stage": "config", "desc": "没有剧本文本", "error": "没有剧本文本", "rows": []}
    try:
        target = int(body.get("target_shots") or body.get("targetShots") or 0)
    except Exception:
        target = 0
    drama_name = str(
        body.get("drama_name") or body.get("title")
        or (self.settings or {}).get("drama_name") or ""
    ).strip()
    characters = str(
        body.get("characters") or body.get("character_looks")
        or (self.settings or {}).get("characters") or ""
    ).strip()
    cache_key = (
        script, int(target or 0), drama_name, characters,
    )
    # 同一剧本的并发预览（弹窗重挂 / 连点重生成）共用一次豆包调用。
    slot = _draft_prompts_begin(cache_key)
    if slot.get("wait"):
        ev = slot["event"]
        ev.wait(timeout=420)
        cached = _draft_prompts_result(cache_key)
        if cached is not None:
            return cached
        return {
            "ok": False, "stage": "busy",
            "desc": "画面提示词生成仍在进行，请稍后重试",
            "error": "draft_prompts_busy", "rows": [],
        }

    messages = sdp.build_messages(
        script, target_shots=target, drama_name=drama_name, characters=characters,
    )
    try:
        max_tokens = int(body.get("max_tokens") or 4096)
    except Exception:
        max_tokens = 4096
    try:
        temperature = float(body.get("temperature") or 0.3)
    except Exception:
        temperature = 0.3

    def _call(msgs, temp):
        return self.llm_chat({
            "messages": msgs,
            "temperature": temp,
            "max_tokens": max_tokens,
            "timeout": 360,
            "skip_writing_formula": True,
        })

    r = _call(messages, temperature)
    if not r.get("ok"):
        return {
            "ok": False,
            "stage": r.get("stage") or "llm",
            "desc": r.get("desc") or r.get("error") or "文本模型调用失败",
            "error": r.get("error") or r.get("desc") or "llm failed",
            "model": r.get("model"),
            "ms": r.get("ms"),
            "rows": [],
            "source": "llm_fail",
        }
    rows = sdp.parse_pipe_rows(str(r.get("text") or ""))
    rows = sdp.filter_good_rows(rows)
    retried = 0
    raw_all = [str(r.get("text") or "")]
    while (not rows or not sdp.rows_ok(rows)) and retried < 2:
        retried += 1
        msgs2 = list(messages) + [sdp.retry_nudge_message()]
        r2 = _call(msgs2, min(temperature, 0.15))
        if not r2.get("ok"):
            break
        r = r2
        raw_all.append(str(r.get("text") or ""))
        rows = sdp.filter_good_rows(sdp.parse_pipe_rows(str(r.get("text") or "")))
    # 成功条件：至少 2 条合格行（允许略低于 80% 严阈值，因 filter 已丢弃拼贴）
    if len(rows) < 2:
        return {
            "ok": False,
            "stage": "parse",
            "desc": "模型未产出合格画面提示词（仍像集标题/剧本原文或缺少景别角度色调）",
            "error": "parse_quality",
            "model": r.get("model"),
            "ms": r.get("ms"),
            "raw_preview": (raw_all[-1] if raw_all else "")[:1200],
            "rows": [],
            "source": "llm_bad",
            "retried": retried,
        }
    out_rows = []
    used = set()
    for i, row in enumerate(rows, 1):
        raw_no = str(row.get("shot_no") or row.get("sid") or i).strip()
        if not raw_no or raw_no in used:
            raw_no = str(i)
        used.add(raw_no)
        try:
            idx = int(raw_no)
        except Exception:
            idx = i
        out_rows.append({
            "sid": raw_no,
            "shot_no": raw_no,
            "index": idx,
            "prompt": row.get("prompt") or "",
            "dialogue": row.get("dialogue") or "",
            "seconds": row.get("seconds") or 4,
            "camera": row.get("camera") or "推近",
        })
    out_rows.sort(key=lambda r: (r.get("index") or 0, str(r.get("shot_no") or "")))
    return {
        "ok": True,
        "stage": "ok",
        "desc": "已生成 %d 镜合格画面提示词" % len(out_rows),
        "model": r.get("model"),
        "ms": r.get("ms"),
        "rows": out_rows,
        "source": "llm",
        "count": len(out_rows),
        "retried": retried,
        "characters_injected": bool(characters),
    }


def _script_draft_prompts_locked(self, body=None):
    """包装：保证 _script_draft_prompts 的结果写入单飞槽（含失败）。"""
    body = body or {}
    script = str(body.get("script") or "").strip()
    if not script:
        script = str((self.settings or {}).get("script") or "").strip()
    try:
        target = int(body.get("target_shots") or body.get("targetShots") or 0)
    except Exception:
        target = 0
    drama_name = str(
        body.get("drama_name") or body.get("title")
        or (self.settings or {}).get("drama_name") or ""
    ).strip()
    characters = str(
        body.get("characters") or body.get("character_looks")
        or (self.settings or {}).get("characters") or ""
    ).strip()
    key = (script, int(target or 0), drama_name, characters)
    _st = self.side_task_begin(
        "画面提示词草稿（豆包）",
        detail=(drama_name + (" · 目标 %d 镜" % target if target else ""))[:120])
    try:
        result = _script_draft_prompts(self, body)
    except Exception as e:
        result = {
            "ok": False, "stage": "ex",
            "desc": "生成画面提示词失败：%s" % str(e)[:200],
            "error": str(e)[:200], "rows": [],
        }
    finally:
        self.side_task_end(_st, ok=bool(result.get("ok")),
                           err=str(result.get("desc") or result.get("error") or "")[:200])
    _draft_prompts_finish(key, result)
    return result


_DRAFT_PROMPTS_LOCK = threading.Lock()
_DRAFT_PROMPTS_INFLIGHT = {}


def _draft_prompts_begin(key):
    with _DRAFT_PROMPTS_LOCK:
        slot = _DRAFT_PROMPTS_INFLIGHT.get(key)
        if slot and not slot.get("done"):
            return {"wait": True, "event": slot["event"]}
        ev = threading.Event()
        _DRAFT_PROMPTS_INFLIGHT[key] = {"event": ev, "done": False, "result": None}
        return {"wait": False, "event": ev}


def _draft_prompts_result(key):
    with _DRAFT_PROMPTS_LOCK:
        slot = _DRAFT_PROMPTS_INFLIGHT.get(key) or {}
        return slot.get("result") if slot.get("done") else None


def _draft_prompts_finish(key, result):
    with _DRAFT_PROMPTS_LOCK:
        slot = _DRAFT_PROMPTS_INFLIGHT.get(key)
        if not slot:
            ev = threading.Event()
            slot = {"event": ev, "done": True, "result": result}
            _DRAFT_PROMPTS_INFLIGHT[key] = slot
        else:
            slot["result"] = result
            slot["done"] = True
        try:
            slot["event"].set()
        except Exception:
            pass
        # 短时保留结果，避免连点打两次；不永久缓存以免改设定后读到旧稿
        def _drop():
            time.sleep(20)
            with _DRAFT_PROMPTS_LOCK:
                cur = _DRAFT_PROMPTS_INFLIGHT.get(key)
                if cur is slot:
                    _DRAFT_PROMPTS_INFLIGHT.pop(key, None)
        try:
            threading.Thread(target=_drop, daemon=True).start()
        except Exception:
            pass


App.script_draft_prompts = _script_draft_prompts_locked
App.assets_readiness = assets_readiness
App.generate_character_sheets = generate_character_sheets
App.generate_character_multiview = generate_character_multiview
App.generate_scene_sheets = generate_scene_sheets
App._gen_sheet_via_comfy = _gen_sheet_via_comfy

def _direct_img_models(self, channel="", base="", key=""):
    """列出当前出图通道可用的模型 id（下拉用）。

    - direct / 默认：GET {img_api_base}/models（同 api_probe，不计费）
    - doubao：配置里的 doubao_img_model / 默认 ep，并尽量拉方舟 /models
    失败也返回 200 + ok:false + models(可能含配置兜底)，前端仍可手填。
    """
    s = self.settings or {}
    ch = str(channel or "").strip().lower()
    if not ch:
        try:
            ch, _reason = img_channel(s)
        except Exception:
            ch = str(s.get("img_channel") or "direct").strip().lower() or "direct"

    models = []
    ms = 0
    url = ""
    detail = ""
    stage = "ok"
    desc = ""

    def _add(mid):
        mid = str(mid or "").strip()
        if mid and mid not in models:
            models.append(mid)

    # 当前已填的模型始终置顶，方便回显
    if ch == "doubao":
        try:
            c = doubao.cfg(s)
        except Exception:
            c = {}
        _add(c.get("img_model"))
        _add(getattr(doubao, "DEFAULT_IMG_MODEL", ""))
        _add(s.get("doubao_img_model"))
        base_u = str(base or c.get("base_url") or "").strip()
        key_u = str(key or c.get("api_key") or "").strip()
        if not key_u:
            return {
                "ok": bool(models), "stage": "config" if not models else "ok",
                "channel": "doubao", "models": models, "model_count": len(models),
                "ms": 0, "url": "",
                "desc": ("已列出配置中的豆包出图模型（未填 Key，无法远程拉取）"
                         if models else "还没填豆包 API Key，无法拉取模型列表"),
            }
        probe = self.api_probe(kind="img", base=base_u, key=key_u)
        ms = int(probe.get("ms") or 0)
        url = probe.get("url") or ""
        detail = probe.get("detail") or ""
        for mid in (probe.get("models") or []):
            _add(mid)
        if probe.get("ok"):
            stage, desc = "ok", ("已拉取 %d 个模型（含配置中的 Seedream ep）" % len(models))
            return {"ok": True, "stage": stage, "channel": "doubao", "base": probe.get("base") or base_u,
                    "url": url, "ms": ms, "models": models[:120], "model_count": len(models),
                    "desc": desc}
        # 远程失败仍返回配置兜底
        stage = probe.get("stage") or "http"
        desc = "远程拉取失败：%s；已保留配置中的模型可选手填" % (probe.get("desc") or stage)
        return {"ok": bool(models), "stage": stage, "channel": "doubao",
                "base": probe.get("base") or base_u, "url": url, "ms": ms,
                "models": models[:120], "model_count": len(models),
                "detail": detail, "desc": desc}

    # direct / cloud 等：用直连生图凭据
    _add(s.get("img_api_model"))
    probe = self.api_probe(kind="img", base=base or "", key=key or "")
    ms = int(probe.get("ms") or 0)
    url = probe.get("url") or ""
    detail = probe.get("detail") or ""
    for mid in (probe.get("models") or []):
        _add(mid)
    if probe.get("ok"):
        return {"ok": True, "stage": "ok", "channel": ch or "direct",
                "base": probe.get("base") or "", "url": url, "ms": ms,
                "models": models[:120], "model_count": len(models),
                "desc": probe.get("desc") or ("已拉取 %d 个模型" % len(models))}
    return {"ok": False, "stage": probe.get("stage") or "net", "channel": ch or "direct",
            "base": probe.get("base") or "", "url": url, "ms": ms,
            "models": models[:120], "model_count": len(models),
            "detail": detail,
            "desc": probe.get("desc") or "拉取模型失败（可手动输入模型名）"}


def _direct_img_test(self, body=None):
    """生图测试：用当前通道凭据生成 1 张小图。只应由按钮触发。"""
    body = body if isinstance(body, dict) else {}
    s = dict(self.settings or {})
    # 允许用界面上尚未保存的值覆盖
    for k in ("img_api_base", "img_api_key", "img_api_model",
              "doubao_api_key", "doubao_base_url", "doubao_img_model",
              "img_channel", "doubao_dry_run",
              "img_aspect", "img_direct_size"):
        if k in body and body.get(k) is not None:
            val = body.get(k)
            if isinstance(val, str) and not val.strip() and k.endswith("_key"):
                continue  # 空 key 不覆盖已存
            s[k] = val

    ch = str(body.get("channel") or "").strip().lower()
    if not ch:
        try:
            ch, _reason = img_channel(s)
        except Exception:
            ch = str(s.get("img_channel") or "direct").strip().lower() or "direct"

    prompt = str(body.get("prompt") or "一只橘猫，白底，测试图").strip() or "一只橘猫，白底，测试图"
    model = ""
    t0 = time.time()
    try:
        if ch == "doubao":
            c = doubao.cfg(s)
            model = c.get("img_model") or ""
            if not c.get("api_key") and not c.get("dry_run"):
                return {"ok": False, "stage": "config", "channel": "doubao", "ms": 0,
                        "desc": "还没填豆包 API Key，无法生图测试"}
            # 1K = Seedream 小尺寸，比 2K 便宜
            raw = doubao.generate_image(s, prompt, size="1K", watermark=False)
        else:
            # 非豆包：按直连中转测（用户在「OpenAI 兼容生图」卡片上点测试）
            if body.get("force_direct") or ch == "direct" or str(s.get("img_api_base") or "").strip():
                if not str(s.get("img_api_base") or "").strip():
                    return {"ok": False, "stage": "config", "channel": "direct", "ms": 0,
                            "desc": "还没填接口地址（base_url）"}
                if not str(s.get("img_api_key") or "").strip():
                    return {"ok": False, "stage": "config", "channel": "direct", "ms": 0,
                            "desc": "还没填 API Key"}
                if not str(s.get("img_api_model") or "").strip():
                    return {"ok": False, "stage": "config", "channel": "direct", "ms": 0,
                            "desc": "还没填模型名"}
                model = str(s.get("img_api_model") or "").strip()
                size, aspect = resolve_direct_size(s)
                try:
                    print("[direct_img/test] resolve size=%s aspect=%s model=%s"
                          % (size, aspect, model))
                except Exception:
                    pass
                raw = _gen_one_image(s, prompt, aspect=aspect, size=size, force_direct=True)
                ch = "direct"
            else:
                return {"ok": False, "stage": "config", "channel": ch, "ms": 0,
                        "desc": "当前通道「%s」不支持一键生图测试；请切到直连中转站或豆包 Seedream"
                                % (IMG_CHANNELS.get(ch) or ch)}

        ms = int((time.time() - t0) * 1000)
        out_dir = os.path.join(DATA_DIR, "img_tests")
        os.makedirs(out_dir, exist_ok=True)
        ts = time.strftime("%Y%m%d-%H%M%S")
        safe_model = re.sub(r"[^\w.\-]+", "_", model)[:40] or "model"
        path = os.path.join(out_dir, "test-%s-%s.png" % (ts, safe_model))
        with open(path, "wb") as f:
            f.write(raw)
        try:
            art = self._artifact_url(path)
        except Exception:
            art = "/api/artifact?path=%s" % urllib.parse.quote(path)
        # 日志脱敏
        try:
            print("[direct_img/test] ok channel=%s model=%s ms=%d bytes=%d path=%s"
                  % (ch, model, ms, len(raw), path))
        except Exception:
            pass
        size_info = ""
        try:
            if ch == "direct":
                size_info = " · %s" % size
        except Exception:
            size_info = ""
        return {
            "ok": True, "stage": "ok", "channel": ch, "model": model,
            "ms": ms, "bytes": len(raw), "path": path, "url": art,
            "prompt": prompt,
            "size": locals().get("size") or "",
            "aspect": locals().get("aspect") or "",
            "desc": "生图测试通过（%d ms · %s%s）" % (ms, model or ch, size_info),
        }
    except Exception as e:
        ms = int((time.time() - t0) * 1000)
        msg = str(e)
        # 防密钥泄露
        for k in (str(s.get("img_api_key") or ""), str(s.get("doubao_api_key") or "")):
            if k and len(k) > 6 and k in msg:
                msg = msg.replace(k, k[:4] + "…" + k[-4:])
        try:
            print("[direct_img/test] FAIL channel=%s model=%s ms=%d err=%s"
                  % (ch, model, ms, msg[:200]))
        except Exception:
            pass
        return {"ok": False, "stage": "fail", "channel": ch, "model": model,
                "ms": ms, "desc": msg, "detail": msg[:400]}


App.direct_img_models = _direct_img_models
App.direct_img_test = _direct_img_test
App.api_probe = _api_probe
App.xgc_instances = _xgc_instances
App.xgc_call = _xgc_call
App.check_workflow = _check_workflow
App.preview = _preview
App.handle_upload = _handle_upload
App.tts_synth = _oss_tts_synth
App.tts_clone = _oss_tts_clone
App.music_generate = _oss_music_generate
App.handle_ref_upload = _handle_ref_upload
App.handle_ref_list = _handle_ref_list
App.handle_refs_autobind = _handle_refs_autobind


def _handle_ref_rollback(self, body=None):
    """版本回退：把 refs/<kind>/<name><version> 提升为当前定稿。

    body: {kind: "character"|"scene", name: "祝青梧", version: "_v3"}
      · version 为空字符串 = 无操作（前端只对具体版本发起回退）
      · 回退前把当前定稿归档为 _vN（archive_file_as_version，同重生成轮转）——
        退错了还能再退回来，不会丢任何一版
      · 回退后 auto_bind_shot_refs(overwrite=True)，分镜台立刻用回退后的图
    """
    import shutil
    body = body or {}
    kind = "scene" if str(body.get("kind") or "").strip().lower() == "scene" else "character"
    name = re.sub(r'[\\/:*?"<>|]+', "_", str(body.get("name") or "").strip())
    version = str(body.get("version") or "").strip()
    if version and not re.match(r"^_v\d+$", version):
        return {"ok": False, "error": "版本号格式应为 _vN（如 _v3）"}
    if not name:
        return {"ok": False, "error": "缺少资产名"}
    params = self._load_settings()
    ep = self.episode_dir(params)
    d = os.path.join(ep, "refs", kind)
    if not os.path.isdir(d):
        return {"ok": False, "error": "目录不存在：%s" % d}

    exts = (".png", ".jpg", ".jpeg", ".webp", ".bmp")

    def _find(stem):
        for fn in sorted(os.listdir(d)):
            b = os.path.splitext(fn)[0]
            if b == stem and os.path.splitext(fn)[1].lower() in exts:
                return os.path.join(d, fn)
        return None

    src = _find(name + version) if version else None
    if not src:
        return {"ok": False, "error": "找不到版本文件：%s%s" % (name, version)}
    final = _find(name)
    if final is None:
        # 定稿不存在（被删除/清空）也能回退：直接把版本复制为定稿
        import shutil
        dst = os.path.join(d, name + os.path.splitext(src)[1])
        shutil.copyfile(src, dst)
        try:
            os.utime(dst, None)
        except Exception:
            pass
        rebind = {"ok": False}
        try:
            rebind = self.auto_bind_shot_refs(params, overwrite=False)
        except Exception as _re2:
            rebind = {"ok": False, "error": str(_re2)[:200]}
        self._log("参考图定稿恢复：%s ← %s（此前无定稿）" % (name, os.path.basename(src)), "info")
        return {"ok": True, "final": dst, "restored_from": src,
                "archived_to": None, "rebind": rebind,
                "desc": "已恢复 %s 的定稿 ← %s（此前无定稿）" % (name, os.path.basename(src))}
    if os.path.abspath(src) == os.path.abspath(final):
        return {"ok": True, "unchanged": True, "final": final,
                "desc": "该版本已是当前定稿"}
    archived = None
    try:
        archived = benchmark_helpers.archive_file_as_version(final)
    except Exception:
        archived = None
    shutil.copyfile(src, final)
    try:
        os.utime(final, None)
    except Exception:
        pass
    rebind = {"ok": False}
    try:
        rebind = self.auto_bind_shot_refs(params, overwrite=True)
    except Exception as _re:
        rebind = {"ok": False, "error": str(_re)[:200]}
    self._log("参考图版本回退：%s ← %s%s" % (
        name, os.path.basename(src),
        ("（旧定稿存为 %s）" % os.path.basename(archived)) if archived else ""), "info")
    return {"ok": True, "final": final, "restored_from": src,
            "archived_to": archived, "rebind": rebind,
            "desc": "已回退 %s%s%s" % (
                name,
                " ← " + os.path.basename(src),
                ("（原定稿已存为 %s，可随时再切回）" % os.path.basename(archived)) if archived else "")}


App.handle_ref_rollback = _handle_ref_rollback


def _handle_ref_delete(self, body=None):
    """删除某个参考图版本（版本中心清理用）。

    body: {kind: "character"|"scene", name: "祝青梧", version: "_v3"|""}
      · version="" 表示删当前定稿：删前会把 mtime 最新的 _vN 重命名为定稿顶上
        （绑定文件名不变，分镜台不断链）；没有任何 _vN 时才会真删空。
    不可恢复（无回收站），前端必须二次确认。
    """
    body = body or {}
    kind = "scene" if str(body.get("kind") or "").strip().lower() == "scene" else "character"
    name = re.sub(r'[\\/:*?"<>|]+', "_", str(body.get("name") or "").strip())
    version = str(body.get("version") or "").strip()
    if version and not re.match(r"^_v\d+$", version):
        return {"ok": False, "error": "版本号格式应为 _vN（如 _v3）"}
    if not name:
        return {"ok": False, "error": "缺少资产名"}
    params = self._load_settings()
    ep = self.episode_dir(params)
    d = os.path.join(ep, "refs", kind)
    if not os.path.isdir(d):
        return {"ok": False, "error": "目录不存在：%s" % d}
    exts = (".png", ".jpg", ".jpeg", ".webp", ".bmp")

    def _find(stem):
        for fn in sorted(os.listdir(d)):
            b = os.path.splitext(fn)[0]
            if b == stem and os.path.splitext(fn)[1].lower() in exts:
                return os.path.join(d, fn)
        return None

    target = _find(name + version) if version else _find(name)
    if not target:
        return {"ok": False, "error": "找不到要删除的文件：%s%s" % (name, version)}
    # 双保险：目标必须就在 refs/<kind>/ 这一层
    if os.path.dirname(os.path.abspath(target)) != os.path.abspath(d):
        return {"ok": False, "error": "目标路径异常，已拒绝删除"}
    if version:
        os.remove(target)
        self._log("参考图版本已删除：%s%s" % (name, version), "warn")
        return {"ok": True, "deleted": os.path.basename(target),
                "desc": "已删除 %s%s" % (name, version)}
    # 删当前定稿：**真删除**（不自动顶上）。引用它的分镜槽同步清空，
    # 由用户在参考选择器里重新挑一版（此前「自动顶上」会让绿框永不消失，违背删除预期）
    os.remove(target)
    deleted_base = os.path.basename(target)
    cleared = 0
    try:
        cleared = self._clear_refs_pointing_to(kind, name)
    except Exception as _ce:
        self._log("清理引用槽失败：%s" % str(_ce)[:150], "warn")
    rebind = {"ok": False}
    try:
        rebind = self.auto_bind_shot_refs(params, overwrite=False)
    except Exception as _re:
        rebind = {"ok": False, "error": str(_re)[:200]}
    self._log("参考图当前定稿已删除：%s（无定稿状态；引用槽已清 %s 处）"
              % (name, cleared), "warn")
    return {"ok": True, "deleted": deleted_base, "promoted": None,
            "cleared_slots": cleared, "rebind": rebind,
            "desc": "已删除当前定稿（该资产暂无定稿；分镜台引用已清空，需重新选一版）"}


def _clear_refs_pointing_to(self, kind, name):
    """把 shots_meta 里指向 <name>.png 的参考槽清空，返回清理的槽位数。"""
    try:
        csvp = self.csv_path(self._load_settings())
        meta = storyboard.read_meta(csvp) or {}
    except Exception:
        return 0
    bad = {name.lower(), (name + ".png").lower()}
    n = 0
    for sid, slot in list(meta.items()):
        if not isinstance(slot, dict):
            continue
        slot2 = dict(slot)
        touched = False
        if kind == "character":
            refs = slot2.get("ref_image")
            if isinstance(refs, list) and refs:
                keep = [r for r in refs
                        if str(r or "").strip().lower() not in bad]
                if len(keep) != len(refs):
                    slot2["ref_image"] = keep if keep else [""]
                    touched = True
        else:
            sc = str(slot2.get("ref_scene") or "").strip().lower()
            if sc in bad:
                slot2.pop("ref_scene", None)
                touched = True
        if touched:
            meta[sid] = slot2
            n += 1
    if n:
        try:
            storyboard.write_meta(csvp, meta)
        except Exception:
            pass
    return n


App.handle_ref_delete = _handle_ref_delete
App.handle_ref_pick_clip = _handle_ref_pick_clip
App.handle_run = _handle_run
App._preflight_chain = _preflight_chain
App.handle_stop = _handle_stop


# ══════════════════════════════════════════════════════════════════════
# 启动
# ══════════════════════════════════════════════════════════════════════

def _pick_port(preferred, tries=40):
    import socket
    for i in range(tries):
        port = preferred + i
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise SystemExit("找不到可用端口")


def _setup_logging():
    """用 pythonw.exe 启动时没有控制台，print 会炸 —— 把输出接到日志文件。"""
    if sys.stdout is not None and sys.stderr is not None:
        # ⚠️ 中文 Windows 控制台是 GBK：print 到 ✗/emoji 这类字符会直接
        #    UnicodeEncodeError，曾把跑批的报错路径炸死过（日志卡在
        #    'gbk' codec can't encode）。统一重配成 UTF-8 + 宽松替换。
        for st in (sys.stdout, sys.stderr):
            try:
                st.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
        return None
    os.makedirs(DATA_DIR, exist_ok=True)
    log_path = os.path.join(DATA_DIR, "app.log")
    f = open(log_path, "a", encoding="utf-8", buffering=1)

    class _Tee(object):
        def write(self, s):
            f.write(s)
            return len(s)

        def flush(self):
            f.flush()

    sys.stdout = _Tee()
    sys.stderr = _Tee()
    print("\n" + "=" * 60)
    print("启动于 %s" % time.strftime("%Y-%m-%d %H:%M:%S"))
    return log_path


def _open_window(url):
    """用 Edge/Chrome 的 --app 模式开一个无地址栏窗口（像桌面软件）。"""
    cands = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
    ]
    for exe in cands:
        if exe and os.path.isfile(exe):
            profile = os.path.join(DATA_DIR, "browser-profile")
            os.makedirs(profile, exist_ok=True)
            args = [exe, "--app=%s" % url,
                    "--user-data-dir=%s" % profile,
                    "--window-size=1280,900",
                    "--no-first-run", "--no-default-browser-check"]
            try:
                subprocess.Popen(args, creationflags=0x08000000)  # NO_WINDOW
                return True
            except OSError:
                continue
    return False


def _already_running(port):
    """端口上已经有一个「漫剧桌面端」在跑吗？

    必须绕开系统代理：本机设了 HTTP_PROXY，若走代理，这个自检会拿到 502
    而不是「连不上」，从而误判成「已有实例在跑」。
    """
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:%d/api/ping" % port, timeout=2) as r:
            d = json.loads(r.read().decode("utf-8"))
        return bool(d.get("ok"))
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser(
        description="漫剧桌面端后端（标准库 http.server）")
    ap.add_argument("--port", type=int, default=8760,
                    help="首选端口（被占用时自动 +1 探测）")
    ap.add_argument("--no-browser", action="store_true",
                    help="不自动打开 Edge/Chrome --app 窗口")
    ap.add_argument("--host", default="127.0.0.1",
                    help="绑定地址（默认仅本机）")
    ap.add_argument("--force-new", action="store_true",
                    help="即使已有实例在跑，也另起一个")
    ap.add_argument("--data-dir", default=None, metavar="PATH",
                    help='可写实例状态目录（settings.json / app.log / browser-profile）。默认 <app>/data；多实例请各给独立路径，避免互相踩配置')
    args = ap.parse_args()

    # 必须在 App() / 日志 / 浏览器 profile 之前切换
    configure_data_dir(args.data_dir)

    log_path = _setup_logging()

    # 重复双击：不另起服务，直接把已有窗口唤起来
    if not args.force_new and _already_running(args.port):
        print("检测到已在运行的实例（端口 %d），直接打开窗口" % args.port)
        if not args.no_browser:
            _open_window("http://127.0.0.1:%d/" % args.port)
        return

    port = _pick_port(args.port)
    app = App()
    Handler.app = app
    srv = ThreadingHTTPServer((args.host, port), Handler)
    url = "http://127.0.0.1:%d/" % port
    print("漫剧桌面端已启动：%s" % url)
    print("数据目录：%s" % DATA_DIR)
    print("ComfyUI：%s" % app.settings.get("comfy_url"))
    print("工作流：%s" % app.settings.get("workflow"))
    if log_path:
        print("日志：%s" % log_path)
    else:
        print("（关掉这个窗口即退出；Ctrl+C 停止）")

    if not args.no_browser:
        threading.Thread(target=lambda: (time.sleep(0.6), _open_window(url)),
                         daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
