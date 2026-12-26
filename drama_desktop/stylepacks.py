# -*- coding: utf-8 -*-
"""漫剧 A 档多风格预设：ckpt / LoRA / IP-Adapter / i2v 映射。

画面风格 = 纯视觉画风（与题材/genre 严格分开）。
分层约定（jingxiang 仙宫云硬规则）：
- 基镜像：公共 Comfy 纯净 → 私有，只固化环境/节点/启动脚本
- 风格层：本文件 + 远端 models/_packs/styles/presets.json（切换预设，不整仓镜像）
- 大权重：数据盘/云储存 packs，Comfy 目录软链；存镜像时勿指望带走 packs
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

# 与远端 /root/ComfyUI/models/_packs/styles/presets.json 对齐的内置表
# 仅视觉画风；题材请用 settings.genre / custom_genre，禁止用风格包名当题材。
STYLE_PACKS: Dict[str, Dict[str, Any]] = {
    '日系赛璐璐': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'japanese anime cel shading, clear black outlines, flat color fill, two-tone simple shadows, clean translucent anime comic look, crisp lineart',
        "negative": 'photorealistic, 3d render, heavy gradient shading, oil painting, western comic, muddy colors',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.7,
            'weight_scene': 0.4,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '国漫赛璐璐',
        "visual_tags": ['赛璐璐', '日系', '平涂', '黑边轮廓'],
        "note": '纯 WAI + 赛璐璐 trigger；盘上无专用 cel LoRA。',
    },
    '韩式条漫风': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'korean webtoon style, softened outlines, soft gradient skin tones, low-contrast soft light, refined vertical-scroll manhwa atmosphere',
        "negative": 'harsh black outlines, cel flat color, gritty ink, pixel art, gothic darkness',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.78,
            'weight_scene': 0.45,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '韩漫唯美',
        "visual_tags": ['韩漫', '条漫', '柔光', '竖屏氛围'],
        "note": 'prompt-only；无韩漫专用权重。',
    },
    '韩式暗黑复仇风': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'dark korean manhwa style, low-key dark palette, red and black clash, hard shadows, cold oppressive revenge atmosphere',
        "negative": 'pastel cute, bright pastel, soft macaron colors, watercolor wash, chibi',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.8,
            'weight_scene': 0.55,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '韩漫剧情',
        "visual_tags": ['暗黑韩漫', '红黑', '硬阴影', '压抑'],
        "note": 'prompt-only。',
    },
    '国漫厚涂写实': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'chinese guoman thick paint, rich brush strokes, strong light-shadow layers, saturated dimensional color, mature chinese comic realism',
        "negative": 'flat cel, pixel art, silhouette only, minimal lineart no color',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.8,
            'weight_scene': 0.5,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '国漫厚涂',
        "visual_tags": ['国漫', '厚涂', '立体光影'],
        "note": '纯 WAI + 厚涂 trigger。',
    },
    '工笔重彩国风': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [
            {
                "name": 'traditional_chinese_clothes_sdxl.safetensors',
                "strength": 0.65,
                "trigger": 'traditional chinese clothes, silk robe, mineral pigment patterns',
            },
        ],
        "trigger": 'gongbi heavy-color chinese painting, fine even outlines, intricate patterns, layered mineral pigments, elegant classical court chinese style',
        "negative": 'cyberpunk neon, pixel art, american comic halftone, photoreal selfie',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.82,
            'weight_scene': 0.6,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '国风水墨工笔',
        "visual_tags": ['工笔', '重彩', '矿物色', '古典国风'],
        "note": '复用本机 TCC 国风服饰 LoRA；trigger 偏工笔重彩，非题材。',
    },
    '水墨国风': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [
            {
                "name": 'hanfu_illustrious_V1.0.safetensors',
                "strength": 0.4,
                "trigger": 'hanfu, ink wash mood, pale moonlight',
            },
        ],
        "trigger": 'chinese ink wash, sumi-e, ink density blooms, large negative space, expressive flying-white brush, cool ethereal oriental ink mood',
        "negative": 'neon cyberpunk, thick oil paint, western pop art, photoreal skin pores',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.75,
            'weight_scene': 0.5,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '水墨国风',
        "visual_tags": ['水墨', '留白', '写意', '飞白'],
        "note": '汉服 LoRA 低强度 + 水墨 trigger；无独立水墨权重。',
    },
    '港漫硬派': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'hong kong manhua hard-boiled style, rough bold outlines, exaggerated muscle tension, dense speed lines, fiery sharp HK comic energy',
        "negative": 'soft pastel webtoon, watercolor wash, chibi cute, minimal lineart',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.8,
            'weight_scene': 0.5,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '港漫线条',
        "visual_tags": ['港漫', '速度线', '硬派', '肌肉张力'],
        "note": 'prompt-only。',
    },
    '90年代复古少女漫': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": '1990s shoujo manga, oversized sparkling eyes, crystal star highlights, soft macaron palette, vintage sweet-girl manga vibe',
        "negative": 'gritty noir, cyberpunk neon, photoreal 3d, pixel art',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.78,
            'weight_scene': 0.45,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '复古动画',
        "visual_tags": ['少女漫', '复古90s', '大眼睛', '马卡龙'],
        "note": 'prompt-only。',
    },
    '美式超英风': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'american superhero comic, thick black outlines, high-contrast values, vintage halftone dots, dynamic US comic punch',
        "negative": 'anime cel flat, korean soft gradient, ink wash chinese, watercolor',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.8,
            'weight_scene': 0.5,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '美漫英雄',
        "visual_tags": ['美漫', '超英', '半调网点', '高对比'],
        "note": 'prompt-only。',
    },
    '暗黑哥特漫': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'dark gothic comic, purple-black main palette, sharp silhouettes, faint candle cold light, eerie gloomy gothic atmosphere',
        "negative": 'bright pastel, sunny daylight, cute chibi, flat vector pop',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.8,
            'weight_scene': 0.55,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '暗黑哥特漫画',
        "visual_tags": ['哥特', '暗紫黑', '烛光', '阴郁'],
        "note": 'prompt-only。',
    },
    'NPR三渲二卡通渲染': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'NPR toon shader, 3d model base with anime cel lighting bands, simple outline stroke, cartoon anime 3d drama look',
        "negative": 'photoreal PBR only, pure 2d ink wash, pixel art, oil painting',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.75,
            'weight_scene': 0.45,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '3D卡通',
        "visual_tags": ['三渲二', 'NPR', '卡通渲染', '描边'],
        "note": 'prompt-only；无专用 NPR 权重。',
    },
    '影视级全3D': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'cinematic full 3d, PBR real materials, depth of field bokeh, volumetric god rays, movie-like photoreal 3d frame',
        "negative": 'flat cel anime, pixel art, ink wash, paper cut silhouette',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.7,
            'weight_scene': 0.6,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '电影质感',
        "visual_tags": ['全3D', 'PBR', '景深', '体积光'],
        "note": 'prompt-only；盘上无独立写实 3D 底模，仍用 WAI + 强写实 trigger。',
    },
    'Q版三头身': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'chibi three-head proportion, big head small body, rounded lines, simplified facial features, soft cute cartoon Q style',
        "negative": 'realistic anatomy, grimdark, photoreal pores, horror gore',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.75,
            'weight_scene': 0.4,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '3D卡通',
        "visual_tags": ['Q版', '三头身', '圆润', '软萌'],
        "note": 'prompt-only。',
    },
    '像素漫风': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'pixel art comic, limited palette block pixels, no antialiasing, retro game pixel manga texture',
        "negative": 'smooth gradient paint, photoreal, high-res oil, vector flat without pixels',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.7,
            'weight_scene': 0.4,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '像素艺术',
        "visual_tags": ['像素', '复古游戏', '有限色阶'],
        "note": 'prompt-only。',
    },
    '矢量扁平风': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'vector flat design, no outlines, solid geometric color blocks, simplified clean shapes, minimal flat cartoon',
        "negative": 'heavy lineart, thick paint texture, photoreal, pixel dither',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.7,
            'weight_scene': 0.4,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '欧漫线条',
        "visual_tags": ['矢量', '扁平', '几何色块', '无描边'],
        "note": 'prompt-only。',
    },
    '蜡笔手绘风': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'crayon hand-drawn look, shaky rough outlines, crayon texture, soft low saturation, naive childlike sketch feel',
        "negative": 'clean vector, hard cel, photoreal 3d, neon cyberpunk',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.72,
            'weight_scene': 0.45,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '铅笔素描',
        "visual_tags": ['蜡笔', '手绘', '抖动线', '低饱和'],
        "note": 'prompt-only。',
    },
    '赛博霓虹风': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'cyber neon comic, cyan-magenta neon dominant, bloom highlights, rainy night reflections, wet dazzling cyber city manhua',
        "negative": 'ink wash classical, pastel shoujo, gongbi mineral, parchment',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.78,
            'weight_scene': 0.55,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '赛博霓虹',
        "visual_tags": ['赛博', '霓虹', '雨夜反光', '青紫'],
        "note": 'prompt-only。',
    },
    '波普美式': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'american pop art comic, high-saturation clash colors, CMYK halftone, thick black outer contour, bold eye-catching pop',
        "negative": 'muted ink wash, soft korean gradient, monochrome lineart only',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.8,
            'weight_scene': 0.5,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '美漫英雄',
        "visual_tags": ['波普', '四分色', '撞色', '粗黑轮廓'],
        "note": 'prompt-only。',
    },
    '蒸汽朋克': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'steampunk comic, brass rust palette, precise mechanical rivets, thin mist dust, vintage machine steam atmosphere',
        "negative": 'neon cyber only, pastel cute, pure ink wash, pixel 8-bit',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.78,
            'weight_scene': 0.55,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '蒸汽朋克',
        "visual_tags": ['蒸汽朋克', '黄铜', '铆钉', '机械'],
        "note": 'prompt-only。',
    },
    '皮影剪纸风': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'chinese shadow-puppet paper-cut, solid side-profile silhouettes, hollow cut patterns, single side light, rustic folk shadow play',
        "negative": 'full-color cel, photoreal face, soft gradient webtoon, 3d PBR',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.7,
            'weight_scene': 0.5,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '剪影风格',
        "visual_tags": ['皮影', '剪纸', '侧影', '镂空'],
        "note": 'prompt-only。',
    },
    '黑白线稿极简风': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'black and white lineart only, single clean contour, no fill no shading, restrained literary minimal comic',
        "negative": 'full color, heavy shading, photoreal texture, neon glow',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.7,
            'weight_scene': 0.35,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '线稿清稿',
        "visual_tags": ['线稿', '黑白', '极简', '无上色'],
        "note": 'prompt-only。',
    },
    '双色套印风': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'two-color overprint comic, only two main inks overlapping, ink bleed misregister, vintage print texture niche look',
        "negative": 'full RGB palette, photoreal, soft airbrush gradient, 3d render',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.72,
            'weight_scene': 0.45,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '连环画风',
        "visual_tags": ['双色', '套印', '错版', '印刷肌理'],
        "note": 'prompt-only。',
    },
    '半真人写实漫': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [
            {
                "name": 'hinaTuningFaceDetailer_SDXL-v2-rank256-pruned.safetensors',
                "strength": 0.45,
                "trigger": 'detailed face, realistic skin texture, soft studio light',
            },
        ],
        "trigger": 'semi-realistic photographic still, bright natural daylight, clean bright exposure, near-real skin texture, photorealistic drama still, sharp focus',
        "negative": 'chibi, heavy cel flat, pixel art, ink silhouette only, painterly brush strokes, dark moody lighting',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.85,
            'weight_scene': 0.55,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '厚涂写实',
        "visual_tags": ['半真人', '写实肤质', '棚拍光'],
        "note": 'Face Detailer LoRA 轻量辅助；无独立写实底模。',
    },
    '胶片复古风': {
        "ckpt": 'waiIllustriousSDXL_v160.safetensors',
        "loras": [],
        "trigger": 'vintage film comic, warm yellow vignette, fine film grain, slight light leak, nostalgic retro film still mood',
        "negative": 'clean digital flat, neon cyber, pure vector, harsh HDR',
        "ipadapter": {
            'model': 'ip-adapter-plus_sdxl_vit-h.safetensors',
            'clip_vision': 'CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors',
            'easy_preset': 'PLUS (high strength)',
            'weight_char': 0.75,
            'weight_scene': 0.5,
        },
        "i2v_engine": 'wan22_5b',
        "i2v_model": 'wan2.2_ti2v_5B_fp16.safetensors',
        "i2v_vae": 'wan2.2_vae.safetensors',
        "i2v_te": 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
        "style_preset_ui": '电影质感',
        "visual_tags": ['胶片', '暗角', '颗粒', '漏光'],
        "note": 'prompt-only。',
    },
}

# 旧「画风预设」名 → 新视觉风格包
STYLE_PRESET_TO_PACK = {
    "国漫厚涂": "国漫厚涂写实",
    "国漫赛璐璐": "日系赛璐璐",
    "B站国创": "日系赛璐璐",
    "美漫写实": "半真人写实漫",
    "美漫英雄": "美式超英风",
    "红果爆款": "韩式条漫风",
    "水墨国风": "水墨国风",
    "国风水墨工笔": "工笔重彩国风",
    "港漫线条": "港漫硬派",
    "韩漫唯美": "韩式条漫风",
    "韩漫剧情": "韩式暗黑复仇风",
    "暗黑哥特漫画": "暗黑哥特漫",
    "3D卡通": "NPR三渲二卡通渲染",
    "电影质感": "影视级全3D",
    "像素艺术": "像素漫风",
    "剪影风格": "皮影剪纸风",
    "线稿清稿": "黑白线稿极简风",
    "赛博霓虹": "赛博霓虹风",
    "蒸汽朋克": "蒸汽朋克",
    "日漫赛璐璐": "日系赛璐璐",
    "复古动画": "90年代复古少女漫",
    "厚涂写实": "半真人写实漫",
}

# 旧题材味风格包名 → 最接近的视觉包（兼容已存 settings）
LEGACY_PACK_ALIASES = {
    "古言甜宠": "工笔重彩国风",
    "国风偏写实": "国漫厚涂写实",
    "二次元半厚涂": "国漫厚涂写实",
    "仙侠奇幻": "水墨国风",
    "宫廷权谋": "工笔重彩国风",
    "古风清冷": "水墨国风",
    "红妆花嫁": "工笔重彩国风",
    "日系二次元": "日系赛璐璐",
    "赛璐璐动漫": "日系赛璐璐",
}

DEFAULT_PACK = "日系赛璐璐"
LEGACY_CKPT = "juggernautXL_v9.safetensors"
LEGACY_I2V = "ltx"


def pack_choices() -> List[str]:
    return list(STYLE_PACKS.keys())


def resolve_pack_name(params: Optional[dict] = None) -> str:
    """从 settings / style_preset 解析风格包名。

    故意**不**用 genre / custom_genre 去撞 visual_tags：
    画面风格与题材严格分开，题材不得改写风格包。
    """
    p = params or {}
    for key in ("style_pack", "model_pack", "a_style"):
        v = str(p.get(key) or "").strip()
        if v in STYLE_PACKS:
            return v
        if v in LEGACY_PACK_ALIASES:
            return LEGACY_PACK_ALIASES[v]
    sp = str(p.get("style_preset") or "").strip()
    if sp in STYLE_PRESET_TO_PACK:
        return STYLE_PRESET_TO_PACK[sp]
    if sp in STYLE_PACKS:
        return sp
    if sp in LEGACY_PACK_ALIASES:
        return LEGACY_PACK_ALIASES[sp]
    return DEFAULT_PACK


def get_pack(params: Optional[dict] = None) -> Dict[str, Any]:
    name = resolve_pack_name(params)
    pack = dict(STYLE_PACKS[name])
    pack["name"] = name
    return pack


def apply_pack_to_params(params: Optional[dict] = None) -> dict:
    """把风格包落到可覆写的流水线参数（不删用户显式 ckpt，除非空或 legacy）。"""
    p = dict(params or {})
    pack = get_pack(p)
    p["style_pack"] = pack["name"]
    cur_ckpt = str(p.get("ckpt") or "").strip()
    if (not cur_ckpt) or cur_ckpt in (LEGACY_CKPT, "animagine-xl-3.1.safetensors"):
        p["ckpt"] = pack["ckpt"]
    loras = pack.get("loras") or []
    known = {
        str(x.get("name") or "")
        for pk in STYLE_PACKS.values()
        for x in (pk.get("loras") or [])
        if x.get("name")
    }
    # 旧包托管 LoRA 也视为托管，换包时可清
    known.update({
        "hanfu_illustrious_V1.0.safetensors",
        "traditional_chinese_clothes_sdxl.safetensors",
        "hinaTuningFaceDetailer_SDXL-v2-rank256-pruned.safetensors",
    })
    cur_lora = str(p.get("style_lora") or "").strip()
    if loras:
        if (not cur_lora) or cur_lora in known:
            p["style_lora"] = loras[0]["name"]
            _st = loras[0].get("strength")
            p["style_lora_strength"] = float(0.7 if _st is None or _st == "" else _st)
        elif p.get("style_lora_strength") is None or p.get("style_lora_strength") == "":
            _st = loras[0].get("strength")
            p["style_lora_strength"] = float(0.7 if _st is None or _st == "" else _st)
        p["style_loras"] = [
            {
                "name": str(x.get("name") or ""),
                "strength": float(0.7 if x.get("strength") is None or x.get("strength") == "" else x.get("strength")),
                "trigger": str(x.get("trigger") or "").strip(),
            }
            for x in loras
            if x.get("name")
        ]
        trigs = []
        for x in loras:
            t = str(x.get("trigger") or "").strip()
            if t and t not in trigs:
                trigs.append(t)
        pack_trig = str(pack.get("trigger") or "").strip()
        if pack_trig and pack_trig not in trigs:
            trigs.insert(0, pack_trig)
        if trigs:
            p["_style_lora_trigger"] = ", ".join(trigs)
    else:
        if (not cur_lora) or cur_lora in known:
            p["style_lora"] = ""
            p["style_loras"] = []
        pack_trig = str(pack.get("trigger") or "").strip()
        if pack_trig:
            p["_style_lora_trigger"] = pack_trig
    ipa = pack.get("ipadapter") or {}
    p["ref_mode"] = p.get("ref_mode") or "ipadapter"
    p["_ipa_easy_preset"] = ipa.get("easy_preset") or "PLUS (high strength)"
    p["_ipa_weight_char"] = float(ipa.get("weight_char") or 0.8)
    p["_ipa_weight_scene"] = float(ipa.get("weight_scene") or 0.5)
    eng = str(p.get("i2v_engine") or "").strip()
    if not eng or eng in ("ltx", LEGACY_I2V, "auto"):
        p["i2v_engine"] = pack.get("i2v_engine") or "wan22_5b"
    pack_trig = str(pack.get("trigger") or "").strip()
    if pack_trig and not str(p.get("_style_lora_trigger") or "").strip():
        p["_style_lora_trigger"] = pack_trig
    neg = str(pack.get("negative") or "").strip()
    if neg:
        p["_style_negative"] = neg
        if not str(p.get("negative_prompt") or "").strip():
            p["negative_prompt"] = neg
    # style_preset 与 style_pack 对齐：换包时覆写旧 preset，避免 resolve 回落到错误包
    if pack.get("style_preset_ui"):
        p["style_preset"] = pack["style_preset_ui"]
    # 画面风格 SSOT = style_pack：自由字段 style 若空/旧包 trigger/遗留国漫串，同步为当前包 trigger，
    # 避免出图 bits=[pos, style, ...] 再 inject 包 trigger 时新旧画风叠味。
    pack_trig = str(pack.get("trigger") or "").strip()
    cur_style = str(p.get("style") or "").strip()
    known_trigs = {
        str(pk.get("trigger") or "").strip()
        for pk in STYLE_PACKS.values()
        if str(pk.get("trigger") or "").strip()
    }
    # 遗留指纹：覆盖旧国漫/通用堆词，以及「chinese comic + thick paint」变体
    # （精确旧串、无 rendering 的短串、guoman 包名以外的手工残留）
    legacy_frags = (
        "chinese comic style",
        "chinese guoman thick paint",
        "thick paint rendering",
        "thick paint, rich brush",
        "bold color blocks, clean line art, soft rim light",
        "cinematic lighting, masterpiece, best quality, ultra detailed",
    )
    should_sync = False
    if pack_trig:
        if not cur_style:
            should_sync = True
        elif cur_style == pack_trig:
            should_sync = False
        elif pack_trig.startswith(cur_style) and len(cur_style) >= 20:
            # 当前包 trigger 被截断残留 → 补全
            should_sync = True
        elif cur_style in known_trigs:
            # 整段等于其他包 trigger → 换包清扫
            should_sync = True
        elif any(t and t != pack_trig and t in cur_style for t in known_trigs):
            # 自由字段里叠了其他包 trigger（新旧叠味）→ 清扫
            should_sync = True
        elif any(f in cur_style for f in legacy_frags):
            should_sync = True
    if should_sync:
        p["style"] = pack_trig
    return p


def style_trigger(params=None) -> str:
    """风格包 LoRA / 包级触发词（已解析到 params 或从表内取）。"""
    p = params or {}
    t = str(p.get("_style_lora_trigger") or "").strip()
    if t:
        return t
    try:
        pack = get_pack(p)
    except Exception:
        return ""
    pack_trig = str(pack.get("trigger") or "").strip()
    loras = pack.get("loras") or []
    if not loras:
        return pack_trig
    trigs = []
    if pack_trig:
        trigs.append(pack_trig)
    for x in loras:
        tt = str(x.get("trigger") or "").strip()
        if tt and tt not in trigs:
            trigs.append(tt)
    return ", ".join(trigs)


def inject_style_trigger(prompt, params=None) -> str:
    """把风格包 trigger 追加进正向提示词；已含则不重复。通用，不绑具体剧/角色。"""
    trig = style_trigger(params)
    base = str(prompt or "").strip()
    if not trig:
        return base
    if trig in base:
        return base
    parts = [x.strip() for x in trig.split(",") if x.strip()]
    if parts and all(pp in base for pp in parts[:2]):
        return base
    return (base + ", " + trig) if base else trig


def load_remote_presets(path: str) -> Optional[dict]:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def merge_remote_presets(remote: dict) -> None:
    """运行时可选：用远端 packs/styles/presets.json 覆盖内置表。"""
    presets = (remote or {}).get("presets") or {}
    for k, v in presets.items():
        if isinstance(v, dict) and v.get("ckpt"):
            STYLE_PACKS[k] = v

