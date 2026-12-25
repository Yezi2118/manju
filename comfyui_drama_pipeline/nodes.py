# -*- coding: utf-8 -*-
"""
comfyui_drama_pipeline —— 小秘·漫剧流水线节点包
================================================
把「剧本 → 分镜表 → 逐镜出图 → 配音 → 字幕 → 成片」这一条链接进 ComfyUI。

分工：
    文字与工序（本包节点）：拆剧本、取镜、配音、字幕、ffmpeg 合成
    画面（ComfyUI 核心节点）：CheckpointLoaderSimple / CLIPTextEncode /
        EmptyLatentImage / KSampler / VAEDecode / SaveImage

依赖：只用标准库 ＋ 本机已有的 ffmpeg（合成用）。
     配音可选 edge-tts（联网、音色好）或 Windows 系统语音（离线、零安装）。

节点：
    DramaScriptToStoryboard  漫剧·01 剧本拆分镜（调大模型，出分镜表 CSV）
                             题材下拉（24 种），选中后自动把该题材的
                             画面倾向（英文关键词）拼进分镜提示词
                             分镜模式可选「Next Scene 链式」：注入行业标准的
                             分镜延展协议与跨镜一致性锚点
    DramaStoryboardLoad      漫剧·02 取镜（按镜号取提示词/台词/时长/运镜）
                             可接**多张**定妆照（一个场景多个人物）+ 场景图 + 参考视频，
                             透传给下游做「角色一致性 + 场景一致性 + 动作参考」
    DramaCharacterSheet      漫剧·03 定妆照提示词（行业六段式，只产文本）
    DramaMultiView           漫剧·04 多视图提示词（定妆照 → 三/六/十五视图）
    DramaCameraSelect        漫剧·05 运镜选择（万相 2.2 官方 11 维词表）
    DramaCameraLoRA          漫剧·06 运镜 LoRA（十合一特效运镜 + 触发词）
    DramaVoiceLine           漫剧·配音（单句台词出音频）
    DramaVoiceAll            漫剧·整集配音（照分镜表一次配完所有台词镜）
    DramaBuildSRT            漫剧·字幕（据分镜表与配音生成 srt）
    DramaComposeEpisode      漫剧·成片（运镜＋配音＋字幕，ffmpeg 合成）
    DramaShowText            漫剧·文字显示

推荐链路（角色一致性）：
    01 剧本拆分镜 → 03 定妆照提示词 →（原生采样出图）→ 04 多视图
    → 02 取镜（接定妆照 IMAGE）→（原生图生图逐镜出图）→ 05/06 运镜
    → 配音 → 字幕 → 成片

运镜与一致性词表逆向自 RunningHub 头部创作者的公开工作流参数，
详见项目根目录 _rh_i2v_camera.md / _rh_consistency.md / _rh_vertical.md。

漫剧题材下拉（24 种）：都市逆袭 / 都市日常 / 豪门宅斗 / 古言宫廷 / 武侠江湖 /
仙侠玄幻 / 古风权谋 / 玄幻热血 / 悬疑推理 / 刑侦破案 / 民俗灵异 / 末日求生 /
末日丧尸 / 科幻未来 / 赛博朋克 / 星际宇宙 / 言情甜宠 / 青春校园 / 家庭伦理 /
军事战争 / 体育竞技 / 美食日常 / 乡村生活 / 职场商战
（另有「✎ 自定义」可手填）
"""

import csv
import fnmatch
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

try:
    from . import prompts_loader as _drama_prompts
except Exception:
    try:
        import prompts_loader as _drama_prompts
    except Exception:
        _drama_prompts = None


IS_WIN = sys.platform.startswith("win")
NO_WINDOW = 0x08000000 if IS_WIN else 0

DEFAULT_NEGATIVE = (
    "lowres, bad anatomy, bad hands, extra fingers, missing fingers, "
    "worst quality, low quality, jpeg artifacts, watermark, signature, text, "
    "multiple views, deformed face, blurry, extra limbs"
)

DEFAULT_STYLE = (
    "masterpiece, best quality, ultra detailed, cinematic lighting, "
    "chinese comic style, clean line art, soft rim light, "
    "1080x1920 vertical composition, medium shot"
)

VOICE_MAP = {
    "晓晓·女声（联网）": "zh-CN-XiaoxiaoNeural",
    "晓伊·女声（联网）": "zh-CN-XiaoyiNeural",
    "云希·男声（联网）": "zh-CN-YunxiNeural",
    "云扬·男声（联网）": "zh-CN-YunyangNeural",
    "云健·男声（联网）": "zh-CN-YunjianNeural",
    "云夏·少年（联网）": "zh-CN-YunxiaNeural",
    "慧慧·女声（离线SAPI）": "SAPI:Huihui",
}

CAMERA_KINDS = ["固定", "推近", "拉远", "交替"]

# 运镜缩放参数（单一事实来源：z 的上限和源图放大量必须一致，不能各写各的）
#   zoompan 的 z 最大只到 _CAMERA_ZOOM_MAX，所以源图放大到 w*上限 就够了
#   —— zoom 到上限时取样窗正好等于输出尺寸（1:1），再往上放大只是白算像素。
#   实测（1080x1920@30、4s/镜）：scale 2.0x → 2.23s/镜；1.25x → 1.75s/镜（省 ~20%）。
_CAMERA_ZOOM_MAX = 1.25
_CAMERA_ZOOM_STEP = 0.0012   # 每帧推进量

# 台词估时用的默认语速（字/秒）。⚠ 单一事实来源：estimate_seconds 的默认参数、
# DramaBuildSRT 的 cps 控件默认值、DramaComposeEpisode 估算镜头时长时传的值，
# 三处必须同源 —— 否则「字幕时间轴」和「成片时长」会算出不一样的结果。
DEFAULT_CPS = 4.5

# edge-tts 单句超时（秒）。它是 websocket 长连接，没有超时就会永久挂住 ComfyUI 队列。
# 30s 对一句话绰绰有余；真慢成这样说明网络有问题，早点失败好过一直卡着。
EDGE_TIMEOUT = 30

# ══════════════════════════════════════════════════════════════════════
# 配音云端接口（预留）
# ---------------------------------------------------------------
# 现状：edge-tts（联网、免 Key、音色好）与 系统 SAPI（离线、零安装）。
# 但这两条都锁死在特定实现上 —— 想换成 ElevenLabs / MiniMax / 火山 / Azure
# 官方接口时，没有入口。这里预留一个 **OpenAI 兼容** 的 /audio/speech 通道：
# 主流的自建/聚合服务都实现这个协议，填 base_url + key 就能切过去。
#
# 兼容性铁律：**留空即完全走老路径**。不填 Key 时行为与改动前逐字节一致。
# ══════════════════════════════════════════════════════════════════════

#: 云端 TTS 单句超时（秒）。比 edge-tts 宽一点 —— 云端要排队 + 合成。
TTS_TIMEOUT = 90

#: 云端配音后端在下拉里的名字
TTS_BACKEND = "云端API（OpenAI 兼容）"

#: 输出容器：/audio/speech 默认返回 mp3。写成 wav 的兼容服务也能被 media_seconds 认。
TTS_EXT = ".mp3"

# 漫剧题材：每个题材配一套画面倾向，拼到画风后面，避免所有剧都一个味道
CUSTOM = "✎ 自定义（用下面的自定义题材）"

DRAMA_GENRE_HINT = {
    "都市逆袭": "modern city, business suits, glass towers, cold neon rim light",
    "都市日常": "modern city, soft daylight, cozy interior, natural warm tones",
    "豪门宅斗": "luxury mansion, marble and chandeliers, cold elegant light",
    "古言宫廷": "ancient chinese palace, hanfu, silk, lantern warm light",
    "武侠江湖": "jianghu, swordsman, bamboo forest, misty mountains, ink wash",
    "仙侠玄幻": "xianxia, immortal cultivation, floating peaks, glowing runes",
    "古风权谋": "ancient chinese court, dark robes, candlelit hall, tense composition",
    "玄幻热血": "fantasy battle aura, cracked ground, glowing weapons, dynamic angle",
    "悬疑推理": "noir, rain-soaked street, harsh shadows, desaturated palette",
    "刑侦破案": "crime scene, forensic light, urban night, cool blue tones",
    "民俗灵异": "chinese folk horror, paper lanterns, fog, uncanny stillness",
    "末日求生": "post-apocalyptic ruins, dust, harsh backlight, survival gear",
    "末日丧尸": "zombie apocalypse, barricades, blood spatter, handheld feel",
    "科幻未来": "sci-fi, holographic UI, sleek metallic surfaces, cyan glow",
    "赛博朋克": "cyberpunk, neon signs, rain, chrome implants, magenta cyan contrast",
    "星际宇宙": "space opera, starship bridge, nebula backdrop, scale contrast",
    "言情甜宠": "romance, soft bokeh, pastel palette, gentle side light",
    "青春校园": "school uniform, classroom, golden afternoon light, youthful",
    "家庭伦理": "domestic interior, muted warm tones, restrained framing",
    "军事战争": "warzone, smoke, debris, gritty desaturated, epic scale",
    "体育竞技": "sports arena, motion blur, sweat, dramatic low angle",
    "美食日常": "food closeup, steam, warm appetizing light, shallow depth",
    "乡村生活": "rural village, fields, golden hour, earthy natural tones",
    "职场商战": "office high-rise, meeting room, cold light, tense two-shot",
}

DRAMA_GENRE_CHOICES = list(DRAMA_GENRE_HINT.keys()) + [CUSTOM]


# ────────────────────────────────────────────────
# 画风预设库（下拉用）
# 供 DramaScriptToStoryboard / DramaStoryboardLoad 的 style_preset 下拉选择
# 选「✎ 自定义」时改用 style 文本框手写
# ────────────────────────────────────────────────

STYLE_PRESETS = {
    # 华语漫画系
    "国漫厚涂": "chinese comic style, thick paint rendering, bold color blocks, clean line art, soft rim light, cinematic lighting, masterpiece, best quality, ultra detailed",
    "国漫赛璐璐": "chinese animation style, cel shading, clean flat color, crisp line work, bright saturated palette, guoman aesthetic, masterpiece, best quality",
    "港漫线条": "hongkong comic style, bold ink linework, high contrast, dramatic cross hatching, muscular anatomy, gritty urban",
    "台漫清透": "taiwan comic style, delicate line art, translucent watercolor wash, soft pastel palette, gentle expression, clean composition",
    "水墨国风": "ink wash painting, sumi-e, chinese brush stroke, rice paper texture, negative space, monochrome with slight color accent, elegant, masterpiece",
    "国风水墨工笔": "chinese gongbi fine brushwork, meticulous detail, mineral pigment, silk texture, traditional elegant",
    "国风青绿山水": "chinese blue-green landscape painting, mineral pigment qingluo, golden outline, layered mountain mist, traditional court aesthetic",
    "连环画风": "chinese lianhuanhua illustration, black and white line art, engraved texture, vintage 1980s picture book, precise hatching",
    # 日本动画系
    "日漫赛璐璐": "anime style, cel shading, flat color, crisp outline, vivid saturated color, japanese animation, masterpiece, best quality",
    "日漫厚涂": "japanese anime painterly style, soft airbrush shading, rich gradient, glossy highlights, detailed eyes, masterpiece, best quality",
    "新海诚光效": "makoto shinkai style, hyper-detailed sky, lens flare, saturated gradient lighting, photorealistic background, emotional atmosphere",
    "吉卜力幻想": "studio ghibli style, hand-painted background, warm natural palette, gentle character design, nostalgic fantasy, soft daylight",
    "京阿尼日常": "kyoto animation style, clean line art, subtle sakura lighting, delicate expression animation, soft bloom, slice of life",
    "复古动画": "retro anime, 90s animation style, cel shade, slight film grain, muted vintage palette, nostalgic",
    "赛璐璐复古OVA": "80s OVA anime style, hand-drawn cel, visible film grain, dusty warm tones, dramatic shading, vintage mecha aesthetic",
    "赛博朋克动画": "cyberpunk anime style, neon-lit alley, holographic signage, high contrast magenta cyan, rain reflections, tech-noir mood",
    # 韩国漫画系
    "韩漫唯美": "korean webtoon style, soft gradient shading, pastel palette, delicate features, glossy eyes, clean digital art",
    "韩漫剧情": "korean webtoon drama style, semi-realistic anatomy, subtle gradient shading, muted cinematic palette, expressive eyes",
    # 西方漫画系
    "美漫英雄": "american superhero comic style, dynamic pose, bold ink outline, halftone shading, vibrant primary color, dramatic action perspective",
    "美漫写实": "american realistic comic style, detailed rendering, muted cinematic palette, strong value contrast, gritty texture",
    "欧漫线条": "european bande dessinee style, clean ligne claire, flat color area, precise linework, elegant composition",
    "暗黑哥特漫画": "dark gothic comic style, heavy ink shadow, cross hatching, desaturated cold palette, baroque architecture mood",
    # 3D 与写实
    "3D卡通": "3d render, pixar style, stylized character, subsurface scattering, soft global illumination, cinematic depth of field",
    "3D写实": "3d photorealistic render, physically based shading, detailed material, cinematic global illumination, octane render quality",
    "厚涂写实": "semi-realistic live-action comic, near-real skin texture, soft studio lighting, dramatic key light, film grain, cinematic composition",
    "电影质感": "cinematic film still, shot on ARRI ALEXA LF, anamorphic lens, dramatic key light, shallow depth of field, kodak color science",
    "数字油画": "digital oil painting, visible impasto brush stroke, rich pigment layering, museum artwork quality, classical lighting",
    # 特殊风格
    "赛博霓虹": "cyberpunk, neon lighting, magenta cyan contrast, rain-slick streets, chrome implants, volumetric fog, blade runner mood",
    "蒸汽朋克": "steampunk aesthetic, brass and copper machinery, victorian costume, steam and gear detail, warm amber gaslight",
    "暗黑奇幻": "dark fantasy illustration, moody desaturated palette, heavy atmosphere, ornate detail, dramatic chiaroscuro lighting",
    "废土末世": "post-apocalyptic wasteland style, dust and rust texture, harsh backlight, muted earth tones, desolate epic scale",
    "东方玄幻": "eastern xianxia fantasy, floating immortal peaks, glowing rune circle, flowing silk robe, ethereal mist, celestial light beam",
    "浮世绘": "ukiyo-e japanese woodblock print, flat color area, bold contour line, wave and cloud pattern, traditional washi texture",
    "油画古典": "classical oil painting, baroque chiaroscuro, rich earth pigment, museum varnish, rembrandt lighting",
    "像素艺术": "pixel art, 16-bit retro game style, limited palette, crisp pixel edges, isometric or side-scroll perspective",
    "剪影风格": "silhouette art style, backlit figure against bright gradient, strong shape contrast, minimal detail, dramatic mood",
    # 商业平台风
    "红果爆款": "high-appeal chinese short drama style, high saturation, strong rim light, clean background separation, commercial polish, charismatic character design",
    "抖音竖屏": "vertical short video style, high contrast saturated color, punchy lighting, mobile-first composition, eye-catching focal point",
    "B站国创": "bilibili guochuang anime style, vivid color, dynamic composition, modern anime polish, stylish character design",
    # 清稿线稿
    "线稿清稿": "clean line art only, no shading, precise contour, character design sheet quality, white background",
    "铅笔素描": "pencil sketch, graphite texture, cross hatching shading, paper grain, monochrome detailed rendering",
    "漫画分格稿": "manga panel style, screentone shading, bold inking, dynamic panel composition, black and white",
}

STYLE_CUSTOM = "✎ 自定义（用下方 style 文本框）"
STYLE_PRESET_CHOICES = list(STYLE_PRESETS.keys()) + [STYLE_CUSTOM]


def resolve_style(preset, custom_style):
    """归一「画风下拉 + 自定义文本框」，返回最终用于提示词的画风串。

    规则：
      · 选了预设 → 用预设串（忽略文本框）
      · 选了「✎ 自定义」→ 用文本框内容
      · 文本框为空且选了自定义 → 回退到 DEFAULT_STYLE
    """
    p = (preset or "").strip()
    c = (custom_style or "").strip()
    if p.startswith("✎") or p in ("", "自定义"):
        return c or DEFAULT_STYLE
    # 精确命中预设
    if p in STYLE_PRESETS:
        return STYLE_PRESETS[p]
    # 模糊命中（防止大小写/空格差异）
    for k, v in STYLE_PRESETS.items():
        if k in p or p in k:
            return v
    return c or p


# ────────────────────────────────────────────────
# 运镜 / 一致性 词表
# 逆向自 RunningHub 头部创作者的公开工作流参数（详见项目根目录：
# _rh_i2v_camera.md / _rh_consistency.md / _rh_vertical.md）
# ────────────────────────────────────────────────

# 万相 2.2 官方 Wan22PromptSelector「运镜方式」全表（7 项，官方刻意克制）
CAMERA_MOVE = ["——", "镜头推进", "镜头拉远", "镜头左右移动",
               "镜头上摇", "手持镜头", "跟随镜头", "环绕运镜"]
# 官方另外几个正交维度（可同时选，'——' 表示不注入该维度）
CAMERA_SHOT_TYPE = ["——", "干净的单人镜头", "双人镜头", "三人镜头",
                    "群像镜头", "定场镜头"]
CAMERA_FOCAL = ["——", "中焦距", "广角", "长焦", "望远", "超广角-鱼眼"]
CAMERA_SPECIAL = ["——", "移轴摄影", "延时拍摄"]
CAMERA_TONE = ["——", "暖色调", "冷色调", "高饱和度", "低饱和度"]
CAMERA_STYLE = ["——", "赛博朋克", "勾线插画", "废土风格", "毛毡风格", "3D卡通",
                "像素风格", "木偶动画", "水彩画", "黑白动画", "油画风格"]

# 运镜 LoRA 十合一：序号 → (LoRA 文件, 触发词)
# 触发词是 leet 拼写，故意不像自然语言：既不误触发，也不易被后续训练遗忘
CAMERA_LORA_TABLE = {
    # 首项为「不使用」：保证默认状态下不往提示词里注入任何触发词。
    # （工作流里 06 的 prompt 接到了 02 取镜的 lora 字段，若默认就选某个 LoRA，
    #   而链路里又没有 LoraLoader，触发词就只是纯噪声。）
    "—— 不使用":             ("",                          ""),
    "0 快速推近":            ("crash_zoom_in.safetensors",  "cr34sh crash zoom in effect"),
    "1 快速拉远":            ("crash_zoom_out.safetensors", "cr34sh crash zoom out effect"),
    "2 升降镜头上升":        ("crane_up.safetensors",       "cr4n3 crane up effect"),
    "3 升降镜头下降":        ("crane_down.safetensors",     "cr4n3 crane down camera motion"),
    "4 高空俯拍":            ("crane_overhead.safetensors", "cr4n3 crane over the head movement"),
    "5 环绕轨道拍摄":        ("360_Orbit.safetensors",      "0rb4it 360 degree orbit"),
    "6 弧线移动":            ("Arc_shot.safetensors",       "34Ar2c arc the camera moves in a smooth curve around"),
    "7 子弹时间":            ("matrix_shot.safetensors",    "b4ll3t t1m3 bullet time shot"),
    "8 追逐车辆":            ("car_chase.safetensors",      "c4r ch4s3 car chase"),
    "9 推轨变焦（希区柯克）": ("dolly_effect.safetensors",   "d011Ye33ect dolly effect"),
}
CAMERA_LORA_CHOICES = list(CAMERA_LORA_TABLE.keys())

# 分镜表「运镜」列的合法取值：官方 7 项 + 本包原有的中性词
CAMERA_VOCAB = ["推近", "拉远", "固定", "横移",
                "镜头推进", "镜头拉远", "镜头左右移动", "镜头上摇",
                "手持镜头", "跟随镜头", "环绕运镜"]

# Next Scene 协议（逆向自 RunningHub「短剧分镜制作」5624 次采用作品的系统提示词）
NEXT_SCENE_PROTOCOL = """【延展目标】基于上一张图的画面风格、人物外形、光影氛围、镜头语言，生成下一张分镜图，使剧情延续。
【一致性锚点】保持人物外观一致；色调光影与参考图统一；背景元素延续、不突变；人物发色与身形不变；服饰延续衔接、不跳变。
【延续性锚点】动作表情是上一个镜头的自然推进；背景环境连续递进；构图具备电影感（景别/光影/空间层次）。
【镜头语言】从特写/中景/远景/俯拍/跟拍/环绕/侧移/拉远中择一；节奏可为慢推/快切/手持感。
【输出格式】每条分镜以「Next Scene:」开头，后面直接接文字；每段约 100 字，连续文字、无特殊符号、无多余解释；输出需可作为下一张分镜的生成基础。"""

# 定妆照六段式（逆向自 RunningHub 定妆照类作品，最高 10252 次采用）
SHEET_SECTIONS = ("风格与景别", "年龄性别", "脸型五官妆容", "服装", "配饰", "神态")


def resolve_genre(choice, custom=""):
    """归一「下拉 + 自定义」，返回一个可用于提示词的题材字符串。"""
    c = (choice or "").strip()
    cust = (custom or "").strip()
    if c == CUSTOM or c in ("", "自定义") or c.startswith("✎"):
        return cust or "都市逆袭"
    return c or cust or "都市逆袭"


def genre_hint(genre: str) -> str:
    """查题材画面倾向；自定义题材没命中就返回空串（不硬塞不相关词）。

    自定义如「古言甜宠」常不在表里 —— 用关键词软匹配，避免区一题材画面倾向为空。
    """
    g = (genre or "").strip()
    if not g:
        return ""
    for key, val in DRAMA_GENRE_HINT.items():
        if key and (key in g or g in key):
            return val
    soft = (
        (("古言", "古风", "宫廷", "朝代", "穿越"), "古言宫廷"),
        (("武侠", "江湖"), "武侠江湖"),
        (("仙侠", "修仙"), "仙侠玄幻"),
        (("甜宠", "言情", "甜文"), "言情甜宠"),
        (("悬疑", "推理"), "悬疑推理"),
        (("末世", "丧尸"), "末日求生"),
        (("科幻", "星际"), "科幻未来"),
        (("校园", "青春"), "青春校园"),
        (("都市", "职场"), "都市日常"),
    )
    for keys, canon in soft:
        if any(k in g for k in keys):
            return DRAMA_GENRE_HINT.get(canon, "")
    return ""



# ────────────────────────────────────────────────
# 小工具
# ────────────────────────────────────────────────

def sanitize(name: str, limit: int = 60) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', "", name or "")
    return name.replace("..", "").strip().strip(".")[:limit]


# ═══════════════════════════════════════════════════════════════
# 成本护栏 · 节点侧（P0-1，2026-09-27）
# ---------------------------------------------------------------
# 本包**自己不发云端计费请求**（纯文本/ffmpeg 流水线），所以这里不拦「花钱」，
# 而是做一件本包该做的事：**在授权/写盘前把「要花钱的下游配置」显式说出来**。
#
# 为什么需要：工作流的出图/生视频挂在 `ImpactSwitch` 后面，ComfyUI 的
# lazy 求值**只豁免执行、不豁免校验**；而「未选中分支」的非法参数不会报错，
# 一旦被切过去就会直接进云端 API（**真花钱**）。用户又看不到这一步。
#
# 这里的函数是**纯的**（不依赖 ComfyUI 运行时），桌面端也复用同一套判据。
# ═══════════════════════════════════════════════════════════════

#: 云端计费节点在 /object_info 里的 category 前缀（与 wfcore.BILLING_CATEGORY_PREFIXES 一致）
BILLING_CATEGORY_PREFIXES = ("partner/",)

#: 会让花费**放大的**参数名 → 人话
COST_DRIVERS = {
    "resolution": "分辨率档",
    "size": "尺寸",
    "size_preset": "尺寸预设",
    "duration": "视频时长(秒)",
    "duration_seconds": "视频时长(秒)",
    "n": "生成张数",
    "number_of_images": "生成张数",
    "quality": "画质档",
    "generate_audio": "生成音频",
    "thinking_level": "思考档",
    "steps": "采样步数",
}


def billing_node_types(object_info) -> set:
    """哪些节点类型要花钱（category 以 partner/ 开头）。取不到就返回空集。"""
    out = set()
    for ct, spec in (object_info or {}).items():
        if str((spec or {}).get("category") or "").startswith(BILLING_CATEGORY_PREFIXES):
            out.add(ct)
    return out


def cost_hint(object_info, class_types) -> str:
    """给一串节点类型，返回人话提示（该不该提醒用户要花钱）。

    `class_types` 传工作流里**实际会被选中执行**的引擎类型。
    返回空串 = 不花钱，无需提示。
    """
    try:
        bill = billing_node_types(object_info)
        hit = [c for c in (class_types or []) if c in bill]
        if not hit:
            return ""
        return ("⚠️ 以下引擎会调用**云端 API 并真实计费**：%s。\n"
                "   参数越界（例如超过 INT32 的种子、超长时长）不会被 ComfyUI 拦住，"
                "会直接计入消耗。请确认数值合法后再执行。" % "、".join(sorted(set(hit))))
    except Exception:
        return ""


# 大模型调用会重试的状态码：限流(429) 与网关/服务端临时故障(5xx)。
# 其余 4xx 重试也没用 —— 401 是 key 错、400 是请求格式错、404 是模型名错，重试只会白等。
LLM_RETRY_CODES = (429, 500, 502, 503, 504)


def chat_content(raw: bytes, ctype: str = ""):
    """从 /chat/completions 的响应体里取出正文。返回 (content, err)。

    ⭐⭐ 必须同时吃两种形态（实测踩到，别再删）────────────────────────
    ① 标准 OpenAI JSON：`choices[0].message.content`
    ② SSE 流（`text/event-stream`）：`data: {...}` 逐块，正文在
       `choices[].delta.content`，以 `data: [DONE]` 收尾，可能夹 `: heartbeat` 心跳行。

    坑：本机 8899 代理**在 `stream: false` 时依然回 SSE**（Content-Type
    就是 `text/event-stream`，首行是 `: heartbeat`）。此时对响应体直接
    `json.loads` 会抛 `JSONDecodeError: Expecting value: line 1 column 1 (char 0)`
    —— 表现为「区一 · 剧本 → 分镜表」永远失败：
        ❌ 拆镜失败：JSONDecodeError：Expecting value: line 1 column 1 (char 0)
    而 ComfyUI 会把这次**正常返回**（没有抛异常）的失败结果**缓存**下来，
    于是后续所有下游阶段拿到的 `csv_path` 都是空串，连锁报
    「❌ 分镜表读不到或为空」。所以这里必须按 Content-Type + 正文特征双判。
    """
    text = (raw or b"").decode("utf-8", "replace").strip()
    if not text:
        return "", "响应体为空（0 字节）"

    low = (ctype or "").lower()
    looks_sse = ("text/event-stream" in low or text.startswith(":")
                 or text.startswith("data:") or "\ndata:" in text)
    if looks_sse:
        buf = []
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith(":") or not line.startswith("data:"):
                continue                      # 心跳 / 注释行
            payload = line[5:].strip()
            if not payload or payload == "[DONE]":
                continue
            try:
                obj = json.loads(payload)
            except Exception:
                continue                      # 单块坏了不影响其余块
            for ch in (obj.get("choices") or []):
                piece = ((ch.get("delta") or {}).get("content")
                         or (ch.get("message") or {}).get("content") or "")
                if piece:
                    buf.append(piece)
        out = "".join(buf)
        if out:
            return out, ""
        return "", "SSE 响应里没有正文（%d 字节，前 120 字：%s）" % (len(raw), text[:120])

    try:
        obj = json.loads(text)
    except Exception as e:
        return "", "响应不是 JSON：%s（前 120 字：%s）" % (e, text[:120])
    try:
        return obj["choices"][0]["message"]["content"], ""
    except Exception:
        pass
    try:                                      # 少数兼容层用 text 字段
        return obj["choices"][0]["text"], ""
    except Exception:
        return "", "JSON 里找不到正文：%s" % str(obj)[:160]


def post_chat(url, payload, key, attempts=3, timeout=600):
    """POST 到 /chat/completions，对限流与临时故障做指数退避重试。

    拆一集剧本是**一次长请求**（可能几十秒、上万 token），撞上偶发 429/503 就整集白跑，
    代价很高；而这类错误恰恰重试一次多半就好了。所以默认重试 3 次（退避 2s / 4s）。

    返回 (content, err, retries)：成功时 err 为空；失败时 content 为空、err 是原因。

    ⚠️ 响应体可能是 SSE（详见 `chat_content`）——**不能直接 json.loads**。
    """
    body = json.dumps(payload).encode("utf-8")
    # ⚠️ User-Agent 是**必须的**，不是可选项：
    #    实测 ds.redromance.pro 前面挂着 Cloudflare，会按 UA 做指纹拦截。
    #    不设 UA 时 urllib 默认发 `Python-urllib/3.x`，直接返回
    #    `403 error code: 1010`（Cloudflare 的浏览器完整性校验失败）。
    #    这跟 Key、余额、提示词**全都没关系** —— 但报错长得像鉴权失败，
    #    很容易被误判成「Key 填错了」。
    #    实测同一 Key：drama-desktop/1.0 ✅ / 浏览器 UA ✅ / Python-urllib ❌ / 空 ❌
    headers = {"Content-Type": "application/json",
               "Authorization": f"Bearer {key}",
               "User-Agent": "drama-desktop/1.0"}
    err = ""
    for attempt in range(1, attempts + 1):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                ctype = resp.headers.get("Content-Type") or ""
            content, cerr = chat_content(raw, ctype)
            if cerr:
                err = cerr                  # 解析不出正文 ⇒ 当作本次失败，可重试
            else:
                return content, "", attempt - 1
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode("utf-8")[:200]
            except Exception:
                pass
            err = f"HTTP {e.code} {detail}"
            if e.code not in LLM_RETRY_CODES:
                return "", err, attempt - 1     # 重试无意义，立刻失败
        except Exception as e:
            err = f"{type(e).__name__}：{e}"
        if attempt < attempts:
            time.sleep(min(2 ** attempt, 8))    # 2s、4s…… 封顶 8s
    return "", err, attempts - 1


def safe_float(v, default=None):
    """把可能带单位/杂质的数值串转成 float；转不了就回 default。绝不抛异常。

    注意不能只靠 str.isdigit() 判断：'²' 这类上标字符 isdigit() 为真但 float() 会抛
    ValueError（模型偶尔会输出这种字符），所以必须真的 try 一次。
    """
    try:
        s = str(v).replace("s", "").replace("秒", "").strip()
        return float(s) if s else default
    except (TypeError, ValueError):
        return default


def run(cmd, timeout=1800, cwd=None):
    """跑一条命令，返回 (ok, 输出尾巴)。"""
    try:
        p = subprocess.run(
            cmd, cwd=cwd, timeout=timeout, capture_output=True,
            creationflags=NO_WINDOW,
        )
        out = (p.stdout or b"").decode("utf-8", "replace")
        err = (p.stderr or b"").decode("utf-8", "replace")
        tail = (out[-400:] + err[-800:]).strip()
        return p.returncode == 0, tail
    except FileNotFoundError:
        return False, f"找不到可执行文件：{cmd[0]}"
    except subprocess.TimeoutExpired:
        return False, f"超时（>{timeout}s）"
    except Exception as e:
        return False, f"{type(e).__name__}：{e}"


def find_ffmpeg(explicit: str = ""):
    """找 ffmpeg：节点里填的 → PATH → 常见安装处（含 winget、剪映自带）。"""
    if explicit and explicit.strip():
        p = explicit.strip().strip('"')
        if os.path.isfile(p):
            return p
    w = shutil.which("ffmpeg")
    if w:
        return w
    pats = [
        r"C:/ffmpeg/bin/ffmpeg.exe",
        r"C:/Program Files/ffmpeg/bin/ffmpeg.exe",
        os.path.expanduser("~") + r"/AppData/Local/Microsoft/WinGet/Packages/*/ffmpeg*/bin/ffmpeg.exe",
        r"C:/Program Files/JianyingPro/*/ffmpeg.exe",
        os.path.expanduser("~") + r"/AppData/Local/JianyingPro/User Data/Apps/*/ffmpeg.exe",
        r"C:/Program Files (x86)/JianyingPro/*/ffmpeg.exe",
    ]
    for pat in pats:
        hit = sorted(glob.glob(pat))
        if hit:
            return hit[-1]
    return ""


# 时长缓存：(绝对路径, mtime, 大小) -> 秒数
# ffprobe 每次约 200ms；整条流水线（整集配音 / 字幕 / 成片）会对同一批音频重复探测，
# 同一集能重复 3 次，缓存后从「3N 次探测」降到「N 次」。文件被重写时 mtime/大小会变，自动失效。
_MEDIA_SECONDS_CACHE = {}
_MEDIA_SECONDS_CACHE_MAX = 4000


def media_seconds(path: str, ffmpeg_path: str = "") -> float:
    """量音/视频时长；先试 ffprobe，wav 用标准库兜底。结果按 (路径, mtime, 大小) 缓存。"""
    if not path or not os.path.exists(path):
        return 0.0
    try:
        st = os.stat(path)
        key = (os.path.abspath(path), round(st.st_mtime, 3), st.st_size)
    except OSError:
        key = None
    if key is not None:
        hit = _MEDIA_SECONDS_CACHE.get(key)
        if hit is not None:
            return hit

    dur = 0.0
    probe = ""
    if ffmpeg_path:
        cand = os.path.join(os.path.dirname(ffmpeg_path), "ffprobe.exe")
        if os.path.isfile(cand):
            probe = cand
    if not probe:
        probe = shutil.which("ffprobe") or ""
    if not probe:
        # 兜底：调用方没传 ffmpeg_path 时（配音节点就是这样），若用户把 ffmpeg 指到了
        # 剪映等自带目录而 ffprobe 不在 PATH 上，这里就量不到时长 —— wav 还有 wave 兜底，
        # mp3 没有，会静默回落到「按字数估」。所以再用 find_ffmpeg 找一次同目录的 ffprobe。
        ff = find_ffmpeg("")
        if ff:
            cand = os.path.join(os.path.dirname(ff), "ffprobe.exe")
            if os.path.isfile(cand):
                probe = cand
    if probe:
        ok, out = run([probe, "-v", "error", "-show_entries", "format=duration",
                       "-of", "default=nw=1:nk=1", path], timeout=60)
        if ok:
            try:
                dur = round(float(out.strip().splitlines()[-1]), 3)
            except Exception:
                dur = 0.0
    if dur <= 0 and path.lower().endswith(".wav"):
        try:
            import wave
            with wave.open(path, "rb") as w:
                dur = round(w.getnframes() / float(w.getframerate() or 1), 3)
        except Exception:
            dur = 0.0
    if key is not None:
        if len(_MEDIA_SECONDS_CACHE) >= _MEDIA_SECONDS_CACHE_MAX:
            _MEDIA_SECONDS_CACHE.clear()
        _MEDIA_SECONDS_CACHE[key] = dur
    return dur


def estimate_seconds(text: str, cps: float = DEFAULT_CPS) -> float:
    n = len(re.sub(r"\s", "", text or ""))
    return round(max(1.2, n / max(cps, 0.5) + 0.6), 2)


# 一集的目标时长（秒）。用来反推「每镜台词上限」，从而控制成片总时长：
#   成片里每镜时长 = 该镜配音音频长度（见 shot_seconds），所以台词字数才是时长杠杆。
EPISODE_TARGET_SEC = 60.0


def line_char_limit(shots: int) -> int:
    """按「一集约 EPISODE_TARGET_SEC 秒」反推每镜台词字数上限。

    配音时长 ≈ 0.6s 起音 + 字数 / 语速，故：
        每镜时长 = EPISODE_TARGET_SEC / 镜数
        字数上限 = (每镜时长 - 0.6) * 语速
    夹在 [6, 20]：下限保证还能说出话，上限沿用原来的「单镜台词不超过 20 字」。
    镜数少（<15）时按 20 字封顶 —— 少量镜头本来就该给足台词。
    """
    try:
        n = int(shots)
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        return 20
    per = EPISODE_TARGET_SEC / n
    return max(6, min(20, int((per - 0.6) * DEFAULT_CPS)))


NTS_META_NAME = "shots_meta.json"


#: 台词列的「占位词」——模型常用它们表示「这一镜没有台词」。
#  ⚠️ 这些值**不能**送去 TTS：念出来就是「无」「没有」「None」这种噪音台词，
#     而且会占掉该镜的时长、把成片节奏带偏。实测 deepseek 大量输出「无」。
PLACEHOLDER_LINES = frozenset((
    "无", "无台词", "没有", "没有台词", "空", "空白", "略", "略过",
    "none", "null", "n/a", "na", "nil", "-", "—", "--", "——", "…", "...",
    "（无）", "(无)", "【无】", "[无]", "（无台词）", "(无台词)",
))


def is_placeholder_line(s) -> bool:
    """台词是不是「没有台词」的占位写法（应跳过 TTS）。"""
    t = str(s or "").strip()
    if not t:
        return True
    return t.lower().strip(" 　.。·") in PLACEHOLDER_LINES


def read_nts_meta(path: str):
    """读同目录的 `shots_meta.json`（情绪 / 关键人物等旁挂字段）。

    ⚠️ 为什么必须读它（实测根因）──────────────────────────────────
    分镜表 CSV 的权威列顺序**不可改**（取镜/配音/字幕/合成全按位置取列），
    所以「情绪」「关键人物」这两列生成完就被**抽出去存进 shots_meta.json**。
    结果：CSV 里根本没有这两列，而下游节点却去 `row.get("关键人物")` 找 ——
    永远读不到，于是每一镜都被当成「空镜」，被注入
    `absolutely no people, no faces`，人物镜被画成空场景。
    修法：读 CSV 时把 meta 按镜号合并回 row，下游拿到的东西和以前一样。
    """
    if not path:
        return {}
    meta_path = os.path.join(os.path.dirname(os.path.abspath(path)), NTS_META_NAME)
    if not os.path.isfile(meta_path):
        return {}
    for enc in ("utf-8-sig", "utf-8"):
        try:
            with open(meta_path, "r", encoding=enc) as f:
                d = json.load(f)
            if isinstance(d, dict):
                return d
        except (UnicodeDecodeError, ValueError, OSError):
            continue
    return {}


def read_storyboard(path: str):
    """读分镜表 CSV，返回 list[dict]（列名宽容：镜号/画面提示词/台词/时长/运镜）。

    `shots_meta.json` 里的 `people` / `emotion` 会按镜号合并进来 ——
    这两个字段是生成阶段抽出去存旁挂的，不合并的话下游永远读不到。
    """
    rows = []
    if not path or not os.path.exists(path):
        return rows
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            r = {(k or "").strip(): (v or "").strip() for k, v in r.items() if k}
            if not any(r.values()):
                continue
            r.setdefault("镜号", str(len(rows) + 1))
            rows.append(r)
    meta = read_nts_meta(path)
    if meta:
        for r in rows:
            slot = meta.get(str(r.get("镜号", "") or "").strip())
            if not isinstance(slot, dict):
                continue
            ppl = slot.get("people")
            if ppl and not r.get("people"):
                r["people"] = list(ppl) if isinstance(ppl, (list, tuple)) else [ppl]
            emo = slot.get("emotion")
            if emo is not None and not r.get("emotion"):
                r["emotion"] = emo
    return rows


def row_fingerprint(row) -> str:
    """单镜内容指纹：只由这一镜自己的字段决定。

    ⭐ 「只重生成被改的那一镜」的地基（详见 DramaStoryboardLoad.cache_bust 注释）。
    """
    if not row:
        return ""
    keys = ("镜号", "画面提示词", "台词", "时长", "运镜")
    raw = "\x1f".join(str(row.get(k, "") or "").strip() for k in keys)
    h = 0
    for ch in raw:                       # 内置 hash 跨进程不稳定，用自实现的
        h = (h * 131 + ord(ch)) & 0xFFFFFFFFFFFFFFFF
    return "%016x" % h


def parse_shot_ids(spec):
    """把 `"3"` / `"3,5,7"` / `"1-4"` 解析成 {1,3,4,5,7}。

    空串/纯空白 ⇒ None（表示「不限制」，即保持原行为）。
    解析不出任何有效数字也返回 None —— 宁可当「没填」，
    也不要因为用户手滑多打个逗号就把整集配音变成「一镜都不配」。
    """
    s = (spec or "").strip()
    if not s:
        return None
    out = set()
    for part in re.split(r"[,，、;\s]+", s):
        if not part:
            continue
        m = re.match(r"^(\d+)\s*[-~—]\s*(\d+)$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            lo, hi = (a, b) if a <= b else (b, a)
            out.update(range(lo, hi + 1))
            continue
        m = re.match(r"^(\d+)$", part)
        if m:
            out.add(int(m.group(1)))
    return out or None


def shot_no(row, fallback):
    m = re.search(r"\d+", str(row.get("镜号", "")))
    return int(m.group()) if m else fallback


def shot_seconds(row, voices_dir, index, pad, cps, ffmpeg_path, _voice_files=None):
    """该镜时长：有配音按配音长＋留白，否则按台词估，再否则用表里的时长。"""
    audio = voice_path_for(voices_dir, index, _voice_files)
    if audio:
        d = media_seconds(audio, ffmpeg_path)
        if d > 0:
            return round(d + pad, 3), audio
    raw = (row.get("时长") or "").replace("s", "").replace("秒", "").strip()
    try:
        if raw and float(raw) > 0:
            return round(max(1.0, float(raw) + pad if row.get("台词") else float(raw)), 3), audio
    except ValueError:
        pass
    return estimate_seconds(row.get("台词", ""), cps), audio


VOICE_EXT = (".wav", ".mp3", ".m4a", ".flac")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
VIDEO_EXT = (".mp4", ".webm", ".mov", ".mkv")


def index_media(root, exts, recursive=True):
    """一次性列出目录下的目标文件（按路径排序）。

    逐镜循环里复用这份索引，避免每个镜头都重新遍历整棵树 ——
    否则是 O(镜头数 × 文件数)：实测 3000 个文件的出图目录、100 镜要 ~2s 纯扫描。
    """
    if not root or not os.path.isdir(root):
        return []
    # glob.escape：目录名里若含 * ? [ 等通配符，不转义会被 glob 当成模式（找不到文件）
    base = glob.escape(root)
    pat = os.path.join(base, "**", "*.*") if recursive else os.path.join(base, "*.*")
    return [f for f in sorted(glob.glob(pat, recursive=recursive))
            if f.lower().endswith(tuple(exts))]


def _shot_num_re(index):
    """按镜号匹配文件名里的数字，要求**数字前后都不是数字**。

    ⚠️ 原来用 fnmatch 写 `*1.*`，第 1 镜会命中 `11.mp4` / `21.png` ——
       实测就是「第 1 镜拿到第 11 镜的画面」，而且不报错、不提示。
       `(?<!\\d)` / `(?!\\d)` 把数字夹在边界里，`0*` 兼容 `001` / `01` / `1` 三种补零。
    """
    return re.compile(r"(?<!\d)0*%d(?!\d)" % int(index))


def _find_shot_file(files, index, prefixes=("镜", "")):
    """在 files 里按镜号找文件；找不到返回空串。

    先按「镜001」「001」这类显式前缀找，再退到「文件名里出现该镜号」。
    所有匹配都走数字边界正则，避免跨镜号误命中。
    """
    if not files:
        return ""
    num = _shot_num_re(index)
    for prefix in prefixes:
        for f in files:
            base = os.path.basename(f)
            if prefix and not base.startswith(prefix):
                continue
            if num.search(base):
                return f
    return ""


def voice_path_for(voices_dir, index, _files=None):
    """找第 index 镜的配音文件。_files 可传入 index_media() 的预计算结果以避免重复扫描。"""
    files = index_media(voices_dir, VOICE_EXT, recursive=False) if _files is None else _files
    return _find_shot_file(files, index, prefixes=("镜", ""))


def shot_video_for(clips_dir, index, _files=None):
    """找第 index 镜的 clips 视频；没有则返回空串。"""
    files = index_media(clips_dir, VIDEO_EXT, recursive=False) if _files is None else _files
    return _find_shot_file(files, index, prefixes=("镜", ""))


def shot_image_for(shots_dir, index, _files=None):
    """找第 index 镜的出图。_files 可传入 index_media() 的预计算结果以避免重复扫描。"""
    files = index_media(shots_dir, IMAGE_EXT, recursive=True) if _files is None else _files
    hit = _find_shot_file(files, index, prefixes=("镜", ""))
    if hit:
        return hit
    # ⚠️ 兜底：整个目录里**没有任何文件带镜号**时才按顺序取（老命名习惯）。
    #    只要有带号的文件，就不许按位置猜 —— 那会把别的镜的图错配到这一镜。
    if files and not any(re.search(r"\d", os.path.basename(f)) for f in files):
        if 1 <= index <= len(files):
            return files[index - 1]
    return ""


def wrap_text(text: str, per_line: int = 16, max_lines: int = 2):
    text = re.sub(r"\s+", " ", (text or "")).strip()
    if not text:
        return []
    lines = []
    while text and len(lines) < max_lines:
        if len(text) <= per_line:
            lines.append(text)
            text = ""
        else:
            lines.append(text[:per_line])
            text = text[per_line:]
    return lines


# ────────────────────────────────────────────────
# 01 剧本拆分镜
# ────────────────────────────────────────────────

SAMPLE_STORYBOARD = """1|雨夜的老宅门前，青石台阶湿冷，少女撑着黑伞站在门匾下，仰头看"承泽记"三个字|这块匾，挂错了|4.0|推近
2|堂内长桌前，账本摊开，指尖压着某一页，烛光只照亮桌面一角|这一笔，不是我爸签的|4.5|固定
3|窗外雨线如线，玻璃上倒映她的侧脸，屋里另一道影子停在门口没进来|谁在那里|4.0|横移
4|医院长廊白炽灯，隔着玻璃窗，老人手指在床沿轻轻敲了三下|三下，是等我|5.0|推近
5|展厅玻璃罩里的半只绣燕，翅尖翘起，展签上年份被指腹蹭得发亮|这只燕子，飞不起来|4.5|固定
6|直播弹幕一行行滚过屏幕，最后停住六个字，全场镜头推近那张脸|苏长庚还活着|5.5|拉远"""


class DramaScriptToStoryboard:
    """漫剧·01 剧本拆分镜：调大模型把一集剧本切成 N 个镜头，写成 分镜表.csv。"""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "script": ("STRING", {"default": "", "multiline": True}),
                "drama_name": ("STRING", {"default": "我的漫剧"}),
                "genre": (DRAMA_GENRE_CHOICES,),
                "custom_genre": ("STRING", {"default": "",
                                            "tooltip": "题材选「✎ 自定义」时用这里填的题材"}),
                # ★ 画风下拉：选预设即用预设；选「✎ 自定义」则用下面的 style 文本框
                "style_preset": (STYLE_PRESET_CHOICES, {
                    "default": STYLE_PRESET_CHOICES[0],
                    "tooltip": "选一个画风预设。选「✎ 自定义」时用下方 style 文本框手写。",
                }),
                "style": ("STRING", {"default": DEFAULT_STYLE, "multiline": True,
                                     "tooltip": "选「✎ 自定义」画风时用这里；"
                                                "选了预设则以预设为准（此框被忽略）"}),
                "characters": ("STRING", {"default": "", "multiline": True}),
                # ⚠️ 这是**枚举**控件：值必须在这里，否则提交时报 value not in list。
                #    「番茄短剧」是用户实际在用的平台（早期前端 allowCreate 能存进来，
                #    但不在枚举里 ⇒ 改成纯下拉后就选不回去了）。补上。
                "platform": (["红果短剧", "番茄短剧", "抖音", "快手", "B站",
                              "视频号", "通用竖屏"],),
                "shots": ("INT", {"default": 24, "min": 4, "max": 120, "step": 1}),
                "root": ("STRING", {"default": "C:/Users/13905/Desktop/AI漫剧工具/output"}),
                "base_url": ("STRING", {"default": "https://api.deepseek.com/v1"}),
                "model": ("STRING", {"default": "deepseek-chat"}),
                "api_key": ("STRING", {"default": ""}),
                "temperature": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 2.0, "step": 0.05}),
                "max_tokens": ("INT", {"default": 8000, "min": 256, "max": 64000, "step": 256}),
                "mock": ("BOOLEAN", {"default": False}),
            },
            "optional": {
                "storyboard_mode": (["标准分镜", "Next Scene 链式分镜"], {
                    "default": "标准分镜",
                    "tooltip": "Next Scene 链式：注入行业标准的分镜延展协议，"
                               "镜头语言用官方 7 项运镜词，并强制跨镜一致性锚点",
                }),
                "consistency_anchor": ("STRING", {
                    "default": "保持人物主体一致性",
                    "tooltip": "会拼进每一镜的画面提示词末尾，用于跨镜锁定角色",
                }),
                # ⭐ 桌面端「显式执行区一」时注入的一次性随机串（详见 IS_CHANGED）。
                #    手工在 ComfyUI 里用时留空即可 —— 空串也是合法签名，不影响正常缓存。
                "retry_token": ("STRING", {
                    "default": "",
                    "tooltip": "桌面端每次显式重跑区一时注入的一次性随机串，"
                               "用来让「重跑」真的重跑（不填=普通缓存行为）",
                }),
            },
        }

    RETURN_TYPES = ("STRING", "STRING", "STRING")
    RETURN_NAMES = ("storyboard_text", "csv_path", "info")
    FUNCTION = "run"
    CATEGORY = "小秘/漫剧"

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        """⭐ 让「显式重跑区一」每次都真执行 —— 靠桌面端注入的一次性 `retry_token`。

        ── 为什么必须有它（实测证据，别再删）──────────────────────────
        本节点原本没有 IS_CHANGED，于是缓存签名 = class_type + 自身字面量输入
        （`comfy_execution/caching.py` 的 `get_immediate_node_signature`）。
        用户连点两次「▶ 执行：剧本 → 分镜表」⇒ 输入一模一样 ⇒ **第二次命中缓存**：

          · 实测：第二次 0.6s 就结束，日志写「命中缓存：6 个节点」，
            「剧本 → 分镜表」节点**根本没执行**；
          · 成功过：直接返回上次那份分镜表（看着无害，其实「重跑」是假的）；
          · **失败过：直接返回上次那句「❌ 拆镜失败：…」** —— 用户怎么点
            都还是同一个错误，**永远等不到一次真正的重试**。这是最要命的形态，
            也正是「区一失败 ⇒ 后续所有阶段连锁报错」的起点。

        ── 解法 ────────────────────────────────────────────────────
        与「取镜节点 cache_bust」同一套思路：桌面端每次显式执行区一时注入一个
        一次性随机串。它一变 ⇒ 签名变 ⇒ 真的重新调大模型；ComfyUI 里手工用时
        不填（空串），行为与以前完全一致。
        """
        return str(kwargs.get("retry_token") or "")

    @staticmethod
    def _key(api_key):
        if api_key and api_key.strip():
            return api_key.strip()
        for env in ("DRAMA_API_KEY", "NOVEL_API_KEY", "DEEPSEEK_API_KEY",
                    "OPENAI_API_KEY", "SILICONFLOW_API_KEY", "ARK_API_KEY"):
            v = os.environ.get(env)
            if v and v.strip():
                return v.strip()
        return ""

    #: 列名别名 → 权威列。模型经常不按我们要求的列名输出
    #: （实测 deepseek 给的是「景别 | 画面内容 | 台词/音效 | 时长」），
    #: 按名字映射比按位置猜稳得多。
    _COL_ALIASES = {
        "镜号": "no", "镜头号": "no", "编号": "no", "no": "no", "shot": "no",
        "画面提示词": "pos", "画面内容": "pos", "画面": "pos", "提示词": "pos",
        "描述": "pos", "内容": "pos", "画面描述": "pos", "prompt": "pos",
        "台词": "line", "台词/音效": "line", "台词/音效/旁白": "line",
        "对白": "line", "音效": "line", "台词音效": "line",
        "时长": "sec", "时长(秒)": "sec", "秒数": "sec", "duration": "sec",
        "运镜": "cam", "摄法": "cam", "镜头运动": "cam", "镜头": "cam",
        "景别": "shot_size", "情绪": "emo", "情绪强度": "emo",
        "关键人物": "who", "人物": "who", "出场人物": "who", "角色": "who",
    }

    @staticmethod
    def _norm_no(v):
        """把模型给的镜号归一成**连续整数 1..N**。

        ── 为什么必须归一（实测踩到）──────────────────────────────
        模型常按场景编号：`1-1-01`、`1-2-01`、`S01`……
        而下游全部按 `镜NNN` 命名产物（镜001.png、镜002.wav），
        取镜节点也用 `index`（1,2,3…）取第 N 行。
        不归一就会出现「镜001 / 镜1-1-01」两套编号对不上，
        静转动/合成按镜号找不到文件。
        """
        s = str(v or "").strip()
        if not s:
            return ""
        m = re.search(r"(\d+)(?!.*\d)", s)      # 取最后一组数字：1-1-03 → 3
        return m.group(1) if m else ""

    @staticmethod
    def _clean_line(v):
        """清掉台词列里的**音效描述**，只留真正要念的台词。

        ⚠️ 实测：模型把「台词/音效」合成一列，写出「雨声」「咳嗽声（重）」
           「脚步声、雨声渐弱」。这些被 TTS 念出来会变成
           「雨声。脚步声、雨声渐弱。」——成片里极其突兀。
           判据：整段只是音效词（且没有引号/冒号）就清空。
        """
        s = str(v or "").strip()
        if not s:
            return s
        # 带角色名/引号的，一定是对白，保留
        if re.search(r"[：:""「」『』]", s):
            return s
        # 纯音效词：去掉这些词后什么都不剩 ⇒ 不是台词
        noise = re.sub(
            r"(雨声|水滴声|脚步声|咳嗽声|门轴声|布料摩擦声|更鼓声|雷声|风声|"
            r"轿帘掀动声|掀动声|摩擦声|喘气声|呼吸声|心跳声|"
            r"渐弱|渐强|放大|（[^）]*）|\([^)]*\)|音效|环境声|BGM|"
            r"[、，,。.\s]|OS|os)+", "", s)
        return "" if not noise.strip() else s

    @classmethod
    def _col_key(cls, name):
        """把表头单元格映射成内部列键。认不出返回 ""。"""
        s = re.sub(r"[\s*`_]", "", str(name or "")).strip().strip("|").lower()
        if not s:
            return ""
        # 先精确匹配，再前缀匹配（「台词/音效」→「台词」）
        for k, v in cls._COL_ALIASES.items():
            if s == k.lower():
                return v
        for k, v in cls._COL_ALIASES.items():
            if s.startswith(k.lower()) or k.lower() in s:
                return v
        return ""

    @classmethod
    def _parse(cls, text):
        """解析模型输出 → [[镜号, 画面提示词, 台词, 时长, 运镜, 情绪, 关键人物], ...]

        ── 为什么要按**列名**映射，而不是按位置 ──────────────────────
        实测（deepseek-v4.1-flash）：即使提示词里明确要求
        「镜号|画面提示词|台词|时长|运镜|情绪|关键人物」，
        模型仍然会输出 Markdown 表格：
            | 镜号 | 景别 | 画面内容 | 台词/音效 | 时长 |
            |------|------|----------|-----------|------|
            | 1-1-01 | 大远景 | 雨夜，沈府后巷… | 雨声 | 3s |
        列数、列名、顺序全都不一样。按位置解析会：
          · 把「景别」当成「画面提示词」（大远景 → 出图全是空镜）
          · 把「画面内容」当成「台词」（整段描述被 TTS 念出来）
        —— 这正是用户说的「分镜提示词不准确 / 图片和提示词对不上」。
        所以这里先找表头、按名字建映射；找不到表头才退回按位置。
        """
        lines = (text or "").splitlines()

        def cells(line):
            return [p.strip() for p in re.split(r"\s*[|｜\t]\s*", line.strip().strip("|").strip())]

        def is_sep(parts):
            return bool(parts) and all(
                re.fullmatch(r"[:\-—=+*_\s]{3,}", p or "") for p in parts)

        # ── 第一遍：找表头，建立「输出列位置 → 内部列键」映射 ──
        colmap = {}
        for line in lines:
            if "|" not in line and "\t" not in line:
                continue
            parts = cells(line)
            if len(parts) < 2 or is_sep(parts):
                continue
            keys = [cls._col_key(p) for p in parts]
            known = [k for k in keys if k]
            # 至少认出「镜号」和一个内容列，才当成表头
            if "no" in known and len(known) >= 2:
                colmap = {i: k for i, k in enumerate(keys) if k}
                break

        rows = []
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            # 分隔行 / 表头行 / 纯文字（备注）都要跳过
            if "|" not in line and "\t" not in line:
                continue
            parts = cells(line)
            if len(parts) < 2 or is_sep(parts):
                continue
            if colmap:
                # 这一行本身是不是表头？认出来的键和表头一致就跳过
                keys = [cls._col_key(p) for p in parts]
                if sum(1 for k in keys if k) >= max(2, len(colmap) - 1):
                    continue

            rec = {"no": "", "pos": "", "line": "", "sec": "", "cam": "",
                   "emo": "", "who": "", "shot_size": ""}
            if colmap:
                for i, v in enumerate(parts):
                    k = colmap.get(i)
                    if k and k in rec and not rec[k]:
                        rec[k] = v
            else:
                # 没有表头：退回按位置（旧行为，兼容手工写的分镜表）
                order = ["no", "pos", "line", "sec", "cam", "emo", "who"]
                for i, v in enumerate(parts[:7]):
                    rec[order[i]] = v

            # 没有镜号、也没有画面内容 → 不是分镜行（备注、说明文字）
            if not rec["no"] and not rec["pos"]:
                continue
            # 「景别」不丢：并进画面提示词开头（大远景/特写对出图影响很大）
            pos = rec["pos"]
            if rec["shot_size"] and rec["shot_size"] not in pos:
                pos = ("%s，%s" % (rec["shot_size"], pos)).strip("，")

            rows.append([rec["no"], pos, cls._clean_line(rec["line"]), rec["sec"],
                         rec["cam"], rec["emo"], rec["who"]])

        # ⭐ 镜号统一重编号为 1..N：
        #    模型给的是 1-1-01 这类场景编号，下游按「第 N 行 = 第 N 镜」取值，
        #    两套编号对不上会让静转动/合成找不到产物。顺序本身是对的，
        #    所以直接按出现顺序重编号，不丢行。
        for i, r in enumerate(rows, 1):
            r[0] = str(i)
        return rows

    #: 旁挂元数据文件名（必须与 drama_desktop/storyboard.py 的 META_NAME 一致）
    NTS_META_NAME = "shots_meta.json"

    def _write_nts_meta(self, csv_path, rows):
        """把第 6/7 列（情绪 / 关键人物）写进 `shots_meta.json`。

        ⭐ 为什么走 meta 而不是加进 CSV：
           `storyboard.py` 里写明「分镜表的权威列顺序**不可改**」，
           取镜/配音/字幕/合成这些下游节点都按**位置**取列。
           往 CSV 加列 = 全线错位。meta 是旁挂的，加了不影响任何人。

        ⭐ 为什么是「读-改-写」而不是直接覆盖：
           桌面端在同一个文件里存着 gen_mode / status / ref_image / 版本等字段，
           直接覆盖会把用户的设置清空（这是本项目反复强调的「不可逆丢失」）。

        失败不抛异常：情绪/人物是**增强信息**，缺了不影响出片。
        """
        try:
            meta_path = Path(csv_path).with_name(self.NTS_META_NAME)
            meta = {}
            if meta_path.is_file():
                for enc in ("utf-8-sig", "utf-8"):
                    try:
                        with open(meta_path, "r", encoding=enc) as f:
                            d = json.load(f)
                        if isinstance(d, dict):
                            meta = d
                        break
                    except (UnicodeDecodeError, ValueError, OSError):
                        continue

            changed = 0
            for r in rows:
                sid = str(r[0] or "").strip()
                if not sid:
                    continue
                emo = self._split_emotion(r[5] if len(r) > 5 else "")
                ppl = self._split_people(r[6] if len(r) > 6 else "")
                if emo is None and not ppl:
                    continue
                slot = meta.get(sid)
                if not isinstance(slot, dict):
                    slot = {}
                if emo is not None:
                    slot["emotion"] = emo
                if ppl:
                    slot["people"] = ppl
                meta[sid] = slot
                changed += 1

            if not changed:
                return 0
            # 原子写（与桌面端 write_meta 同款：临时文件 + os.replace）
            tmp = "%s.tmp-%d" % (meta_path, os.getpid())
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False, indent=2)
            os.replace(tmp, meta_path)
            return changed
        except Exception:
            # 增强信息写失败不该让整集挂掉
            return 0

    #: 情绪强度的合法范围（1~5）。越界视为模型没按规矩填，宁缺勿滥。
    EMOTION_MIN, EMOTION_MAX = 1, 5

    @classmethod
    def _split_emotion(cls, v):
        """把模型给的「情绪」列转成 1~5 的整数；解析不出返回 None。

        模型可能写成 "4"、"4分"、"情绪4"、"★★★★" 等各种形态 ——
        宽容解析，但**只认 1~5**：超出范围的（比如它把情绪当成 0~100 打分）
        一律丢弃，否则情绪曲线会被一个 87 拉成一条直线。
        """
        s = str(v or "").strip()
        if not s:
            return None
        # 直接是数字
        m = re.search(r"\d+", s)
        if m:
            n = int(m.group(0))
            if cls.EMOTION_MIN <= n <= cls.EMOTION_MAX:
                return n
            return None
        # 星号 / 圆点表示的强度
        stars = s.count("★") + s.count("*") + s.count("●")
        if stars:
            return max(cls.EMOTION_MIN, min(cls.EMOTION_MAX, stars))
        # 中文描述兜底
        for kw, n in (("极", 5), ("很", 4), ("高", 4), ("中", 3), ("一般", 3),
                      ("低", 2), ("平", 1), ("无", 1)):
            if kw in s:
                return n
        return None

    @staticmethod
    def _split_people(v):
        """把「关键人物」列切成名字列表。

        模型可能用顿号 / 逗号 / 空格 / 斜杠分隔，都认；
        去掉「无」「空」「无人物」这类占位词。
        """
        s = str(v or "").strip()
        if not s:
            return []
        parts = re.split(r"[、,，;；/|]+|\s{1,}", s)
        out = []
        for p in parts:
            p = p.strip().strip("　.。")
            if not p or p in ("无", "空", "无人物", "none", "None", "-", "—"):
                continue
            if p not in out:
                out.append(p)
        return out

    @staticmethod
    def _parse_characters(text):
        """把「角色设定」多行文本解析成 {名字: 描述}。

        ── 为什么必须做这件事（实测根因）────────────────────────────
        分镜表第 7 列「关键人物」只记了**名字**，出图时 positive 只拼
        style + 画面提示词 + anchor，**完全没有角色外貌**。
        于是同一角色在第 1 镜和第 5 镜会被画成两个人 ——
        用户看到的就是「图和提示词对不上」「角色不一致」。
        修法：出图前按本镜人物名，把角色设定里的外观原样拼进 positive。

        支持的行格式（都很常见，全部兼容）：
            苏晚：30岁职业女性，浅色套裙，绾发
            苏晚: 30岁职业女性
            - 苏晚 —— 30岁职业女性
            【苏晚】30岁职业女性
        解析不了的行直接忽略（增强信息，不能因此报错）。
        """
        out = {}
        for raw in str(text or "").splitlines():
            line = raw.strip()
            if not line:
                continue
            # 去掉列表符号 / 书名号 / 方括号
            line = re.sub(r"^[-*·•\d]+[.、)）]?\s*", "", line).strip()
            line = line.strip("【】[]（）()")
            m = re.match(r"^([^：:—\-]{1,20})\s*[：:—\-]{1,2}\s*(.+)$", line)
            if not m:
                continue
            name = m.group(1).strip().strip("【】[]（）()")
            desc = m.group(2).strip()
            if not name or not desc or name in out:
                continue
            out[name] = desc
        return out

    def _who_appearance(self, row, cast):
        """本镜出现的人物 → 拼成一段外貌描述（给 positive 用）。

        ⚠️ 只取**本镜真的有**的人物：把全部角色都拼进去会污染画面
           （SDXL 会把所有描述都往一张图里塞，出现「不该有的人」）。
        """
        if not cast:
            return ""
        names = self._split_people(row.get("关键人物", ""))
        if not names:
            # 模型没填第 7 列时的兜底：画面提示词里出现了谁的名字就带上谁
            pos = str(row.get("画面提示词", ""))
            names = [n for n in cast if n and n in pos]
        bits = []
        for n in names:
            desc = cast.get(n)
            if desc:
                bits.append("%s（%s）" % (n, desc))
        return "；".join(bits)

    def run(self, script, drama_name, genre, custom_genre, style_preset, style, characters,
            platform, shots, root,
            base_url, model, api_key, temperature, max_tokens, mock,
            storyboard_mode="标准分镜", consistency_anchor="保持人物主体一致性",
            retry_token=""):

        genre = resolve_genre(genre, custom_genre)
        hint = genre_hint(genre)
        style = resolve_style(style_preset, style)
        key = self._key(api_key)
        raw = ""
        src = ""
        next_scene = (storyboard_mode or "").startswith("Next Scene")
        # 每镜台词上限：按「一集约 60 秒」反推（镜数越多，单镜台词越短，节奏越快）
        n_shots = int(shots) if str(shots).strip().lstrip("-").isdigit() else 0
        line_max = line_char_limit(n_shots)

        # ⚠️ 只有**明确勾了 mock** 才用示例分镜。
        #    原来写的是 `if mock or not key:` —— 没配 API Key 时也会静默
        #    用 6 行示例分镜覆盖真实分镜表，用户既看不到报错，也丢了已写好的
        #    分镜，还会拿着示例内容去跑云端出图（白花钱）。缺 Key 必须报错。
        if mock:
            raw = SAMPLE_STORYBOARD
            src = "模拟（勾了 mock）"
        elif not key:
            raise RuntimeError(
                "分镜生成失败：没有可用的 API Key。\n"
                "请在「大模型」节点里填 API Key，或设置环境变量 "
                "DRAMA_API_KEY / DEEPSEEK_API_KEY / ARK_API_KEY 之一。\n"
                "（不想调模型只想看流程，请勾选 mock 空跑。）"
            )
        else:
            url = (base_url or "").strip().rstrip("/")
            if not re.search(r"/v\d", url):
                url += "/v1"
            anchor = (consistency_anchor or "").strip()
            if next_scene:
                # NEXT_SCENE_PROTOCOL 末句「每条分镜以 Next Scene: 开头…连续文字」
                # 是给「单图延展」场景写的，与本链路「五列 CSV」输出契约冲突：
                # 若原样注入，大模型可能只输出单行文本，被 _parse 静默丢弃。
                # 故注入前剔除该句，并换成与五列格式自洽的说明。
                proto = "\n".join(
                    ln for ln in NEXT_SCENE_PROTOCOL.splitlines()
                    if not ln.startswith("【输出格式】"))
                rules = (
                    f"【镜头语言（只能从这里选一个）】{'、'.join(CAMERA_MOVE[1:])}\n"
                    f"【跨镜一致性】每一镜的画面提示词末尾都必须原样追加「{anchor or '保持人物主体一致性'}」；"
                    f"相邻镜头的人物发色、身形、服饰不得跳变，动作与表情必须是上一镜的自然推进，"
                    f"背景环境连续递进而不是突变。\n"
                    f"【输出格式】仍然严格按上面的五列竖线格式输出（镜号|画面提示词|台词|时长|运镜）；"
                    f"每镜画面提示词控制在 120–220 字，连续中文、无特殊符号；禁止只写景别+半个名字（如「近景，苏」）；每镜至少 40 字写清人物外貌与动作。\n"
                    f"{proto}\n"
                )
            else:
                rules = (
                    f"5. 时长 2.5–6.0 秒，按台词长度给；运镜只能填：推近／拉远／固定／横移。\n"
                )
            # ⭐ 一集目标时长（默认 60 秒）→ 每镜台词上限。
            #    成片里每镜时长 = 该镜配音音频长度，所以**台词字数**才是节奏杠杆。
            #    放在两个分支之后，两种模式都受控（否则改了镜数、台词照旧，成片会超时）。
            pace_rule = (
                f"【节奏控制】本集目标时长约 {int(EPISODE_TARGET_SEC)} 秒、共约 {n_shots or '若干'} 个镜头"
                f"（平均每镜约 {EPISODE_TARGET_SEC / n_shots:.1f} 秒）。"
                f"因此**每镜台词不超过 {line_max} 字**（含标点），"
                f"宁短勿长、能省则省；没有台词的镜头就留空。\n"
            ) if n_shots else (
                f"【节奏控制】本集目标时长约 {int(EPISODE_TARGET_SEC)} 秒，"
                f"台词务必精炼，每镜不超过 {line_max} 字。\n"
            )

            # 四轮沟通法 round1+2（文件可热更新：prompts/ 或 /root/xg-data/drama_prompts）
            _four_round = ""
            try:
                if _drama_prompts is not None:
                    _four_round = (_drama_prompts.zone1_four_round_rules() or "").strip()
            except Exception:
                _four_round = ""
            system = (
                f"你是短剧分镜师，为「{platform}」竖屏漫剧画分镜。\n"
                f"【题材】{genre}（镜头画面要紧扣这个题材的时代感与场景调性）\n"
                f"【画风】{style}\n"
                + (f"【题材画面倾向（拼进画面提示词）】{hint}\n" if hint else "")
                + f"{('【角色设定】' + characters) if characters and characters.strip() else ''}\n"
                f"【硬规矩】\n"
                f"1. 按**主要场景**设计分镜：同场连续对白/动作合并，禁止正文一行一镜；目标约 {int(shots)} 镜（软约束，≈ 主场景×镜头密度），按剧情顺序，不增删剧情。\n"
                f"2. 每镜输出一行，**七列**，用竖线分隔："
                f"镜号|画面提示词|台词|时长(秒)|运镜|情绪|关键人物\n"
                f"   · 第6列「情绪」= 这一镜的情绪强度，填 1~5 的整数"
                f"（1=平铺直叙，3=有起伏，5=全片最炸的点）。这是**节奏诊断**用的，务必认真填。\n"
                f"   · 第7列「关键人物」= 这一镜**画面里出现**的人物名，多个用顿号「、」隔开；"
                f"没有人物（纯空镜/景物）就留空。名字要和上面【角色设定】里的一致。\n"
                f"3. 画面提示词**必须用中文**写，只写画面：人物、动作、环境、光线、景别；"
                f"不要写字幕文字、不要写'特写'以外的抽象词。\n"
                f"   ⚠️ 不要输出英文。本工作流的出图环节会自己做中文→英文翻译，"
                f"中文原文才是「图与提示词对得上」的唯一依据。\n"
                f"   ⚠️ 凡本镜出现的人物，**必须**把他在【角色设定】里的外观特征"
                f"（年龄、脸型、发型发色、服饰、标志性配饰）写进画面提示词，"
                f"不要只写「一个男人」「一个女人」—— 否则出图时模型不知道画谁，"
                f"每镜都会变成不同的人（这是实测最常见的「图和提示词对不上」）。\n"
                f"4. 台词只保留该镜要说的原话，没有台词就留空；单镜台词不超过 {line_max} 字。\n"
                + rules
                + pace_rule
                + "7. 【情绪节奏】短剧靠情绪曲线留住观众，不要全程一个调子。\n"
                + "   · 开头 1~2 镜尽快给一个钩子（情绪 3~4）；\n"
                + "   · 中段允许有 1~2 个低点（情绪 1~2）做对比，但不要连续超过 3 镜；\n"
                + "   · 至少安排 1~2 个情绪 5 的爆点（反转 / 打脸 / 揭露），"
                + "通常放在中后段与结尾前；\n"
                + "   · 结尾留钩子（情绪 4），让观众想看下一集。\n"
                f"8. 不要任何解释、表头之外的文字、markdown 记号。只输出这些行。\n"
                f"9. ⚠️ 不要用 Markdown 表格（不要写 `|------|` 分隔行、不要写 `#` 标题、"
                f"不要写「分镜备注」）。**只输出纯文本行**，每行 7 段、用竖线分隔，"
                f"第一段就是镜号。示例：\n"
                f"   1|雨夜，旧花轿停在巷中，轿顶破漏，雨水滴落|雨声|3.0|固定|3|苏小满\n"
                f"   2|苏小满掀帘走下轿，红盖头攥在手里，嫁衣料子普通|无|3.0|推近|3|苏小满\n"
                f"10. 镜号必须是从 1 开始的连续整数（1、2、3…），"
                f"**不要**写成 `1-1-01` 这种带场景前缀的编号。\n"
                f"11. 第 2 段「画面提示词」只写**能画出来的东西**："
                f"谁、在哪、做什么、什么景别、什么光线。"
                f"不要把台词、音效、「特写」以外的抽象评价写进去。"
                f"景别（大远景/全景/中景/近景/特写）必须写在最前面。"
            )
            if _four_round:
                system = system + "\n\n" + _four_round
            user = f"【剧本】\n{script}"
            payload = {
                "model": model,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}],
                "temperature": float(temperature),
                "max_tokens": int(max_tokens),
                "stream": False,
            }
            content, err, retries = post_chat(url + "/chat/completions", payload, key)
            if err:
                return "", "", f"❌ 拆镜失败：{err}"
            raw = content
            src = f"{model} 实调" + (f"（重试 {retries} 次后成功）" if retries else "")

        rows = self._parse(raw)
        if not rows:
            return raw, "", "❌ 模型没按格式回话，没解析出一行分镜"

        book = sanitize(drama_name) or "未命名"
        folder = Path(root) / book
        folder.mkdir(parents=True, exist_ok=True)
        csv_path = folder / "分镜表.csv"
        # ⭐ 覆盖前先留一份带时间戳的备份。
        #    这里是**整表覆盖写**，而用户很可能已经在分镜工作台里手改过提示词/
        #    台词/运镜 —— 没有备份就是不可逆丢失。桌面端的 `save_shots` 一直是
        #    「先备份再写」（生成 `分镜表.csv.bak-YYYYmmdd-HHMMSS`），这里保持一致。
        if csv_path.exists():
            try:
                shutil.copy2(csv_path, csv_path.with_name(
                    "分镜表.csv.bak-" + time.strftime("%Y%m%d-%H%M%S")))
            except OSError:
                pass                      # 备份失败不该挡住主流程
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            # ⚠️ CSV 恒为 5 列（storyboard.COLUMNS 是权威列，下游按列名取值）。
            #    情绪/人物走 shots_meta.json，绝不塞进 CSV —— 否则取镜/配音/字幕/合成
            #    这些按位置取值的下游节点会全部错位。
            w.writerow(["镜号", "画面提示词", "台词", "时长", "运镜"])
            w.writerows([r[:5] for r in rows])

        # ⭐ 把第 6/7 列（情绪 / 关键人物）写进旁挂元数据。
        #    与桌面端的 shots_meta.json 共用同一个文件、同一套 sid（镜号）。
        self._write_nts_meta(csv_path, rows)

        text = "\n".join("|".join(r[:5]) for r in rows)

        def _est_row(r):
            # 时长列能解析就用它，否则按台词估；两者都不能让节点崩（safe_float 不抛异常）
            d = safe_float(r[3] if len(r) > 3 else "", None)
            return d if d is not None else estimate_seconds(r[2] if len(r) > 2 else "")

        info = (f"✅ 分镜表已出：{csv_path}\n"
                f"题材：{genre}" + (f"（画面倾向：{hint}）" if hint else "（自定义题材，未套画面倾向）") + "\n"
                f"分镜模式：{storyboard_mode}"
                + (f"｜一致性锚点：{consistency_anchor}" if next_scene and (consistency_anchor or '').strip() else "") + "\n"
                f"来源：{src}｜镜头数：{len(rows)}｜"
                f"总时长估：{sum(_est_row(r) for r in rows):.1f}s")

        # ── 成本护栏（P0-1）：分镜表是整条流水线的起点，这里把「下游会花钱」
        #    一次性说清楚（而不是等用户点到出图才发现）。
        #    ⚠️ 本节点拿不到 /object_info（那是 ComfyUI 运行时的事），所以这里
        #    只说「哪些类别会花钱」这个**静态事实**，不假装知道具体节点。──
        info += ("\n" + ("─" * 34) + "\n"
                 "💸 下游有云端计费环节（出图 / 生视频 / 图像编辑）。\n"
                 "   本节点不花钱；从「区二 · 逐镜出图」开始会调用云端 API。\n"
                 "   ⚠️ 未选中的引擎不会被校验 ⇒ 参数越界也拦不住，会直接消耗额度。\n"
                 "   建议在桌面上点执行前看一次成本提示（会列出本次会跑的计费引擎）。")
        return text, str(csv_path), info


# ────────────────────────────────────────────────
# 02 取镜
# ────────────────────────────────────────────────

class DramaStoryboardLoad:
    """漫剧·02 取镜：按镜号从分镜表取提示词、台词、时长、运镜，并拼画风与负面词。"""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "csv_path": ("STRING", {"default": ""}),
                "index": ("INT", {"default": 1, "min": 1, "max": 9999, "step": 1}),
                # ★ 画风下拉：选预设即用预设；选「✎ 自定义」则用下面的 style 文本框
                "style_preset": (STYLE_PRESET_CHOICES, {
                    "default": STYLE_PRESET_CHOICES[0],
                    "tooltip": "选一个画风预设。选「✎ 自定义」时用下方 style 文本框手写。",
                }),
                "style": ("STRING", {"default": DEFAULT_STYLE, "multiline": True,
                                     "tooltip": "选「✎ 自定义」画风时用这里；"
                                                "选了预设则以预设为准（此框被忽略）"}),
                "negative": ("STRING", {"default": DEFAULT_NEGATIVE, "multiline": True}),
                "shots_dir": ("STRING", {"default": ""}),
                "lora": ("STRING", {"default": ""}),
            },
            "optional": {
                "index_offset": ("INT", {"default": 0, "min": 0, "max": 9999, "step": 1}),
                "ref_image": ("IMAGE", {
                    "tooltip": "★ 定妆照/角色参考图，会原样透传给下游出图节点做跨镜角色一致性锚定",
                }),
                "ref_scene": ("IMAGE", {
                    "tooltip": "★ 场景图参考（本镜的环境/空间基调），会原样透传给下游，"
                               "与定妆照一起锁「人物 + 场景」两个维度",
                }),
                "consistency_anchor": ("STRING", {
                    "default": "保持人物主体一致性",
                    "tooltip": "拼到 positive 末尾，用于锁定角色；留空则不拼",
                }),
                "characters": ("STRING", {
                    "default": "",
                    "multiline": True,
                    "tooltip": "★ 角色设定（与「剧本→分镜表」同一个框）：每行「名字：外观」。"
                               "桌面端会自动填入。本镜出现的人物，其外观会被拼进 positive，"
                               "否则出图模型不知道「苏晚」长什么样 —— 每镜都会变成不同的人。",
                }),
                "camera_override": ("STRING", {
                    "default": "",
                    "tooltip": "填了就覆盖分镜表里的运镜列（可接「漫剧·05 运镜选择」的输出）",
                }),
                "cache_bust": ("STRING", {
                    "default": "",
                    "tooltip": "缓存令牌：改了分镜表内容后，桌面端把「本镜指纹」写进这里，"
                               "强制这一镜重跑（留空则完全保持原行为）",
                }),
                "pos_en": ("STRING", {
                    "default": "",
                    "tooltip": "★ 本镜画面提示词的**英文版**（桌面端自动翻译后填入）。"
                               "留空 = 用分镜表里的原文。"
                               "本地 SD1.5/SDXL 的 CLIP 只认英文，中文会被切成字节碎片，"
                               "所以走本地出图时必须填这一项，否则画面和提示词对不上。",
                }),
                "ref_pick": ("STRING", {
                    "default": "",
                    "tooltip": "逐镜**定妆照**（支持多张！一个场景多个人物时，把每个角色的"
                               "定妆照都列上）：如「3=陆砚舟.png|苏晚.png|管家.png」。"
                               "同一镜多张用 `|` 分隔；多镜之间用分号隔开。"
                               "多张会堆成一个 batch 一起送给出图引擎（Gemini 最多 14 张）。"
                               "留空 = 用工作流里 LoadImage 的全局定妆照（原行为）",
                }),
                "ref_pick_scene": ("STRING", {
                    "default": "",
                    "tooltip": "逐镜**场景图**：按镜号选场景素材目录里的图，如 "
                               "「3=雨夜街道.png」。多镜用分号隔开。"
                               "留空 = 用工作流里 LoadImage 的全局场景图（原行为）",
                }),
                "ref_pick_video": ("STRING", {
                    "default": "",
                    "tooltip": "逐镜**参考视频**（动作/运镜/风格参考）：按镜号指定，如 "
                               "「3=参考_打斗.mp4」。多镜用分号隔开。"
                               "留空 = 用工作流里 LoadVideo 的全局参考视频。"
                               "只有「参考生视频」引擎组会用到它。",
                }),
                "ref_video": ("VIDEO", {
                    "tooltip": "★ 参考视频（全局兜底）：本镜没单独指定 ref_pick_video 时用它。"
                               "只有「参考生视频」引擎组会用到它。",
                }),
            },
        }

    RETURN_TYPES = ("STRING", "STRING", "STRING", "FLOAT", "STRING", "STRING", "STRING",
                    "IMAGE", "IMAGE", "VIDEO", "IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("positive", "negative", "line", "seconds", "camera",
                    "filename_prefix", "info", "ref_image", "ref_scene", "ref_video",
                    "shot_image", "clips_prefix", "refvid_prefix")
    FUNCTION = "load"
    CATEGORY = "小秘/漫剧"

    @staticmethod
    def _parse_ref_pick(spec):
        """解析逐镜参考素材映射：'1=a.png; 3=b.png|c.png' → {1: ['a.png'], 3: ['b.png','c.png']}。

        宽容写法：分号/换行/逗号分隔都认；`=` 或 `:` 作键值分隔。
        ⭐ 值支持**多个文件名**（用 `|` 分隔）—— 一个场景多个人物时，
        把每个角色的定妆照都列上，会一起送给出图引擎。
        解析不出的条目直接跳过（宁可用全局图，也不要因为一个错字让整集挂掉）。

        ⚠️ 返回值恒为 **list[str]**（即使只有一个），调用方按列表处理。
        """
        out = {}
        for part in re.split(r"[;\n,，、；]+", str(spec or "")):
            part = part.strip()
            if not part:
                continue
            m = re.match(r"^(\d+)\s*[=:：]\s*(.+)$", part)
            if not m:
                continue
            try:
                shot = int(m.group(1))
            except ValueError:
                continue
            names = [n.strip().strip('"').strip("'")
                     for n in re.split(r"[|｜]+", m.group(2))]
            names = [n for n in names if n]
            if shot > 0 and names:
                out[shot] = names
        return out

    @staticmethod
    def _resolve_ref_file(name, csv_path, shots_dir, kind="character"):
        """把参考图名解析成**绝对路径**。找不到返回 ""。

        查找顺序（就近优先，与「产物在剧集目录里」的既有约定一致）：
            ① 剧集目录/refs/<kind>/  —— kind=character（定妆照）/ scene（场景图）/ video（参考视频）
            ② 剧集目录/refs/         —— 兼容早期「所有参考图平铺在 refs/」的写法
            ③ 剧集目录/              —— 直接放剧集根下
            ④ shots_dir/             —— 出图目录
            ⑤ 原样当绝对路径试一次

        ⚠️ ② 必须保留：老剧集的 ref_image 就存在 refs/ 根下，
        少这一条会让历史数据突然「找不到参考图」。
        """
        name = (name or "").strip()
        if not name:
            return ""
        if os.path.isabs(name) and os.path.isfile(name):
            return name
        base = Path(csv_path).parent if csv_path else None
        cands = []
        if base is not None:
            cands.append(base / "refs" / kind / name)
            cands.append(base / "refs" / name)
            cands.append(base / name)
        if shots_dir:
            cands.append(Path(shots_dir) / name)
        for c in cands:
            try:
                if os.path.isfile(str(c)):
                    return str(c)
            except OSError:
                continue
        return ""

    @classmethod
    def _load_image_tensor(cls, path):
        """读图 → IMAGE 张量（ComfyUI 约定 [B,H,W,C] **torch.Tensor** float 0..1）。

        ⚠️ 这里**必须自己读**：ComfyUI 的 LoadImage 只从它自己的 input 目录取图，
        而本项目的参考素材放在剧集目录（用户自己挑的路径），不在 input 里。
        读失败返回 None，由调用方决定回退 —— 不让缺一张参考图毁掉整集。

        ⭐ 必须返回 **torch.Tensor**（不是 numpy！）。实测踩到：
        多张定妆照堆 batch 后送进 Kling Omni，报
        `'numpy.ndarray' object has no attribute 'cpu'` —— 云端节点直接调
        `tensor.cpu()`。单张时某些节点容忍 numpy（会隐式转换），所以这个坑
        只在「一个场景多个人物」时暴露。
        """
        try:
            import numpy as np
            from PIL import Image, ImageOps
            with Image.open(path) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                arr = np.asarray(im).astype(np.float32) / 255.0
            t = cls._to_tensor(arr)
            return None if t is None else t[None, ...]      # [1,H,W,C]
        except Exception:
            return None

    @staticmethod
    def _to_tensor(arr):
        """numpy [H,W,C] → torch.Tensor；torch 不可用时退回 numpy（保持可用）。

        ComfyUI 运行环境一定有 torch，这里只是让「脱离 ComfyUI 的纯单元测试」
        也能跑（此时没有 torch，返回 numpy，单张场景仍可工作）。
        """
        try:
            import torch
            return torch.from_numpy(arr)
        except Exception:
            return arr

    def _pick_ref(self, ref_pick, idx, csv_path, shots_dir, kind="character"):
        """本镜该用哪张参考图。返回 (tensor|None, 说明)。

        ⭐ 支持**一张或多张**：`ref_pick` 里同一镜可以写多个文件名（用 `|` 分隔），
        如「3=陆砚舟.png|苏晚.png」—— 多张会堆成一个 batch tensor（[N,H,W,C]）。
        Gemini 的 create_image_parts 会自动把 batch 展开成多张参考图
        （源码 `get_number_of_images` 取 shape[0]，上限 14 张），
        所以「一个场景多个人物」只要把每个角色的定妆照都列上即可。

        kind: character=定妆照 / scene=场景图 —— 只影响查找子目录与提示文案。
        """
        m = self._parse_ref_pick(ref_pick)
        if not m or idx not in m:
            return None, ""
        names = [n for n in m[idx] if n]
        if not names:
            return None, ""
        label = "场景图" if kind == "scene" else "定妆照"
        tensors = []
        got, miss = [], []
        for name in names:
            path = self._resolve_ref_file(name, csv_path, shots_dir, kind=kind)
            if not path:
                miss.append(name)
                continue
            t = self._load_image_tensor(path)
            if t is None:
                miss.append(name)
                continue
            tensors.append(t)
            got.append(name)
        if not tensors:
            return None, (f"⚠ 第{idx}镜的{label}「{'|'.join(names)}」找不到"
                          f"（试过 refs/{kind}/ 与剧集目录）")
        # 多张 → 沿 batch 维堆叠（各自已是 [1,H,W,C]）
        # ⭐ 优先用 torch.cat：下游云端节点会直接调 `.cpu()`，numpy 会炸。
        try:
            import torch
            if all(isinstance(t, torch.Tensor) for t in tensors):
                stacked = torch.cat(tensors, dim=0) if len(tensors) > 1 else tensors[0]
            else:
                raise TypeError("not all torch")
        except Exception:
            try:
                import numpy as np
                stacked = np.concatenate(tensors, axis=0) if len(tensors) > 1 else tensors[0]
            except Exception:
                stacked = tensors[0]
        desc = f"{label}（{len(got)}张）：{'、'.join(got)}"
        if miss:
            desc += f"　⚠ 另有 {len(miss)} 张取不到：{'、'.join(miss)}"
        return stacked, desc

    def _pick_ref_video(self, ref_pick_video, idx, csv_path, shots_dir):
        """本镜该用哪个参考视频。返回 (video|None, 说明)。

        与参考图同理，但产出的是 ComfyUI 的 VIDEO 对象。
        ⚠️ 必须**自己读文件**：ComfyUI 的 LoadVideo 只从它自己的 input 目录取，
        而我们的素材在剧集目录（用户自己挑的路径）。
        """
        m = self._parse_ref_pick(ref_pick_video)
        if not m or idx not in m:
            return None, ""
        name = m[idx][0] if m[idx] else ""
        if not name:
            return None, ""
        path = self._resolve_ref_file(name, csv_path, shots_dir, kind="video")
        if not path:
            return None, f"⚠ 第{idx}镜的参考视频「{name}」找不到（试过 refs/video/ 与剧集目录）"
        v = self._load_video_obj(path)
        if v is None:
            return None, f"⚠ 第{idx}镜的参考视频「{name}」读不出（装了 PyAV 吗）"
        return v, f"参考视频：{name}"

    @staticmethod
    def _load_video_obj(path):
        """读视频文件 → ComfyUI 的 VIDEO 对象。读失败返回 None。

        走官方 `VideoFromFile`（`comfy_api.latest`），与 LoadVideo 节点同一实现，
        这样下游任何吃 VIDEO 的节点都认。
        """
        try:
            from comfy_api.latest import InputImpl
            return InputImpl.VideoFromFile(path)
        except Exception:
            return None

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        """⭐ 只认 `cache_bust`（本镜内容指纹），实现「单镜重生成」。

        ── 为什么必须有它（实测 ComfyUI 0.30.2 源码结论）──────────────
        ComfyUI 的缓存签名 = class_type + IS_CHANGED 返回值 + **节点自己的输入**
        （`comfy_execution/caching.py:116` `get_immediate_node_signature`）。
        连线的输入只贡献「祖先签名」，**不含被连节点输出的内容**。

        于是有个致命后果：`csv_path` 是连线、内容变了但路径没变时，
        本节点的输入签名不变 ⇒ ComfyUI 判定「缓存命中」⇒ **根本不重跑**。
        用户改了第 3 镜的提示词、点「重生成本镜」，画面纹丝不动。

        ── 解法 ────────────────────────────────────────────────────
        桌面端在「单镜重跑」时，把该镜的行指纹写进 `cache_bust`（字面量输入）。
        它一变 ⇒ 本节点签名变 ⇒ 该镜**及其下游子树**全部重跑；
        其余镜的 `cache_bust` 没变 ⇒ 保持缓存，**不重跑、不花钱**。

        ⚠️ 注意 `IS_CHANGED` 被调用时 `execution_list=None`，**连线输入是 None**
        （`execution.py:91` 传的 `get_input_data(..., None)`），所以这里
        **读不到 csv_path**，不能按 CSV 内容算指纹 —— 只能认 cache_bust。

        `ref_pick` / `ref_pick_scene` / `ref_pick_video` 也一并参与：
        换了定妆照、场景图或参考视频必须让本镜重算，
        否则「换了参考图但画面没变」——又是一个静默失效。
        """
        return "%s|%s|%s|%s" % (kwargs.get("cache_bust") or "",
                                kwargs.get("ref_pick") or "",
                                kwargs.get("ref_pick_scene") or "",
                                kwargs.get("ref_pick_video") or "")

    def load(self, csv_path, index, style_preset, style, negative, shots_dir, lora, index_offset=0,
             ref_image=None, ref_scene=None, consistency_anchor="", camera_override="",
             cache_bust="", pos_en="", ref_pick="", ref_pick_scene="", ref_pick_video="",
             ref_video=None, characters=""):
        style = resolve_style(style_preset, style)
        rows = read_storyboard(csv_path)
        # ⚠️⚠️ 提前返回**必须补齐 13 个值**（与 RETURN_TYPES 严格等长）。
        #    ── 实测踩到（ComfyUI 0.39.1，别再删）──────────────────────
        #    这里原来只 return 10 个值，旧版 ComfyUI（0.30.x）不校验也能跑；
        #    新版在 `execution_list.cache_update()` 里会按
        #    `value.outputs[from_socket]` 逐个取，取到 index 10/11/12 时
        #    直接抛 `IndexError: list index out of range` —— 而且 traceback
        #    指向 ComfyUI 自己的 graph.py，**完全看不出是节点返回值少了**。
        #    表现：静转动/出图一跑就失败，错误信息毫无线索。
        #    → 三条「无图」出口都要把 clips_prefix / refvid_prefix 补成 ""。
        if not rows:
            return ("", negative, "", 3.0, "推近", f"shot_{index:03d}",
                    "❌ 分镜表读不到或为空", ref_image, ref_scene, ref_video,
                    None, "", "")

        idx = int(index) + int(index_offset)
        if idx > len(rows):
            return ("", negative, "", 3.0, "推近", f"shot_{idx:03d}",
                    f"⚠ 已超出：分镜表共 {len(rows)} 镜，当前要第 {idx} 镜",
                    ref_image, ref_scene, ref_video, None, "", "")

        row = rows[idx - 1]
        pos = row.get("画面提示词", "").strip()
        # ⭐ 英文版优先：本地 SD 的 CLIP 只认英文（中文会被切成字节碎片），
        #    桌面端翻译好放在 pos_en 里。留空则完全保持原行为。
        pos_use = (pos_en or "").strip() or pos
        anchor = (consistency_anchor or "").strip()
        # ⚠️ 一致性锚点默认是中文「保持人物主体一致性」，对 CLIP 同样是字节碎片。
        #    只有在**没有英文版**（pos_en 为空，说明走的是云端厂商原生中文）
        #    时才保留中文锚点；本地/远端 SD 路径上一律换成英文等价串。
        if (pos_en or "").strip():
            anchor = "consistent character appearance, same face and outfit"
        # P0-4：激活角色外观注入 positive（原 _who_appearance 接到取镜 load）
        who = ""
        try:
            cast = DramaScriptToStoryboard._parse_characters(characters)
            if cast:
                names = DramaScriptToStoryboard._split_people(row.get("关键人物", ""))
                if not names:
                    names = DramaScriptToStoryboard._split_people(
                        "、".join(row.get("people") or []))
                if not names:
                    names = [n for n in cast if n and n in pos]
                bits_who = []
                for n in names:
                    desc = cast.get(n)
                    if desc:
                        bits_who.append("%s（%s）" % (n, desc))
                who = "；".join(bits_who)
        except Exception:
            who = ""
        # SD（有 pos_en）时主体在前；云端中文路径仍画风在前（厂商更吃风格前缀）。
        if (pos_en or "").strip():
            bits = [b for b in (pos_use, who, style.strip(), anchor, lora.strip()) if b]
        else:
            bits = [b for b in (style.strip(), pos_use, who, anchor, lora.strip()) if b]
        positive = ", ".join(bits)
        line = row.get("台词", "").strip()
        camera = (camera_override or "").strip() or (row.get("运镜") or "推近").strip() or "推近"
        try:
            secs = float(str(row.get("时长", "") or 4).replace("s", "").replace("秒", ""))
        except ValueError:
            secs = 4.0

        # ⭐ 逐镜参考图（角色一致性的关键）：指定了就用本镜自己的参考图，
        #    否则原样透传上游接进来的全局参考图 —— 不指定时行为与以前完全一致。
        #    定妆照（character）与场景图（scene）两路各自独立，互不影响。
        ref_note = ""
        picked, pick_note = self._pick_ref(ref_pick, idx, csv_path, shots_dir, kind="character")
        if picked is not None:
            ref_image = picked
            ref_note = pick_note
        elif pick_note:
            # 指定了但取不到：不静默降级 —— 把原因带回 info，让用户看见
            ref_note = pick_note

        scene_note = ""
        scene_picked, scene_pick_note = self._pick_ref(
            ref_pick_scene, idx, csv_path, shots_dir, kind="scene")
        if scene_picked is not None:
            ref_scene = scene_picked
            scene_note = scene_pick_note
        elif scene_pick_note:
            scene_note = scene_pick_note

        # P0-E：空镜/道具建立镜头强化（本地提示词；非 A-stack IPA 硬约束）
        try:
            _people_col = str(row.get("关键人物", "") or "")
            _people_list = row.get("people") or []
            _has_people = bool(str(_people_col).strip()) or bool(_people_list)
            # 通用：用本集 cast 名 + 泛化身份词，禁止绑死某一剧角色名
            if not _has_people:
                _name_pool = []
                try:
                    _cast2 = DramaScriptToStoryboard._parse_characters(characters)
                    _name_pool.extend(list(_cast2.keys()))
                except Exception:
                    pass
                _name_pool.extend([
                    "新娘", "新郎", "姑娘", "公子", "书生", "小姐", "夫人",
                    "大爷", "阿姨", "媒人", "丫鬟", "将军", "皇帝", "王后",
                ])
                for _n in _name_pool:
                    if _n and _n in pos:
                        _has_people = True
                        break
            _boost_bits = []
            if not _has_people:
                _boost_bits.append(
                    "establishing shot, environment and key props dominate, "
                    "absolutely no people, no faces, no portrait subject"
                )
                if any(k in pos for k in ("花轿", "旧花轿", "轿帘", "轿顶")):
                    _boost_bits.append(
                        "(main subject: traditional Chinese bridal palanquin huajiao "
                        "with red curtains:1.4), hero prop in midground"
                    )
                if any(k in pos for k in ("灯笼", "青砖", "后巷", "小门")):
                    _boost_bits.append(
                        "grey-brick alley, paper lantern light, courtyard side gate"
                    )
            if ref_scene is not None:
                _boost_bits.append(
                    "match the scene reference plate for layout and architecture; "
                    "keep prompt hero props correctly shaped and visible"
                )
            if _boost_bits:
                positive = positive + ", " + ", ".join(_boost_bits)
                scene_note = (scene_note + "｜" if scene_note else "") + "P0-E空镜/场景强化已注入"
            # 人物+动作：有人物镜且正向词过短/缺姿态时补英文标签（对齐桌面 force-align）
            if _has_people:
                _pl = (positive or "").lower()
                _pa_bits = []
                if not any(k in _pl for k in (
                        "character", "person", "woman", "man", "girl", "boy",
                        "bride", "groom", "auntie", "人物", "新娘", "媒婆", "书生")):
                    _pa_bits.append("clear character subject")
                if not any(k in _pl for k in (
                        "stand", "sit", "walk", "hold", "look", "pose", "action",
                        "kneel", "bow", "gesture", "站", "坐", "走", "看", "握", "动作")):
                    _pa_bits.append("clear action pose")
                if _pa_bits:
                    positive = positive + ", " + ", ".join(_pa_bits)
                    scene_note = (scene_note + "｜" if scene_note else "") + "PA人物动作已注入"
        except Exception:
            pass

        # ⭐ 逐镜参考视频（「参考生视频」引擎组用）：指定了就用本镜的，
        #    否则原样透传上游接进来的全局参考视频 —— 不指定时行为完全不变。
        video_note = ""
        video_picked, video_pick_note = self._pick_ref_video(
            ref_pick_video, idx, csv_path, shots_dir)
        if video_picked is not None:
            ref_video = video_picked
            video_note = video_pick_note
        elif video_pick_note:
            video_note = video_pick_note

        folder = shots_dir.strip() or str(Path(csv_path).parent / "shots")
        prefix = str(Path(folder) / f"镜{shot_no(row, idx):03d}")
        note = ""
        # ComfyUI 的 SaveImage 不许写到 output 目录之外：
        # 若出图目录就在它家 output 里，就自动改成相对前缀。
        try:
            import folder_paths  # ComfyUI 运行时才在
            out_root = Path(folder_paths.get_output_directory()).resolve()
            here = Path(folder).resolve()
            if here.is_relative_to(out_root):
                prefix = str(here.relative_to(out_root) / f"镜{shot_no(row, idx):03d}")
                note = "（已自动转成相对前缀，好让 SaveImage 认）"
            else:
                note = ("（注意：这版 ComfyUI 只许写到它家 output 目录里，"
                        "请把出图目录设成 {ComfyUI}/output/… 之下）")
        except Exception:
            note = "（不在 ComfyUI 里跑，前缀按原样给；存图节点会挑得出）"
        # 定妆照可能有多张（多人物），info 里报「已接 N 张」
        try:
            n_char = int(ref_image.shape[0]) if ref_image is not None else 0
        except Exception:
            n_char = 1 if ref_image is not None else 0
        char_state = ("已接 %d 张" % n_char) if n_char > 1 else ("已接" if n_char else "未接")
        video_state = "已接" if ref_video is not None else "未接"
        info = (f"第 {idx}/{len(rows)} 镜｜镜号 {row.get('镜号')}｜{camera}｜{secs}s\n"
                f"台词：{line or '（本镜无台词）'}\n"
                + (f"一致性锚点：{anchor}｜定妆照：{char_state}"
                   f"｜场景图：{'已接' if ref_scene is not None else '未接'}"
                   f"｜参考视频：{video_state}\n"
                   if (anchor or ref_image is not None or ref_scene is not None
                       or ref_video is not None) else "")
                + (ref_note + "\n" if ref_note else "")
                + (scene_note + "\n" if scene_note else "")
                + (video_note + "\n" if video_note else "")
                + f"存图前缀：{prefix}{note}")
        # ── 成本护栏（P0-1）：本节点产出的 positive 会直接喂给出图/生视频引擎。
        #    提醒一次「这一镜会走云端」——特别是**未选中分支不被校验**这个坑。──
        info += ("\n💸 本镜的正向提示词会送进下游引擎；若用的是云端厂商（非本地 SD/LTX），"
                 "这一镜就会计费一次。")
        # ⭐ 本镜「已经出好的图」—— 给 i2v 当首帧用。
        #    为什么需要：i2v 原来把「首帧」接在出图链路上，于是每做一镜视频
        #    都要**重新跑一次云端出图**（Krea/Gemini…），明明区二已经出过图了。
        #    用户看到的现象就是「只想生成视频，却又被收一次出图的钱」。
        #    这里直接把 shots/ 里已有的 镜NNN 读回来，供下游当首帧。
        #    ⚠ 找不到就返回 None：下游会退回原链路（而不是崩掉），
        #      这样「还没出图就直接做视频」的老用法仍然可用。
        shot_img = None
        try:
            _sf = shot_image_for(folder, idx)
            if _sf:
                shot_img = self._load_image_tensor(_sf)
        except Exception:
            shot_img = None
        if shot_img is not None:
            info += "\n首帧：已复用本镜出图 %s" % os.path.basename(_sf)
        else:
            info += "\n首帧：本镜还没有出图（shots/ 里没找到 镜%03d）" % idx

        # ⭐ 视频落盘前缀（clips/ 与 refvid/）。
        #    为什么不复用上面的 `prefix`：那个是**出图**前缀（…/shots/镜NNN）。
        #    把视频接到它上面会把 .mp4 存进 shots/ 目录，合成节点按
        #    `*NNN*` 扫图时会把视频也当成「图片」候选（扩展名虽不符，
        #    但目录脏了、用户也找不到片段）。所以按目录名各给一条。
        #    这样剧名一换，视频路径也自动跟随，不需要在工作流里写死。
        ep_dir = str(Path(csv_path).parent) if csv_path else str(Path(folder).parent)
        _shot_no = shot_no(row, idx)
        clips_prefix = str(Path(ep_dir) / "clips" / f"镜{_shot_no:03d}")
        refvid_prefix = str(Path(ep_dir) / "refvid" / f"镜{_shot_no:03d}")
        try:
            import folder_paths
            _root = Path(folder_paths.get_output_directory()).resolve()
            for _name in ("clips_prefix", "refvid_prefix"):
                _p = Path(clips_prefix if _name == "clips_prefix" else refvid_prefix)
                if _p.resolve().is_relative_to(_root):
                    # ⚠️ 只做「绝对 → 相对」，**不要再拼一次镜号**：
                    #    这里曾经写成 relative_to(_root) / f"镜..."，结果变成
                    #    clips\镜001\镜001（实测）。镜号已经在上面拼过了。
                    _rel = str(_p.resolve().relative_to(_root))
                    if _name == "clips_prefix":
                        clips_prefix = _rel
                    else:
                        refvid_prefix = _rel
        except Exception:
            pass

        return (positive, negative, line, secs, camera, prefix, info,
                ref_image, ref_scene, ref_video, shot_img,
                clips_prefix, refvid_prefix)


# ────────────────────────────────────────────────
# 配音
# ────────────────────────────────────────────────

def _sapi(text, out_wav, rate, voice_name):
    # ⚠ 安全：以下三个值都会拼进 PowerShell 的单引号字符串里，
    #   必须按 PowerShell 规则把 ' 转义成 ''（否则路径里一个 ' 就能越出字符串、
    #   把后面的内容当语句执行 —— 这是命令注入）。
    def _q(v):
        return str(v).replace("'", "''")

    names = _q(voice_name.split(":")[-1])
    ps = (
        "Add-Type -AssemblyName System.Speech;"
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        f"$s.Rate=[math]::Max(-10,[math]::Min(10,[int]({int(rate)}/10)));"
        "try{$v=$s.GetInstalledVoices()|Where-Object{$_.VoiceInfo.Name -like '*"
        + names + "*'}|Select-Object -First 1;"
        "if($v){$s.SelectVoice($v.VoiceInfo.Name)}}catch{};"
        f"$s.SetOutputToWaveFile('{_q(out_wav)}');"
        f"$s.Speak('{_q(text)}');"
        "$s.Dispose();"
    )
    return run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=180)


def _edge(text, out_mp3, voice_id, rate):
    try:
        import asyncio
        import edge_tts
    except Exception as e:
        return False, f"没装 edge-tts（pip install edge-tts）：{e}"

    async def go():
        c = edge_tts.Communicate(text, voice_id, rate=f"{int(rate):+d}%")
        await c.save(out_mp3)

    async def go_guarded():
        # ⚠ 必须加超时：edge-tts 走 websocket 长连接，服务端不响应（网络抖动、
        #   被墙、限流）时 asyncio.run(go()) 会永久挂住，把整个 ComfyUI 队列堵死 ——
        #   用户看到的现象是「点了执行，进度条永远不动」。asyncio.run 本身没有超时。
        return await asyncio.wait_for(go(), timeout=EDGE_TIMEOUT)

    try:
        asyncio.run(go_guarded())
        return True, "edge-tts 出音"
    except (asyncio.TimeoutError, TimeoutError):
        # py3.11+ 里 asyncio.TimeoutError 就是内置 TimeoutError，两个都写上以兼容旧版
        return False, (f"edge-tts 超时（>{EDGE_TIMEOUT}s，网络不通或被限流）；"
                       f"可改用「系统SAPI（离线）」后端")
    except Exception as e:
        return False, f"edge-tts 出错：{type(e).__name__}：{e}"


def _remove_quiet(path):
    """删掉可能只写了一半的输出文件。

    配音失败（尤其超时中断）会在磁盘留下残缺的 .mp3/.wav；而 voice_path_for() 只判断
    「文件在不在」，于是下次 only_missing=True 会把这个坏文件当成「已配」直接跳过 ——
    坏文件就此被固化。所以失败时必须清掉。
    清理本身不该让主流程报错，故静默。
    """
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def _cloud_tts(text, out_path, base_url, api_key, model, voice, rate, timeout=None):
    """云端 TTS（OpenAI 兼容的 POST /audio/speech）。返回 (ok, 说明)。

    为什么选 OpenAI 兼容协议而不是逐家适配：主流聚合/自建服务（以及 Azure
    OpenAI、硅基流动、各类中转）都实现同一套 /audio/speech，填 base_url 即可切。
    逐家适配会把这个节点变成一个厂商名单维护器 —— 本项目的既有教训是
    「名单写死 = 下次工作流一变就静默失效」。

    ⚠️ 必须带超时：云端排队时可能长时间不响应，没有超时会把 ComfyUI 队列堵死
    （与 edge-tts 踩过的坑完全相同）。
    """
    base = (base_url or "").strip().rstrip("/")
    key = (api_key or "").strip()
    if not base or not key:
        return False, "未配置云端配音（需要 base_url 与 api_key）"

    url = base + "/audio/speech"
    payload = {
        "model": (model or "tts-1").strip(),
        "input": text,
        "voice": (voice or "alloy").strip(),
        "response_format": "mp3",
    }
    # rate 是 SAPI/edge 的 -50..50 百分比；OpenAI 协议用 0.25~4.0 的倍率。
    try:
        r = int(rate)
    except (TypeError, ValueError):
        r = 0
    if r:
        payload["speed"] = max(0.25, min(4.0, 1.0 + r / 100.0))

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key,
                 # ⚠️ 同 chat 请求：Cloudflare 会拦 Python 默认 UA（403/1010）
                 "User-Agent": "drama-desktop/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout or TTS_TIMEOUT) as resp:
            data = resp.read()
        if not data:
            return False, "云端返回空音频"
        with open(out_path, "wb") as f:
            f.write(data)
        return True, "云端 API 出音"
    except urllib.error.HTTPError as e:
        # 把服务端返回的正文带上 —— 401/429/404 的正文通常直接说明原因
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            detail = ""
        return False, "云端 HTTP %s：%s" % (e.code, detail)
    except urllib.error.URLError as e:
        return False, "连不上云端 TTS：%s" % (e.reason,)
    except Exception as e:
        return False, "云端 TTS 出错：%s：%s" % (type(e).__name__, e)


def pick_backend(backend, voice):
    """把「自动」定下来：填了 SAPI 音色或没装 edge-tts 就走离线。"""
    voice_id = VOICE_MAP.get(voice, "zh-CN-XiaoxiaoNeural")
    mode = backend
    if voice_id.startswith("SAPI:"):
        mode = "系统SAPI（离线）"
    elif mode == "自动":
        try:
            import edge_tts  # noqa: F401
            mode = "edge-tts（联网）"
        except Exception:
            mode = "系统SAPI（离线）"
    return mode, voice_id


def synth_one(line, folder, idx, backend, voice, rate, tts=None):
    """一句台词出一条音频。返回 (音频路径|"", 时长, 说明)；失败时路径为空。

    `tts` —— 云端配音配置 dict：{base_url, api_key, model, voice}。
             None 或空 ⇒ 完全走 edge-tts / SAPI（与改动前一致）。
    """
    mode, voice_id = pick_backend(backend, voice)
    t0 = time.time()

    # ⭐ 云端接口（预留）：只在明确选了云端后端、且配置齐备时才走。
    #    配置不全时**不静默降级** —— 明确报错，否则用户以为在用云端其实在本地。
    if mode == TTS_BACKEND:
        cfg = tts or {}
        if not str(cfg.get("base_url") or "").strip() or not str(cfg.get("api_key") or "").strip():
            return "", estimate_seconds(line), (
                "❌ 选了云端配音但未配置 tts_base_url / tts_api_key"
                "（在桌面端「输出与配音 → 配音云端接口」里填）")
        out = str(Path(folder) / f"镜{idx:03d}{TTS_EXT}")
        ok, msg = _cloud_tts(line, out, cfg.get("base_url"), cfg.get("api_key"),
                             cfg.get("model"), cfg.get("voice"), rate)
        if not ok or not os.path.exists(out):
            _remove_quiet(out)
            return "", estimate_seconds(line), f"❌ {msg}"
        secs = media_seconds(out) or estimate_seconds(line)
        return out, secs, (f"✅ 第{idx}镜配音（云端 {cfg.get('model') or 'tts-1'}"
                           f"/{cfg.get('voice') or 'alloy'}）｜{secs:.2f}s"
                           f"｜{time.time()-t0:.1f}s")

    if mode == "系统SAPI（离线）":
        out = str(Path(folder) / f"镜{idx:03d}.wav")
        # SAPI 只认反斜杠路径，且单引号要按 PowerShell 规则转义
        ps_text = line.replace("'", "''")
        ok, tail = _sapi(ps_text, out.replace("/", "\\"), rate, voice_id)
        if not ok or not os.path.exists(out):
            _remove_quiet(out)   # 清掉半成品，否则下次 only_missing 会误判为「已配」
            return "", estimate_seconds(line), f"❌ SAPI 配音失败：{tail}"
        secs = media_seconds(out) or estimate_seconds(line)
        return out, secs, f"✅ 第{idx}镜配音（离线 SAPI，{voice.split('·')[0]}）｜{secs:.2f}s"

    out = str(Path(folder) / f"镜{idx:03d}.mp3")
    ok, msg = _edge(line, out, voice_id, rate)
    if not ok or not os.path.exists(out):
        _remove_quiet(out)   # 超时中断会留下残缺 mp3，必须清掉
        return "", estimate_seconds(line), f"❌ {msg}；可改用「系统SAPI（离线）」后端"
    secs = media_seconds(out) or estimate_seconds(line)
    return out, secs, f"✅ 第{idx}镜配音（edge-tts {voice.split('·')[0]}）｜{secs:.2f}s｜{time.time()-t0:.1f}s"


def voice_workers(n_lines, offline=False):
    """整集配音的并行度。

    ⚠ 与逐镜视频编码完全不同：配音是「进程/网络启动开销」为主 ——
      SAPI 每次都要起 PowerShell 并加载 System.Speech 程序集，edge-tts 每次都要建
      websocket，期间 CPU 基本在空转。这类负载并行收益很高，实测（16 核 / 6 句）：

        串行 0.98s/句 ｜ 2 路 1.85x ｜ 3 路 2.28x ｜ 4 路 2.41x ｜ 6 路 3.61x

      所以这里可以比视频编码放得开（编码那边 libx264 自己就多线程，只有 1.33x）。
      但 edge-tts 是第三方免费接口，并发太高有被限流的风险，故联网后端上限压到 4；
      离线 SAPI 不限流，可以到 6。可用 DRAMA_VOICE_WORKERS 覆盖（=1 回串行）。
    """
    env = (os.environ.get("DRAMA_VOICE_WORKERS") or "").strip()
    if env.isdigit():
        return max(1, min(16, int(env)))
    if n_lines <= 1:
        return 1
    cpu = os.cpu_count() or 2
    return max(1, min(6 if offline else 4, cpu // 2 if offline else cpu // 4))


class DramaVoiceLine:
    """漫剧·配音：一句台词出一条音频。edge-tts（联网好音色）或系统 SAPI（离线）。"""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "text": ("STRING", {"default": "", "multiline": True}),
                "out_dir": ("STRING", {"default": ""}),
                "index": ("INT", {"default": 1, "min": 1, "max": 9999, "step": 1}),
                "backend": (["自动", "edge-tts（联网）", "系统SAPI（离线）", "关闭"],),
                "voice": (list(VOICE_MAP.keys()),),
                "rate": ("INT", {"default": 0, "min": -50, "max": 50, "step": 5}),
            },
            "optional": {
                "index_offset": ("INT", {"default": 0, "min": 0, "max": 9999, "step": 1}),
            },
        }

    RETURN_TYPES = ("STRING", "FLOAT", "STRING")
    RETURN_NAMES = ("audio_path", "seconds", "info")
    FUNCTION = "run"
    CATEGORY = "小秘/漫剧"

    def run(self, text, out_dir, index, backend, voice, rate, index_offset=0):
        idx = int(index) + int(index_offset)
        line = re.sub(r"\s+", " ", (text or "")).strip()
        folder = out_dir.strip() or ""
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)

        if backend == "关闭" or not line:
            why = "已关闭配音" if backend == "关闭" else "本镜无台词"
            return "", estimate_seconds(line), f"跳过：{why}"
        if not folder:
            return "", estimate_seconds(line), "❌ 没填配音输出目录"

        out, secs, note = synth_one(line, folder, idx, backend, voice, rate)
        if not out:
            return "", secs, note
        return out, round(secs, 3), note


class DramaVoiceAll:
    """漫剧·整集配音：照分镜表把所有有台词的镜头一次配完，再出配音清单。

    03 字幕成片要的是「整集音轨」，而 DramaVoiceLine 一次只配一镜。
    这个节点把分镜表整表走一遍，逐镜出音，顺便告知哪几镜失败——
    失败的镜头不该让整集静音，所以默认继续跑而不是中止。
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "csv_path": ("STRING", {"default": ""}),
                "out_dir": ("STRING", {"default": ""}),
                "backend": (["自动", "edge-tts（联网）", "系统SAPI（离线）",
                             TTS_BACKEND, "关闭"],),
                "voice": (list(VOICE_MAP.keys()),),
                "rate": ("INT", {"default": 0, "min": -50, "max": 50, "step": 5}),
                "only_missing": ("BOOLEAN", {"default": True}),
                "limit": ("INT", {"default": 0, "min": 0, "max": 999, "step": 1}),
                "continue_on_error": ("BOOLEAN", {"default": True}),
                "dry_run": ("BOOLEAN", {"default": False}),
                # ⚠️ 放在 required 末尾（追加式扩展）：工作流 JSON 的 widgets_values
                #    是按声明顺序逐位对应的，插在中间会打乱既有 9 个控件的位置。
                "only_shots": ("STRING", {
                    "default": "",
                    "tooltip": "只重配这几镜：填镜号，如 3 或 3,5,7 或 1-4（留空=全部）。"
                               "用于「只重生成某一镜」后单独补它的配音。"
                               "⚠️ 指定了镜号时，桌面端会同时把 only_missing 关掉 —— "
                               "否则已有配音的镜会被跳过，点了重跑却没反应",
                }),
                # ── ⭐ 配音云端接口（预留）──────────────────────────────
                # 留空即完全走 edge-tts / SAPI，行为与以前逐字节一致。
                # 填了 base_url + key 且 backend 选「云端API」才启用。
                "tts_base_url": ("STRING", {
                    "default": "",
                    "tooltip": "云端配音端点（OpenAI 兼容），如 https://api.openai.com/v1。"
                               "留空 = 不启用云端",
                }),
                "tts_api_key": ("STRING", {"default": ""}),
                "tts_model": ("STRING", {"default": "tts-1"}),
                "tts_voice": ("STRING", {
                    "default": "alloy",
                    "tooltip": "云端音色名（OpenAI 协议里是 alloy/echo/nova 之类；"
                               "各家不同，填服务商文档里的值）",
                }),
                # ⭐ 内容指纹令牌（追加到末尾，保持 widgets_values 位置不变）。
                #    桌面端在「重配指定镜」时写入「这几镜台词＋现有产物状态」的
                #    指纹 —— 台词改了、或产物被删了，令牌就变，本节点才会重跑。
                #    没有它，改台词/删产物后配音节点会「缓存命中、根本不执行」。
                #    留空 = 不参与签名，行为与以前完全一致。
                "voice_token": ("STRING", {
                    "default": "",
                    "tooltip": "内容指纹（桌面端自动填）。改了台词或删了产物时，"
                               "它一变就会强制重配；留空=不强制",
                }),
            }
        }

    RETURN_TYPES = ("STRING", "STRING", "STRING", "INT", "INT")
    RETURN_NAMES = ("voices_dir", "manifest", "info", "done", "failed")
    FUNCTION = "run"
    CATEGORY = "小秘/漫剧"

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        """⭐ 让「配音」也能被单镜重跑触发（不加这个就是静默失效）。

        ── 实测踩到的坑（务必保留这段，别再删）─────────────────────────
        DramaVoiceAll 的 `csv_path` / `out_dir` 都是**连线输入**。按
        ComfyUI 的缓存规则（`get_immediate_node_signature`），连线的值只
        贡献「祖先签名」，节点自己的输入签名**不含连线内容**。于是：

          · 改了第 3 镜的台词 → csv_path 路径没变 → 本节点签名不变
            → **缓存命中、根本不执行** → 配音还是旧的；
          · 把某镜的 wav 删了想重配 → 同上，节点不跑 → 文件永远不回来；
          · 桌面端传 only_shots=3 想重配 → 节点不执行 → 参数形同虚设。

        实测证据：日志里是「命中缓存：9 个节点 / done_nodes: 0」，
        输出却报「跳过(已有) 1」——看起来一切正常，其实一个节点都没跑。

        ── 解法 ────────────────────────────────────────────────────
        把「会改变配音结果」的参数全部纳入签名：镜号范围、开关、后端、
        音色、语速，以及云端 TTS 配置。任一变化 ⇒ 签名变 ⇒ 重新执行。
        这跟取镜节点的 `cache_bust` 是同一套思路（那个靠字面量指纹，
        这个直接把参数拼进签名，因为配音没有「逐镜字面量」可用）。

        ⚠️ 注意：`IS_CHANGED` 被调用时连线输入是 None（`execution.py:91`），
        所以这里读不到 csv_path 的内容 —— 台词改动靠桌面端传 only_shots
        或改其它字面量来触发（本项目桌面端的「重生成此镜」两条都会做）。
        """
        keys = ("backend", "voice", "rate", "only_missing", "limit",
                "continue_on_error", "dry_run", "only_shots",
                "tts_base_url", "tts_model", "tts_voice", "voice_token")
        return "|".join("%s=%s" % (k, kwargs.get(k, "")) for k in keys)

    def run(self, csv_path, out_dir, backend, voice, rate,
            only_missing, limit, continue_on_error, dry_run, only_shots="",
            tts_base_url="", tts_api_key="", tts_model="tts-1", tts_voice="alloy",
            voice_token=""):
        rows = read_storyboard(csv_path)
        if not rows:
            return "", "", "❌ 分镜表读不到或为空", 0, 0

        folder = out_dir.strip() or str(Path(csv_path).parent / "voices")
        if backend == "关闭":
            return folder, "", "已关闭配音：跳过整集配音", 0, 0

        # ⭐ only_shots：只在这些镜号里工作（「只重配某一镜」用）。
        #    解析失败/为空 ⇒ None，表示不限制（完全保持原行为）。
        want = parse_shot_ids(only_shots)
        # ⭐ 指定了镜号 ⇒ 用户是**明确要求重跑这几镜**，此时必须忽略 only_missing。
        #    否则「已有配音」的镜会被静默跳过 —— 用户点了「重生成此镜」，
        #    任务显示成功、产物纹丝不动，是最难排查的那种静默失效。
        skip_existing = only_missing and want is None

        # 有台词的镜头才配。⚠️ 「无」「没有」「None」这类占位词要当成没台词：
        #    原样送去 TTS 会被念成噪音台词，还占掉该镜时长。
        targets = [(i, row.get("台词", "").strip())
                   for i, row in enumerate(rows, 1)
                   if not is_placeholder_line(row.get("台词", ""))]
        if want is not None:
            targets = [(i, ln) for i, ln in targets if i in want]
        if not targets:
            scope = ("指定镜号 %s 内" % only_shots.strip()) if want is not None else "本集"
            return folder, "", f"分镜表 {len(rows)} 镜，{scope}没有可配的台词", 0, 0

        if dry_run:
            todo = [i for i, _ in targets]
            if skip_existing:
                voice_files = index_media(folder, VOICE_EXT, recursive=False)
                todo = [i for i in todo if not voice_path_for(folder, i, voice_files)]
            if limit > 0:
                todo = todo[:int(limit)]
            head = "、".join(f"第{i}镜" for i in todo[:12])
            more = f"…（共 {len(todo)} 镜）" if len(todo) > 12 else ""
            return folder, "", (f"【预演】待配 {len(todo)} 镜：{head}{more}\n"
                                f"输出目录：{folder}\n后端：{backend}｜音色：{voice}"), 0, 0

        Path(folder).mkdir(parents=True, exist_ok=True)
        mode, _ = pick_backend(backend, voice)

        # 预扫描一次配音目录，循环内复用；否则每个镜头都重扫整个目录（O(镜数×文件数)）。
        # 语义等价：indices 来自 enumerate(rows,1) 互不重复，某镜新落盘的文件不影响其它镜的判断。
        voice_files = index_media(folder, VOICE_EXT, recursive=False)

        # 先把「这一轮到底要配哪些镜」定下来（跳过已有 + limit），再决定串行还是并行。
        # 原实现把 limit 判断放在循环里 break；并行时必须在派发之前就切好，否则会多配。
        skipped = 0
        todo = []
        for i, line in targets:
            if skip_existing and voice_path_for(folder, i, voice_files):
                skipped += 1
                continue
            todo.append((i, re.sub(r"\s+", " ", line).strip()))
        # limit 限制的是「本次实际尝试配的镜头数」（成功+失败）
        if limit > 0:
            todo = todo[:int(limit)]

        offline = (mode == "系统SAPI（离线）")
        # continue_on_error=False 的语义是「一失败就立刻停」，与并行天然冲突
        # （已派发出去的任务收不回来），所以那种情况强制串行，行为与以前逐字一致。
        workers = 1 if not continue_on_error else voice_workers(len(todo), offline)

        # ⭐ 云端配音配置（预留）：只在选云端后端时才用得上
        tts_cfg = {"base_url": tts_base_url, "api_key": tts_api_key,
                   "model": tts_model, "voice": tts_voice}

        results = {}
        if workers > 1:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = {ex.submit(synth_one, ln, folder, i, backend, voice, rate,
                                  tts_cfg): i
                        for i, ln in todo}
                for fut in as_completed(futs):
                    results[futs[fut]] = fut.result()
        else:
            for i, ln in todo:
                results[i] = synth_one(ln, folder, i, backend, voice, rate, tts_cfg)

        done, failed, lines, fail_ids = 0, 0, [], []
        for i, _ln in todo:                 # 按镜号顺序回放，清单顺序与串行时一致
            out, secs, note = results[i]
            if out:
                done += 1
            else:
                failed += 1
                fail_ids.append(i)
                if not continue_on_error:
                    lines.append(f"第{i}镜｜{note}")
                    return folder, "", ("❌ 配音中止（continue_on_error=False）：\n"
                                        + "\n".join(lines)), done, failed
            lines.append(f"第{i}镜｜{secs:.2f}s｜{note}")

        manifest_path = Path(folder) / "配音清单.txt"
        try:
            with open(manifest_path, "w", encoding="utf-8") as f:
                f.write(f"# 后端 {mode}｜音色 {voice}｜共 {len(targets)} 镜有台词\n")
                f.write("\n".join(lines) + "\n")
        except Exception as e:
            manifest_path = f"（清单写失败：{e}）"

        info = (f"✅ 整集配音完成：成 {done}｜败 {failed}｜跳过(已有) {skipped}\n"
                f"有台词镜头 {len(targets)}/{len(rows)}｜目录：{folder}\n"
                f"后端：{mode}｜音色：{voice}\n清单：{manifest_path}")
        if want is not None:
            info = (f"✅ 指定镜配音完成（only_shots={only_shots.strip()}）："
                    f"成 {done}｜败 {failed}｜跳过(已有) {skipped}\n"
                    f"命中 {len(targets)} 镜｜目录：{folder}\n"
                    f"后端：{mode}｜音色：{voice}\n清单：{manifest_path}")
        if failed:
            bad = [f"第{i}镜" for i in fail_ids]
            info += f"\n⚠ 失败镜头：{'、'.join(bad[:15])}——这些镜合成时会静音，可单独重跑或改后端"
        return folder, str(manifest_path), info, done, failed


# ────────────────────────────────────────────────
# 字幕
# ────────────────────────────────────────────────

class DramaBuildSRT:
    """漫剧·字幕：照分镜表与配音时长，排出整集 srt，给剪映／ffmpeg 用。"""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "csv_path": ("STRING", {"default": ""}),
                "voices_dir": ("STRING", {"default": ""}),
                "out_srt": ("STRING", {"default": ""}),
                "pad": ("FLOAT", {"default": 0.4, "min": 0.0, "max": 3.0, "step": 0.1}),
                "cps": ("FLOAT", {"default": DEFAULT_CPS, "min": 1.0, "max": 12.0, "step": 0.5}),
                "chars_per_line": ("INT", {"default": 16, "min": 6, "max": 40, "step": 1}),
                "ffmpeg": ("STRING", {"default": ""}),
            }
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("srt_path", "info")
    FUNCTION = "run"
    CATEGORY = "小秘/漫剧"

    @staticmethod
    def _ts(t):
        ms = int(round(t * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    def run(self, csv_path, voices_dir, out_srt, pad, cps, chars_per_line, ffmpeg):
        rows = read_storyboard(csv_path)
        if not rows:
            return "", "❌ 分镜表读不到"
        ff = find_ffmpeg(ffmpeg)
        srt = out_srt.strip() or str(Path(csv_path).parent / "字幕.srt")
        Path(srt).parent.mkdir(parents=True, exist_ok=True)

        # 预扫描一次配音目录，循环内复用（否则每个镜头都重扫整目录）
        voice_files = index_media(voices_dir, VOICE_EXT, recursive=False)
        t, n, blocks = 0.0, 0, []
        for i, row in enumerate(rows, 1):
            dur, _ = shot_seconds(row, voices_dir, i, pad, cps, ff, voice_files)
            line = row.get("台词", "").strip()
            if line:
                n += 1
                start, end = t + 0.15, max(t + 0.15 + 0.6, t + dur - 0.05)
                body = "\n".join(wrap_text(line, chars_per_line))
                blocks.append(f"{n}\n{self._ts(start)} --> {self._ts(end)}\n{body}\n")
            t += dur

        with open(srt, "w", encoding="utf-8-sig") as f:
            f.write("\n".join(blocks))
        return srt, (f"✅ 字幕已出：{srt}\n台词条数：{n}｜全片时长：{t:.1f}s"
                     f"（{t/60:.1f} 分钟）｜ffmpeg：{'有' if ff else '没找到，仅出字幕不合成'}")


# ────────────────────────────────────────────────
# 成片
# ────────────────────────────────────────────────

# ────────────────────────────────────────────────
# 成片合成的参数常量（单一事实来源）
# 同一组字面量在「逐镜分片编码」与「烧字幕重编码」两处都要用；
# 各写一份迟早会改漏一处，导致分片与成片参数不一致。
# ────────────────────────────────────────────────
COMPOSE_SIZE_PRESETS = {
    "竖屏 1080x1920": (1080, 1920),
    "竖屏 720x1280": (720, 1280),
    "横屏 1920x1080": (1920, 1080),
    "横屏 1280x720": (1280, 720),
    "方屏 1080x1080": (1080, 1080),
}
COMPOSE_SIZE_CHOICES = list(COMPOSE_SIZE_PRESETS.keys())
# x264 编码参数：逐镜分片与最终烧字幕重编码共用
COMPOSE_VCODEC = ["-c:v", "libx264", "-preset", "medium",
                  "-crf", "18", "-pix_fmt", "yuv420p"]  # 2026-11-06：成片观感优先
COMPOSE_AUDIO_RATE = 44100
COMPOSE_AUDIO_CHANNELS = 2
COMPOSE_AUDIO_BITRATE = "192k"
COMPOSE_BYTES_PER_MB = 1048576
# 烧录字幕的字体样式（传给 subtitles 滤镜的 force_style）
COMPOSE_SUB_STYLE = ("FontName=Microsoft YaHei,FontSize=18,BorderStyle=1,Outline=2,"
                     "Shadow=0,PrimaryColour=&H00FFFFFF,OutlineColour=&H80000000,"
                     "MarginV=70")


def encode_workers(n_steps):
    """逐镜编码的并行度。

    ⚠ 实测（16 逻辑核 / 1080x1920@30 / 2s 每镜 / 8 镜）：
        串行 1.12s/镜；2/3/4/6/8 线程都是 ~0.85s/镜，只有约 **1.33x**。
      原因：libx264 自己就是多线程的，单个 ffmpeg 已经吃掉大部分核心 ——
      再开一堆 ffmpeg 只是互相抢核，收益很快到顶（再多也没用）。
      所以这里刻意保守：最多 4 路，且不超过「核数/4」。
      想回到串行设环境变量 DRAMA_ENCODE_WORKERS=1 即可（也接受任意 1..16）。
    """
    env = (os.environ.get("DRAMA_ENCODE_WORKERS") or "").strip()
    if env.isdigit():
        return max(1, min(16, int(env)))
    if n_steps <= 1:
        return 1
    return max(1, min(4, (os.cpu_count() or 2) // 4))


# concat 协议以「列表文件所在目录」为基准解析条目里的相对路径；若条目是相对路径，
# ffmpeg 会去找 <列表目录>/<相对路径> 而失败。所以条目一律写成绝对路径。
#
# ⚠ 关于相对路径的说明（重要）：
#   相对路径存在「相对于谁」的歧义 —— 用户心里可能是相对 ComfyUI/，
#   而进程 cwd 可能是 ComfyUI 的上一级。代码无法猜出用户意图。
#   所以本节点要求：csv_path / shots_dir / voices_dir / out_path 一律传【绝对路径】。
#   若检测到相对路径，run() 会在 info 里给出警告。
def _abs_path(p):
    """尽量转绝对路径。相对路径只能以进程 cwd 为基准（尽力而为，调用方另行警告）。"""
    p = str(p)
    if os.path.isabs(p):
        return os.path.normpath(p)
    return os.path.normpath(os.path.abspath(p))


def _concat_entry(p):
    """ffmpeg concat 列表的一行。

    ⚠ 用单引号包路径；路径内的 ' 必须写成 '\\'' 才能正确转义，
      否则含引号的路径会让 concat 解析失败（-safe 0 下更是静默出错）。
    """
    p = _abs_path(p).replace("\\", "/").replace("'", "'\\''")
    return f"file '{p}'\n"


class DramaComposeEpisode:
    """漫剧·成片：图片＋运镜＋配音＋字幕，用 ffmpeg 合成竖屏 mp4。"""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "csv_path": ("STRING", {"default": ""}),
                "shots_dir": ("STRING", {"default": ""}),
                "voices_dir": ("STRING", {"default": ""}),
                "out_path": ("STRING", {"default": ""}),
                "size": (COMPOSE_SIZE_CHOICES,),
                "fps": ("INT", {"default": 30, "min": 12, "max": 60, "step": 1}),
                "camera": (CAMERA_KINDS,),
                "subs": (["烧录字幕", "软字幕", "不烧字幕"],),
                "bgm": ("STRING", {"default": ""}),
                "bgm_volume": ("FLOAT", {"default": 0.15, "min": 0.0, "max": 1.0, "step": 0.05}),
                "pad": ("FLOAT", {"default": 0.4, "min": 0.0, "max": 3.0, "step": 0.1}),
                "ffmpeg": ("STRING", {"default": ""}),
                "dry_run": ("BOOLEAN", {"default": False}),
            },
            "optional": {
                "srt_path": ("STRING", {"default": ""}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("video_path", "info")
    FUNCTION = "run"
    CATEGORY = "小秘/漫剧"

    @staticmethod
    def _vf(camera, idx, w, h, fps):
        if camera == "固定":
            return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
        kind = camera
        if camera == "交替":
            kind = "推近" if idx % 2 else "拉远"
        zmax = _CAMERA_ZOOM_MAX
        if kind == "推近":
            z = f"min(1.0+{_CAMERA_ZOOM_STEP}*on,{zmax})"
        else:
            z = f"max({zmax}-{_CAMERA_ZOOM_STEP}*on,1.0)"
        # 源图只需放大到「最大 zoom」那么大（见 _CAMERA_ZOOM_MAX 的说明）
        sw, sh = int(round(w * zmax)), int(round(h * zmax))
        return (f"scale={sw}:{sh}:force_original_aspect_ratio=increase,"
                f"crop={sw}:{sh},"
                f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                f":d=1:s={w}x{h}:fps={fps}")

    @staticmethod
    def _build_plan(rows, ff, shots_dir, voices_dir, srt, out, work, w, h, fps,
                    camera, subs, bgm, bgm_volume, pad):
        """排出「逐镜分片 → 拼接 → 混音/字幕」的全部 ffmpeg 命令。

        只排命令、不执行 —— dry_run 与真实执行共用这一份构造逻辑，
        所以预演里看到的就是实际会跑的命令。
        返回 (plan, total, missing, n_parallel)：命令列表 / 全片时长 / 缺图镜头号 /
        plan 里「可并行前缀」的长度（前 n_parallel 条彼此独立，之后必须串行）。
        """
        # 目录索引只建一次、逐镜复用（否则每镜都全树扫描 = O(镜数 × 文件数)）
        voice_files = index_media(voices_dir, VOICE_EXT, recursive=False)
        img_files = index_media(shots_dir, IMAGE_EXT, recursive=True)
        # P0-6：优先吃 clips/ 真视频，无则 Ken Burns 回退静图
        clips_dir = str(Path(shots_dir).parent / "clips") if shots_dir else ""
        clip_files = index_media(clips_dir, VIDEO_EXT, recursive=False) if clips_dir else []

        plan, segs, auds, total, missing = [], [], [], 0.0, []
        for i, row in enumerate(rows, 1):
            dur, audio = shot_seconds(row, voices_dir, i, pad, DEFAULT_CPS, ff, voice_files)
            clip = shot_video_for(clips_dir, i, clip_files) if clip_files else ""
            img = shot_image_for(shots_dir, i, img_files)
            total += dur
            if not clip and not img:
                missing.append(i)
            seg = str(work / f"v{i:03d}.mp4")
            cmd = [ff, "-y"]
            if clip:
                cmd += ["-i", clip, "-t", f"{dur:.3f}",
                        "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={int(fps)}",
                        "-r", str(int(fps)), *COMPOSE_VCODEC, seg]
            elif img:
                cmd += ["-loop", "1", "-i", img, "-t", f"{dur:.3f}",
                        "-vf", DramaComposeEpisode._vf(camera, i, w, h, int(fps)),
                        "-r", str(int(fps)), *COMPOSE_VCODEC, seg]
            else:
                cmd += ["-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:r={int(fps)}",
                        "-t", f"{dur:.3f}", *COMPOSE_VCODEC, seg]
            plan.append(cmd)
            segs.append(seg)

            aud = str(work / f"a{i:03d}.wav")
            if audio:
                cmd_a = [ff, "-y", "-i", audio, "-af", "apad", "-t", f"{dur:.3f}",
                         "-ar", str(COMPOSE_AUDIO_RATE), "-ac", str(COMPOSE_AUDIO_CHANNELS),
                         "-c:a", "pcm_s16le", aud]
            else:
                cmd_a = [ff, "-y", "-f", "lavfi",
                         "-i", f"anullsrc=r={COMPOSE_AUDIO_RATE}:cl=stereo",
                         "-t", f"{dur:.3f}", "-c:a", "pcm_s16le", aud]
            plan.append(cmd_a)
            auds.append(aud)

        # 循环里每镜压入「视频 + 音频」两条，这些步骤彼此完全独立（各写各的文件），
        # 可以并行跑；后面的拼接/混音必须等它们全部完成。这个下标就是分界线。
        n_parallel = len(plan)

        silent = str(work / "silent.mp4")
        vlist = str(work / "vlist.txt")
        with open(vlist, "w", encoding="utf-8") as f:
            for s in segs:
                f.write(_concat_entry(s))
        plan.append([ff, "-y", "-f", "concat", "-safe", "0", "-i", vlist,
                     "-c", "copy", silent])

        voice_track = str(work / "voice.wav")
        alist = str(work / "alist.txt")
        with open(alist, "w", encoding="utf-8") as f:
            for a in auds:
                f.write(_concat_entry(a))
        plan.append([ff, "-y", "-f", "concat", "-safe", "0", "-i", alist,
                     "-c", "copy", voice_track])

        # 末段：字幕与混音
        final = [ff, "-y", "-i", silent, "-i", voice_track]
        idx = 2
        srt_input = None
        if subs == "软字幕" and os.path.exists(srt):
            final += ["-i", srt]
            srt_input = idx
            idx += 1
        if bgm and os.path.exists(bgm):
            final += ["-i", bgm]
            bgm_idx = idx
            idx += 1
        else:
            bgm_idx = None

        fc = []
        if subs == "烧录字幕" and os.path.exists(srt):
            # ffmpeg 滤镜图转义：反斜杠先归一成正斜杠，再转义 : 和 '（' 不转义会越出单引号、
            # 破坏整个 filter_complex，导致合成失败或意外滤镜被注入）
            esc = (srt.replace("\\", "/").replace(":", "\\:").replace("'", "\\'"))
            fc.append(f"[0:v]subtitles='{esc}':force_style='{COMPOSE_SUB_STYLE}'[v]")
        if bgm_idx is not None:
            fc.append("[1:a]volume=1.0[a0]")
            fc.append(f"[{bgm_idx}:a]volume={float(bgm_volume):.2f}[a1]")
            fc.append("[a0][a1]amix=inputs=2:duration=first:dropout_transition=0[aout]")
        if fc:
            final += ["-filter_complex", ";".join(fc)]
            final += ["-map", "[v]" if (subs == "烧录字幕" and os.path.exists(srt)) else "0:v"]
            final += ["-map", "[aout]" if bgm_idx is not None else "1:a"]
        else:
            final += ["-map", "0:v", "-map", "1:a"]
        if srt_input is not None:
            final += ["-map", f"{srt_input}:s", "-c:s", "mov_text"]
        if subs == "烧录字幕" and os.path.exists(srt):
            final += COMPOSE_VCODEC
        else:
            final += ["-c:v", "copy"]
        final += ["-c:a", "aac", "-b:a", COMPOSE_AUDIO_BITRATE, "-shortest",
                  "-movflags", "+faststart", out]
        plan.append(final)
        return plan, total, missing, n_parallel

    def run(self, csv_path, shots_dir, voices_dir, out_path, size, fps, camera, subs,
            bgm, bgm_volume, pad, ffmpeg, dry_run, srt_path=""):
        rows = read_storyboard(csv_path)
        if not rows:
            return "", "❌ 分镜表读不到"
        ff = find_ffmpeg(ffmpeg)
        if not ff:
            return "", ("❌ 找不到 ffmpeg。做法：①装一个（winget install Gyan.FFmpeg）；"
                        "②或在本节点 ffmpeg 一栏填上 ffmpeg.exe 的完整路径（剪映目录里也有）")
        w, h = COMPOSE_SIZE_PRESETS[size]
        shots_dir = shots_dir.strip() or str(Path(csv_path).parent / "shots")
        voices_dir = voices_dir.strip() or str(Path(csv_path).parent / "voices")
        srt = (srt_path or "").strip() or str(Path(csv_path).parent / "字幕.srt")
        out = out_path.strip() or str(Path(csv_path).parent / "成片.mp4")
        work = Path(csv_path).parent / "_compose"
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(work).mkdir(parents=True, exist_ok=True)

        # 相对路径警告（concat 以列表文件所在目录解析条目，相对路径会解析失败）
        _rel_warn = ""
        for _name, _val in (("csv_path", csv_path), ("shots_dir", shots_dir),
                            ("voices_dir", voices_dir), ("out_path", out_path)):
            if _val and str(_val).strip() and not os.path.isabs(str(_val).strip()):
                _rel_warn += f"\n⚠ {_name} 传的是相对路径（{_val}）——建议改成绝对路径，否则 concat 可能解析失败"

        plan, total, missing, n_parallel = self._build_plan(
            rows, ff, shots_dir, voices_dir, srt, out, work, w, h, fps,
            camera, subs, bgm, bgm_volume, pad)

        if dry_run:
            txt = "\n".join(" ".join(f'"{c}"' if " " in c else c for c in cmd) for cmd in plan)
            return out, ("【预演】共 %d 步，未执行：\n%s" % (len(plan), txt[:1500]))

        fails = []

        def _collect(k, ok, tail):
            # 与原串行行为一致：失败不中断，一次把所有失败都报出来
            if not ok:
                fails.append(f"第{k}步失败：{tail[-300:]}")

        workers = encode_workers(n_parallel)
        if workers > 1 and n_parallel > 1:
            # 逐镜分片并行（彼此独立、各写各的文件）；拼接与混音必须等它们全部完成，仍串行。
            done = {}
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = {ex.submit(run, cmd): k
                        for k, cmd in enumerate(plan[:n_parallel], 1)}
                for fut in as_completed(futs):
                    done[futs[fut]] = fut.result()
            for k in sorted(done):        # 按步骤号回放，失败信息的顺序与串行时一致
                _collect(k, *done[k])
            for k, cmd in enumerate(plan[n_parallel:], n_parallel + 1):
                _collect(k, *run(cmd))
        else:
            for k, cmd in enumerate(plan, 1):
                _collect(k, *run(cmd))
        if fails:
            hint = ""
            # concat 步失败时给出针对性提示（这是最常见的失败点）
            if any("concat" in " ".join(c) for c in plan) and any("vlist" in f or "alist" in f for f in fails):
                hint = ("\n💡 排查建议：concat 失败通常是路径解析问题。\n"
                        "   请确保 csv_path / shots_dir / voices_dir / out_path 都用【绝对路径】。\n"
                        "   相对路径在不同 cwd 下会解析到不同位置，ffmpeg 会找不到分片文件。")
            return "", "❌ 合成中断：\n" + "\n".join(fails) + hint
        if not os.path.exists(out):
            return "", ("❌ 命令都过了，但成片没生成。\n"
                        f"   期望路径：{out}\n"
                        f"   请检查 _compose 目录：{work}\n"
                        "   常见原因：输出路径的父目录不存在，或 ffmpeg 版本不支持某参数")

        size_mb = os.path.getsize(out) / COMPOSE_BYTES_PER_MB
        info = (f"✅ 成片：{out}\n"
                f"镜头 {len(rows)} 个｜时长 {total:.1f}s（{total/60:.2f} 分钟）｜"
                f"{w}x{h}@{int(fps)}fps｜{size_mb:.1f} MB｜{camera}｜{subs}")
        if missing:
            info += f"\n⚠ 第 {'、'.join(map(str, missing))} 镜没找到图片，已用黑屏垫上——检查出图目录：{shots_dir}"
        if not os.path.exists(srt):
            info += "\n⚠ 没找到 字幕.srt，字幕这步没生效"
        if _rel_warn:
            info += _rel_warn
        return out, info


class DramaShowText:
    """漫剧·文字显示：把状态、报告、路径摊在节点上。"""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"text": ("STRING", {"default": "", "multiline": True})}}

    RETURN_TYPES = ()
    FUNCTION = "show"
    CATEGORY = "小秘/漫剧"
    OUTPUT_NODE = True

    def show(self, text):
        print("\n【小秘·漫剧】\n" + (text or "") + "\n")
        return {"ui": {"string": [text or ""]}}


# ────────────────────────────────────────────────
# 03 定妆照 / 04 多视图 —— 角色一致性资产链
# 「先定妆，再分镜」：定妆照是整条链的入口，
# 多视图把一张定妆照扩成可复用的角色资产。
# ────────────────────────────────────────────────

VIEW_MODES = {
    "三视图（正/侧/背）": "生成正面、侧面、背面三视图，同一角色，纯白背景，等距并排，多角度多景别",
    "四视图（正/侧/背/四分之三）": "生成正面、侧面、背面、四分之三侧四个视图，同一角色，纯白背景，等距并排",
    "六视图（含顶视）": "生成正面、左侧、右侧、背面、顶视、四分之三侧六个视图，同一角色，纯白背景，等距并排",
    "十五视图（全角度）": "生成 15 个不同角度的角色视图，覆盖从正面到背面各角度，同一角色，纯白背景，等距并排",
    "九十六分镜图": "生成 96 张不同角度与景别的分镜图，同一角色，保持人物外观一致性",
}
VIEW_MODE_CHOICES = list(VIEW_MODES.keys())


class DramaCharacterSheet:
    """漫剧·03 定妆照提示词：按行业六段式拼一张角色定妆照提示词。

    定妆照是整条链的入口——先出定妆照，再出多视图，再延展分镜。
    本节点只产出提示词文本，实际出图交给 ComfyUI 原生采样节点
    （CheckpointLoader → CLIPTextEncode → KSampler → VAEDecode → SaveImage）。
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "name": ("STRING", {"default": "女主", "tooltip": "角色名，仅用于标注，不进提示词"}),
                "age_sex": ("STRING", {"default": "24 岁女性",
                                       "tooltip": "第 2 段·年龄性别"}),
                "face": ("STRING", {"default": "鹅蛋脸，丹凤眼，鼻梁挺直，唇色浅粉",
                                    "multiline": True, "tooltip": "第 3 段·脸型五官"}),
                "makeup": ("STRING", {"default": "裸妆，眉形利落",
                                      "multiline": True, "tooltip": "第 3 段·妆容"}),
                # ⚠ 默认值必须「不挑题材」：genre 下拉的默认项是 DRAMA_GENRE_CHOICES[0]
                #   =「都市逆袭」（现代都市）。若这里默认写古装（襦裙/银簪），
                #   新拖一个节点出来就是「现代题材 + 古装人物」的自相矛盾提示词。
                #   古装题材请把 genre 选成古言宫廷/武侠江湖等，再按需改这两栏。
                "outfit": ("STRING", {"default": "简约日常服装",
                                      "multiline": True,
                                      "tooltip": "第 4 段·服装（默认中性，古装题材请自行改）"}),
                "accessory": ("STRING", {"default": "无配饰",
                                         "multiline": True,
                                         "tooltip": "第 5 段·配饰（默认中性，古装题材请自行改）"}),
                "expression": ("STRING", {"default": "神情清冷，目光沉静",
                                          "multiline": True, "tooltip": "第 6 段·神态"}),
                "genre": (DRAMA_GENRE_CHOICES,),
                "custom_genre": ("STRING", {"default": "",
                                            "tooltip": "题材选「✎ 自定义」时用这里填的题材"}),
                "background": ("STRING", {"default": "纯白背景",
                                          "tooltip": "定妆照建议纯白背景，方便后续抠图当参考图"}),
                "style": ("STRING", {"default": DEFAULT_STYLE, "multiline": True}),
            },
            "optional": {
                "extra": ("STRING", {"default": "", "multiline": True,
                                     "tooltip": "额外补充（如道具、光位）"}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING", "STRING", "STRING")
    RETURN_NAMES = ("sheet_prompt", "negative", "sheet_text", "info")
    FUNCTION = "build"
    CATEGORY = "小秘/漫剧"

    def build(self, name, age_sex, face, makeup, outfit, accessory, expression,
              genre, custom_genre, background, style, extra=""):
        g = resolve_genre(genre, custom_genre)
        hint = genre_hint(g)
        # 六段式：风格景别 → 年龄性别 → 脸型五官妆容 → 服装 → 配饰 → 神态
        parts = [p.strip() for p in
                 (style, hint, age_sex, face, makeup, outfit, accessory,
                  expression, background, extra) if p and p.strip()]
        prompt = ", ".join(parts)

        sheet = (
            f"【{name}】定妆照 · 六段式\n"
            f"1 风格与景别：{style}\n"
            f"2 年龄性别：{age_sex}\n"
            f"3 脸型五官妆容：{face}；{makeup}\n"
            f"4 服装：{outfit}\n"
            f"5 配饰：{accessory}\n"
            f"6 神态：{expression}\n"
            f"背景：{background}｜题材：{g}"
            + (f"（画面倾向：{hint}）" if hint else "（自定义题材，未套画面倾向）")
        )
        info = (f"✅ 定妆照提示词已拼好（六段式）\n"
                f"角色：{name}｜题材：{g}｜提示词 {len(prompt)} 字\n"
                f"下一步：接 CheckpointLoader→CLIPTextEncode→KSampler 出图，"
                f"再把出图接「漫剧·04 多视图」扩成角色资产")
        return prompt, DEFAULT_NEGATIVE, sheet, info


class DramaMultiView:
    """漫剧·04 多视图提示词：把一张定妆照扩成多角度角色资产。

    输入定妆照提示词，输出「多视图」提示词（三视图/六视图/96 分镜…）。
    用法：把出图节点产出的定妆照 IMAGE 接到下游，本节点只负责改提示词。
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "sheet_prompt": ("STRING", {"default": "", "multiline": True,
                                            "tooltip": "接「漫剧·03 定妆照」的 sheet_prompt"}),
                "view_mode": (VIEW_MODE_CHOICES,),
                "anchor": ("STRING", {"default": "保持人物主体一致性",
                                      "tooltip": "一致性锚点，拼在提示词末尾"}),
            },
            "optional": {
                "style": ("STRING", {"default": "", "multiline": True,
                                     "tooltip": "额外画风，留空即可——定妆照提示词里通常已含画风，"
                                                "这里再填会重复"}),
                "extra": ("STRING", {"default": "", "multiline": True}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING", "STRING")
    RETURN_NAMES = ("multiview_prompt", "negative", "info")
    FUNCTION = "build"
    CATEGORY = "小秘/漫剧"

    def build(self, sheet_prompt, view_mode, anchor, style="", extra=""):
        base = (sheet_prompt or "").strip()
        if not base:
            return "", DEFAULT_NEGATIVE, "❌ 没接定妆照提示词：请把「漫剧·03 定妆照」的 sheet_prompt 连过来"
        layout = VIEW_MODES.get(view_mode, "")
        st = (style or "").strip()
        # 定妆照提示词里通常已含画风，避免整段重复塞进去
        if st and st.lower() in base.lower():
            st = ""
        parts = [b for b in (st, base, layout,
                             (extra or "").strip(), (anchor or "").strip()) if b]
        prompt = ", ".join(parts)
        info = (f"✅ 多视图提示词已拼好\n"
                f"视图模式：{view_mode}\n"
                f"提示词 {len(prompt)} 字"
                + ("（画风已在定妆照里，本次未重复拼）" if not st and style else "") + "\n"
                f"用法：把定妆照 IMAGE 接进图生图/编辑节点，用本提示词替换原文，"
                f"出图后即得角色资产（可再用于后续每一镜）")
        return prompt, DEFAULT_NEGATIVE, info


# ────────────────────────────────────────────────
# 05 运镜选择 / 06 运镜 LoRA —— 区三「静转动」的运镜控制
# 两层可叠加：官方下拉定基调，LoRA 做官方没有的特效运镜。
# ────────────────────────────────────────────────

class DramaCameraSelect:
    """漫剧·05 运镜选择：官方 11 维运镜下拉，拼成运镜提示词。

    照搬万相 2.2 官方 Wan22PromptSelector 的词表（运镜方式仅 7 项）。
    '——' 表示该维度不注入，所以不填就不会污染提示词。
    camera_value 可回接到「漫剧·02 取镜」的 camera_override，覆盖分镜表的运镜列。
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "camera_move": (CAMERA_MOVE, {"tooltip": "官方运镜方式（7 项）"}),
                "shot_type": (CAMERA_SHOT_TYPE, {"tooltip": "官方镜头类型"}),
                "focal": (CAMERA_FOCAL, {"tooltip": "官方焦距"}),
                "special": (CAMERA_SPECIAL, {"tooltip": "官方特效镜头"}),
                "tone": (CAMERA_TONE, {"tooltip": "官方色调"}),
                "visual_style": (CAMERA_STYLE, {"tooltip": "官方视觉风格"}),
            },
            "optional": {
                "subject_action": ("STRING", {"default": "", "multiline": True,
                                              "tooltip": "主体动作，如「一个男孩在大街上极速的滑滑板」"}),
                "motion_axis": ("STRING", {"default": "",
                                           "tooltip": "运动轴后缀（无极式快捷控幅），如 x3 y5 z3；留空不拼"}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING", "STRING")
    RETURN_NAMES = ("camera_prompt", "camera_value", "info")
    FUNCTION = "build"
    CATEGORY = "小秘/漫剧"

    def build(self, camera_move, shot_type, focal, special, tone, visual_style,
              subject_action="", motion_axis=""):
        def clean(v):
            v = (v or "").strip()
            return "" if v in ("", "——") else v

        lens = [clean(camera_move), clean(shot_type), clean(focal),
                clean(special), clean(tone), clean(visual_style)]
        lens = [x for x in lens if x]

        body = (subject_action or "").strip()
        axis = (motion_axis or "").strip()
        # 运动轴只保留形如 x3 / y12 的轴标记：轴字母前不能是字母（挡掉 zz99），
        # 数字最多两位（挡掉 z99999）
        axis = " ".join(re.findall(r"(?<![A-Za-z])[xyzXYZ]\s?\d{1,2}(?![0-9])", axis))

        chunks = []
        if body:
            chunks.append(body + (f" {axis}" if axis else ""))
        elif axis:
            chunks.append(axis)
        if lens:
            chunks.append("镜头：" + "、".join(lens))
        prompt = "，".join(chunks)

        camera_value = clean(camera_move)
        info = (f"✅ 运镜提示词：{prompt or '（未选任何维度）'}\n"
                f"运镜方式：{camera_value or '——'}｜镜头类型：{clean(shot_type) or '——'}"
                f"｜焦距：{clean(focal) or '——'}\n"
                + (f"运动轴：{axis}（只保留了 x/y/z+数字）\n" if axis else "")
                + f"camera_value 可回接「漫剧·02 取镜」的 camera_override")
        return prompt, camera_value, info


class DramaCameraLoRA:
    """漫剧·06 运镜 LoRA：官方词表之外的特效运镜（十合一）。

    输出 LoRA 文件名与触发词，接到 LoraLoader 用。
    触发词是 leet 拼写（如 cr34sh / 0rb4it / d011Ye33ect），
    这是刻意设计：不像自然语言，既不误触发，也不易被后续训练遗忘。
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "camera_lora": (CAMERA_LORA_CHOICES,),
            },
            "optional": {
                "strength": ("FLOAT", {"default": 0.8, "min": 0.0, "max": 2.0,
                                       "step": 0.05, "tooltip": "LoRA 强度"}),
                "prefix": ("STRING", {"default": "", "multiline": True,
                                      "tooltip": "要拼在触发词前面的提示词（可选）"}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING", "STRING", "STRING")
    RETURN_NAMES = ("lora_name", "trigger", "prompt", "info")
    FUNCTION = "build"
    CATEGORY = "小秘/漫剧"

    def build(self, camera_lora, strength=0.8, prefix=""):
        lora_file, trigger = CAMERA_LORA_TABLE.get(camera_lora, ("", ""))
        pre = (prefix or "").strip()
        prompt = ", ".join([b for b in (pre, trigger) if b])
        if not lora_file and not trigger:
            info = ("✅ 运镜 LoRA：未选择（不注入任何 LoRA 触发词）\n"
                    "从下拉里挑一个特效运镜后，这里会输出 LoRA 文件名与 leet 触发词；\n"
                    "用法：把 lora_name 接 LoraLoader 的 lora_name，"
                    "strength 接 strength_model / strength_clip；\n"
                    "把 prompt 接到 CLIPTextEncode 的文本（或拼在画面提示词前）")
            return lora_file, trigger, prompt, info
        info = (f"✅ 运镜 LoRA：{camera_lora}\n"
                f"LoRA 文件：{lora_file}｜强度：{strength}\n"
                f"触发词：{trigger}\n"
                f"用法：把 lora_name 接 LoraLoader 的 lora_name，"
                f"strength 接 strength_model / strength_clip；\n"
                f"把 prompt 接到 CLIPTextEncode 的文本（或拼在画面提示词前）")
        return lora_file, trigger, prompt, info


NODE_CLASS_MAPPINGS = {
    "DramaScriptToStoryboard": DramaScriptToStoryboard,
    "DramaStoryboardLoad": DramaStoryboardLoad,
    "DramaCharacterSheet": DramaCharacterSheet,
    "DramaMultiView": DramaMultiView,
    "DramaCameraSelect": DramaCameraSelect,
    "DramaCameraLoRA": DramaCameraLoRA,
    "DramaVoiceLine": DramaVoiceLine,
    "DramaVoiceAll": DramaVoiceAll,
    "DramaBuildSRT": DramaBuildSRT,
    "DramaComposeEpisode": DramaComposeEpisode,
    "DramaShowText": DramaShowText,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "DramaScriptToStoryboard": "漫剧·01 剧本拆分镜",
    "DramaStoryboardLoad": "漫剧·02 取镜",
    "DramaCharacterSheet": "漫剧·03 定妆照提示词",
    "DramaMultiView": "漫剧·04 多视图提示词",
    "DramaCameraSelect": "漫剧·05 运镜选择",
    "DramaCameraLoRA": "漫剧·06 运镜 LoRA",
    "DramaVoiceLine": "漫剧·配音（单镜）",
    "DramaVoiceAll": "漫剧·配音（整集）",
    "DramaBuildSRT": "漫剧·字幕",
    "DramaComposeEpisode": "漫剧·成片",
    "DramaShowText": "漫剧·文字显示",
}
