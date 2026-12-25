"""场景图一键生成 —— 从「场景设定」文本出环境参考图。

对齐定妆照（charsheet.py）：解析「名字：描述」→ 拼提示词 → 走区二同款
出图通道 → 落盘到 <剧集>/refs/scene/，供分镜卡 ref_scene / 素材库使用。

刻意不改工作流 JSON；采样参数跟随当前 img_channel（remote=仙宫云）。
场景图提示词强调「空镜/环境建立镜头、无人或仅远景剪影」，避免把角色脸烤进场景参考。

P0-E：加强道具/建立镜头锁（花轿等），把场景名写入主体；仍无 A-stack IPA 硬约束。
"""

from __future__ import annotations

import re

# P1-3：场景行解析（名字最长 16；道具后缀可留在 desc 里给 sheet_prompt/_prop_locks）
def _parse_scenes_allow_long(text, fallback_parse=None):
    out = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^[-*•\d]+[.．)、]\s*", "", line).strip()
        # extract-calib：模型常输出「场景名：沈府后巷小门｜环境｜道具：…」
        if line.startswith("场景名：") or line.startswith("场景名:"):
            line = re.sub(r"^场景名\s*[：:]", "", line).strip()
        # 地名｜环境…（地名段本身无冒号；后面道具：不算）
        m_pipe = re.match(r"^([^｜|:：]{1,16})\s*[｜|]\s*(.+)$", line)
        if m_pipe:
            line = m_pipe.group(1).strip() + "：" + m_pipe.group(2).strip()
        if "：" not in line and ":" not in line:
            continue
        line = line.replace(":", "：", 1)
        name, desc = line.split("：", 1)
        name, desc = name.strip().strip("【】[]（）()"), desc.strip()
        if not name or not desc or len(name) > 16:
            continue
        out.append({"name": name, "desc": desc})
    if out:
        return out
    if fallback_parse:
        try:
            return fallback_parse(text) or []
        except Exception:
            return []
    return []


try:
    from charsheet import parse_characters as _parse_characters_line  # type: ignore
    from charsheet import safe_filename  # type: ignore
except Exception:  # pragma: no cover
    _parse_characters_line = None

    def safe_filename(name):
        s = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(name or "").strip())
        s = s.strip(" ._")
        return s[:40] or "scene"


def parse_scenes(text):
    """场景设定 → [{name, desc}]；优先 16 字地名，必要时回退 charsheet 解析。"""
    return _parse_scenes_allow_long(text, _parse_characters_line)


#: 场景图后缀约束 —— 锁环境、尽量不画清晰人脸；要求建筑/材质/光照可读
SCENE_SUFFIX = (
    "establishing shot, EMPTY environment plate, absolutely NO people, NO human figures, "
    "NO faces, NO portraits, NO character close-up, environment and key props only, "
    "clear spatial layout and architecture, readable materials and surfaces, "
    "accurate perspective, physically plausible room layout, furniture standing on the floor, "
    "correct object scale, no overlapping or floating furniture, "
    "high-key lighting, bright airy atmosphere, strong natural daylight, clean air, "
    "no fog, no haze, no dust, "
    "defined time-of-day lighting and atmosphere, set dressing and hero props sharp, "
    "wide cinematic framing, detailed background, vertical composition"
)

#: 参考图布光锁 —— 参考图用途是「看清结构与材质」，不做夜色成片感（Qwen-Image 实测夜景描述会整体过暗）
SCENE_REF_LIGHT_LOCK = (
    "场景设定参考图用途：以白天柔和均匀光呈现整个空间，画面明亮通透、无大面积死黑，"
    "建筑结构、材质纹理与陈设道具全部清晰可读；透视准确，家具均落地摆放，"
    "桌椅床榻位置合理互不重叠，比例正确；即便场景设定为夜晚，参考图也不用成片暗调，"
    "仅保留夜景元素细节；真实材质细节，干净构图，无镜头眩光，无雾气滤镜"
)
#: 空镜环境描述最低字数（去掉道具后缀后的核心描述）
MIN_SCENE_DESC_CHARS = 48

#: 暗调/情绪词 → 中性词（参考图要亮、要能看清结构；散文里的氛围词会压过布光锁）
_SCENE_LIGHT_WORD_MAP = (
    ("偏暗", "明亮可见"), ("昏暗", "明亮"), ("幽暗", "明亮"), ("漆黑", "明亮"),
    ("深暗", "明亮"), ("死黑", "明亮"), ("灰暗", "明亮"), ("阴冷", "温暖"),
    ("暗黄", "暖黄"), ("昏黄", "暖黄"), ("冷光", "柔光"), ("清冷", "明亮"),
    ("微弱", "明显"), ("压抑不安", "安静"), ("压抑", "安静"), ("愁绪", "宁静"),
)

#: 氛围色调段标记 —— 参考图不吃情绪散文（那是给分镜视频的），整段剔除后由布光锁供光
_MOOD_SEG_MARKS = ("整体以", "气息", "氛围", "基调", "清贫", "萧索", "破败")


def _strip_mood_segment(desc):
    """去掉场景描述末段的「氛围色调」散文（保留布局/材质/光照/陈设段与道具尾巴）。"""
    s = str(desc or "")
    core, sep, tail = s.partition("｜")
    segs = [x for x in re.split(r"[；;]+", core) if x.strip()]
    if len(segs) >= 4 and any(m in segs[-1] for m in _MOOD_SEG_MARKS):
        segs = segs[:-1]
    out = "；".join(segs)
    return out + (sep + tail if sep else "")


def brighten_ref_image(path, floor=85.0, target=100.0, min_gain=0.50, max_gain=0.88):
    """参考图亮度兜底：均亮低于 floor 时按 gamma 曲线提亮到 target 附近（就地覆写）。

    场景设定参考图的用途是「看清结构与材质」，不是成片调色；
    出图模型给旧屋窄窗这类题材容易渲染成昏暗电影感，这里做确定性纠正。
    """
    try:
        from PIL import Image, ImageStat, ImageEnhance
        import math
        import os as _os
    except Exception:
        return None
    p = str(path or "")
    if not p or not _os.path.isfile(p):
        return None
    im = Image.open(p).convert("RGB")
    mean = ImageStat.Stat(im.convert("L")).mean[0]
    if mean >= floor:
        return {"mean": round(mean, 1), "changed": False}
    g = math.log(max(target, 1.0) / 255.0) / math.log(max(mean, 1.0) / 255.0)
    g = min(max(g, min_gain), max_gain)
    lut = [min(255, int(round(255.0 * ((i / 255.0) ** g)))) for i in range(256)] * 3
    im2 = im.point(lut)
    m2 = ImageStat.Stat(im2.convert("L")).mean[0]
    if m2 < floor:
        im2 = ImageEnhance.Brightness(im2).enhance(
            min(max(target / max(m2, 1.0), 1.0), 1.30))
    im2.save(p)
    m3 = ImageStat.Stat(Image.open(p).convert("L")).mean[0]
    return {"mean_before": round(mean, 1), "mean_after": round(m3, 1), "gamma": round(g, 3),
            "changed": True}

#: 提取规格（喂 LLM system / 重试）
EXTRACT_SCENE_SPEC = (
    "你是漫剧「无人场景图 / 场景设定」提取助手。目标：EMPTY establishing plate（空镜环境板）。\n"
    "输出格式：每行一个场景，严格写成：\n"
    "场景名：布局与建筑；材质与表面；光照与时段；陈设道具；氛围色调｜道具：道具A、道具B\n"
    "五段尽量齐（可用分号分隔）：\n"
    "1)布局与建筑：空间如何排布、房间/廊道/院落结构、门窗屋顶墙体形态\n"
    "2)材质与表面：砖瓦土木石漆锈潮湿剥落等可视质感\n"
    "3)光照与时段：日/夜/晨/昏 + 主光源方向与冷暖\n"
    "4)陈设道具：固定陈设与关键物件（非人物随身物）\n"
    "5)氛围色调：情绪与主色\n"
    "硬性禁止：人物、人脸、对白、角色动作、剧情身世。\n"
    "每条核心描述（不含道具后缀）至少约 48 个汉字；写得够细才能直接出无人场景图。\n"
    "规则：场景名用剧本/分镜地点称呼；道具仅关键物件；最多 8 个；只输出场景行无标题。"
)

# 描述丰富度：布局/建筑、材质、光照/时段、陈设、氛围
_ASPECT_LAYOUT = re.compile(
    r"(布局|建筑|结构|排开|一字|三间|厢房|堂屋|正房|院落|廊|巷|甬道|"
    r"屋檐|屋顶|梁柱|窗棂|门框|墙体|侧门|角门|天井|回廊|进深|开间)"
)
_ASPECT_MATERIAL = re.compile(
    r"(材质|青砖|灰瓦|夯土|黄土|木|石|泥|漆|锈|苔|潮湿|剥落|斑驳|掉漆|"
    r"朽|砖缝|瓦片|纸窗|竹|铜|铁)"
)
_ASPECT_LIGHT = re.compile(
    r"(光照|光线|月光|日光|晨光|暮光|烛|灯笼|余火|灶火|冷光|暖光|"
    r"斜入|投影|阴影|明暗|反光|漏光|天光)"
)
_ASPECT_TIME = re.compile(
    r"(夜|日|晨|昏|晚|凌晨|黄昏|清晨|傍晚|正午|午夜|时段|雨夜|阴天|雨天)"
)
_ASPECT_PROPS = re.compile(
    r"(陈设|道具|土灶|灶台|破缸|案几|桌案|条案|床榻|柜|椅|帘|炉|"
    r"花轿|灯笼|香炉|水缸|草堆|柴堆|石阶|门槛|门槛石)"
)
_ASPECT_MOOD = re.compile(
    r"(氛围|色调|压抑|阴冷|死气|清冷|肃杀|破败|荒凉|温馨|暖黄|冷蓝|灰败)"
)


def _core_scene_desc(desc):
    """去掉「｜道具：…」后的核心环境描述。"""
    core, _props = split_desc_props(desc)
    return sanitize_env_desc(core)


def scene_desc_char_count(desc):
    s = _core_scene_desc(desc)
    # 只计汉字与常见标点外的实质字符：汉字 + 字母数字
    return len(re.findall("[\u4e00-\u9fffA-Za-z0-9]", s))


def scene_aspect_hits(desc):
    s = str(desc or "")
    return {
        "layout": bool(_ASPECT_LAYOUT.search(s)),
        "material": bool(_ASPECT_MATERIAL.search(s)),
        "light": bool(_ASPECT_LIGHT.search(s)),
        "time": bool(_ASPECT_TIME.search(s)),
        "props": bool(_ASPECT_PROPS.search(s)),
        "mood": bool(_ASPECT_MOOD.search(s)),
    }


def scene_aspect_score(desc):
    hits = scene_aspect_hits(desc)
    return sum(1 for v in hits.values() if v)


def is_thin_scene_desc(desc, min_chars=None, min_aspects=3):
    """过短或维度不足 → True（应拒收/重试）。"""
    if min_chars is None:
        min_chars = MIN_SCENE_DESC_CHARS
    core = _core_scene_desc(desc)
    if not core:
        return True
    if scene_desc_char_count(core) < int(min_chars):
        return True
    if scene_aspect_score(core) < int(min_aspects):
        return True
    return False


def missing_thin_scene_names(items, min_chars=None, min_aspects=3):
    """返回描述过粗的场景名列表（保序）。"""
    out = []
    for it in items or []:
        name = str((it or {}).get("name") or "").strip()
        desc = str((it or {}).get("desc") or "").strip()
        # props 可拼进检测，避免「描述短但道具后缀很长」误杀——仍以 desc 为主
        blob = desc
        props = (it or {}).get("props") or []
        if props:
            blob = (desc + "；" + "、".join(str(p) for p in props)).strip("；")
        if not name:
            continue
        if is_thin_scene_desc(blob, min_chars=min_chars, min_aspects=min_aspects):
            out.append(name)
    return out


def enrich_scene_prompt_bits(name, desc):
    """把中文多维描述转成英文提示强化片段（无则空）。"""
    bits = []
    s = "%s %s" % (name or "", desc or "")
    hits = scene_aspect_hits(s)
    if hits.get("layout"):
        bits.append("clear courtyard/building spatial layout, readable architecture")
    if hits.get("material"):
        bits.append("distinct surface materials (brick, timber, tile, plaster)")
    if hits.get("light") or hits.get("time"):
        bits.append("defined time-of-day lighting, motivated light direction")
    if hits.get("props"):
        bits.append("set dressing and hero props placed in space")
    if hits.get("mood"):
        bits.append("cohesive atmosphere and color grade")
    bits.append("empty set, no characters anywhere in frame")
    return bits

#: 关键道具锁 —— juggernaut/anime 对古言物件先验弱，必须前置+加权
_PROP_LOCKS = (
    (("花轿", "旧花轿", "轿帘", "轿顶", "huajiao", "palanquin", "sedan chair"),
     "(main subject: traditional Chinese bridal palanquin huajiao with carved wooden roof "
     "and bright red curtains:1.45), wooden wedding sedan chair parked in grey-brick alley, "
     "rain dripping from roof eaves, hero prop fills midground"),
    (("灯笼", "红灯笼", "lantern"),
     "(red paper lanterns glowing warm:1.2), festival lantern light"),
    (("青砖", "巷", "后巷", "alley"),
     "grey-green brick alley, wet cobblestone, traditional courtyard side lane"),
    (("小门", "侧门", "角门"),
     "small wooden side gate of a Chinese courtyard house"),
    (("油纸伞", "伞"),
     "oil-paper umbrella prop visible if mentioned"),
    (("花轿",),  # fallback duplicate ignored by first-match
     ""),
)


def _prop_locks_for(text):
    blob = str(text or "")
    blob_l = blob.lower()
    hits = []
    seen = set()
    for keys, lock in _PROP_LOCKS:
        if not lock:
            continue
        if any((k.lower() in blob_l) or (k in blob) for k in keys):
            tag = keys[0]
            if tag in seen:
                continue
            seen.add(tag)
            hits.append(lock)
    return hits


_ENV_DIALOGUE_LINE = re.compile(
    r"^[\u4e00-\u9fffA-Za-z0-9_]{1,12}\s*[：:].+")
_ENV_ACTION_PEOPLE = re.compile(
    r"(走下来|跨下轿|抬脚|抬头看|蹲下|伸手摸|站直|直视|回头看|"
    r"自己走|门里出来|立在|撑伞立|攥紧|眼睛盯|出来一个人|有人咳|"
    r"眼睛落在|把鞋翻|凑近灯|把脚收回|抬手指向)")
_ENV_PERSON_LINE = re.compile(
    r"(出来一个人|有人咳|二十六岁|旧袍洗得|脚上一双|她|他|两人|苏小满|沈砚白|媒婆)")
_ENV_ASPECT_LABELS = (
    "布局", "建筑", "结构", "材质", "表面", "光照", "光线", "时段", "时间",
    "陈设", "道具", "氛围", "色调", "环境", "地点", "场景", "天气", "空间",
)
_ENV_KEEP = (
    "巷", "门", "院", "屋", "墙", "砖", "石", "雨", "夜", "灯", "轿", "帘",
    "桌", "床", "灶", "窗", "瓦", "檐", "缸", "苔", "光", "影", "陈设",
    "内", "外", "青", "破", "旧", "漏", "湿", "空镜", "无人", "漆",
)
# 可穿戴/人物随身物：不当场景道具主角
_WEARABLE_PROPS = {
    "红盖头", "盖头", "嫁衣", "布鞋", "伞", "油纸伞", "包袱",
}


def sanitize_env_desc(desc):
    """Keep environment/set-dressing only; drop dialogue and character action."""
    s = str(desc or "").strip()
    if not s:
        return ""
    parts = re.split(r"[；;]+", s)
    kept = []
    for p in parts:
        p = p.strip(" 。．. ")
        if not p:
            continue
        # 维度标签「布局：…」不是对白
        head0 = re.split(r"[：:]", p, 1)[0].strip() if ("：" in p or ":" in p) else ""
        if head0 and any(k == head0 or k in head0 for k in _ENV_ASPECT_LABELS):
            kept.append(p)
            continue
        if _ENV_DIALOGUE_LINE.match(p):
            continue
        if re.search(r"[\u4e00-\u9fff]{2,8}\s*[：:][^：:]{2,}", p):
            head = re.split(r"[：:]", p, 1)[0].strip()
            if 1 <= len(head) <= 8 and not any(
                    k == head or k in head for k in _ENV_ASPECT_LABELS):
                continue
        # drop person-centric crumbs even if they mention 屋/门
        if _ENV_PERSON_LINE.search(p) and _ENV_ACTION_PEOPLE.search(p):
            continue
        if re.search(r"(出来一个人|有人咳|二十六岁|旧袍|脚上一双布鞋|眼睛落在)", p):
            continue
        if _ENV_ACTION_PEOPLE.search(p):
            # keep pure env if action phrase is absent after removing short subject
            p2 = re.sub(
                r"^(?:苏小满|沈砚白|媒婆|她|他|两人)(?=抬|走|蹲|伸|站|回|看|听)",
                "", p).strip()
            if _ENV_ACTION_PEOPLE.search(p2):
                # only keep if remaining text is mostly env nouns without verbs of people
                env_only = re.sub(_ENV_ACTION_PEOPLE, "", p2)
                env_only = re.sub(r"(苏小满|沈砚白|媒婆|她|他)", "", env_only)
                env_only = env_only.strip(" ，,。．")
                if not env_only or not any(k in env_only for k in _ENV_KEEP):
                    continue
                p = env_only
            else:
                p = p2 or p
        # strip leftover names
        p = re.sub(r"(苏小满|沈砚白|媒婆)", "", p)
        p = re.sub(r"[，,]{2,}", "，", p).strip("，, ")
        if p:
            kept.append(p)
    out = "；".join(kept)
    out = re.sub(r"[；;]{2,}", "；", out).strip("；; ")
    return out



def filter_rich_scene_items(items, min_chars=None, min_aspects=3, drop_thin=False):
    """清洗后按丰富度过滤；drop_thin=True 时丢掉过粗项，否则原样返回并附 thin 名。

    返回 (kept_items, thin_names)。
    """
    cleaned = clean_scene_items(items)
    thin = missing_thin_scene_names(cleaned, min_chars=min_chars, min_aspects=min_aspects)
    if not drop_thin:
        return cleaned, thin
    thin_set = set(thin)
    kept = [it for it in cleaned if it.get("name") not in thin_set]
    return kept, thin


def clean_scene_items(items):
    """Sanitize desc + drop wearable props from scene plates."""
    out = []
    for it in items or []:
        name = str((it or {}).get("name") or "").strip()
        desc = sanitize_env_desc((it or {}).get("desc") or "")
        props = []
        for p in ((it or {}).get("props") or []):
            p = str(p or "").strip()
            if not p or p in _WEARABLE_PROPS:
                continue
            if p not in props:
                props.append(p)
        if not name:
            continue
        out.append({"name": name, "desc": desc, "props": props})
    return out


def sheet_prompt(scene, style="", hint="", suffix=SCENE_SUFFIX):
    """场景名 + 纯环境描述在前，再多维强化、道具锁、题材、风格、空镜约束。

    extract-calib：desc 先 sanitize_env_desc；禁止人物/对白进入场景图提示词。
    """
    name = str((scene or {}).get("name") or "").strip()
    desc = _strip_mood_segment(sanitize_env_desc((scene or {}).get("desc") or ""))
    bits = []
    if name and desc:
        bits.append("scene identity: %s — %s" % (name, desc))
    elif desc:
        bits.append(desc)
    elif name:
        bits.append("scene identity: %s" % name)
    for eb in enrich_scene_prompt_bits(name, desc):
        bits.append(eb)
    # 道具锁吃 name+desc
    for lock in _prop_locks_for("%s %s" % (name, desc)):
        bits.append(lock)
    for b in (hint, style, suffix):
        s = str(b or "").strip()
        if s:
            bits.append(s)
    _p = ", ".join(bits)
    try:
        for _w, _r in _SCENE_LIGHT_WORD_MAP:
            _p = _p.replace(_w, _r)
        _p = SCENE_REF_LIGHT_LOCK + ", " + _p
    except Exception:
        _p = ", ".join(bits)
    return _p


def sheet_rows(scenes, style="", hint="", suffix=SCENE_SUFFIX):
    """转成区二可吃的分镜行形态。"""
    rows = []
    for i, c in enumerate(scenes, 1):
        rows.append({
            "镜号": str(i),
            "画面提示词": sheet_prompt(c, style, hint, suffix),
            "台词": "",
            "时长": "4.0",
            "运镜": "固定",
            "_name": c.get("name") or ("场景%d" % i),
        })
    return rows


def establishing_prompt_boost(zh_prompt, has_people=False):
    """给空镜/建立镜头的区二英文/中文提示追加道具与无人约束（编排侧可调用）。"""
    zh = str(zh_prompt or "")
    if has_people:
        return ""
    bits = []
    for lock in _prop_locks_for(zh):
        bits.append(lock)
    if any(k in zh for k in ("空镜", "远景", "建立", "无人", "花轿", "巷")):
        bits.append(
            "establishing shot, environment plate, key props sharp, "
            "absolutely no people no faces no portrait"
        )
    return ", ".join(bits)


# ── P1-3：场景自动提取 + 轻量道具槽 ────────────────────────────
# 目标：从剧本/场标列出场景清单（可喂 scenesheet / settings.scenes），
#       并带上轻量道具槽，供 shots_meta.props / autobind 下游使用。
# 不做完整道具库；不改 CSV 五列。

_PROP_SUFFIX_RE = re.compile(
    r"(?:\|?\s*道具\s*[：:]\s*|\|\s*props?\s*[：:]\s*)(?P<props>.+)$",
    re.I)
_HEADING_RE = re.compile(r"^[【\[]\s*(?P<body>[^】\]]+)[】\]]\s*$")
# 常见场标：1-1 夜/外 沈府 后巷小门 / 第一场 日 内 客厅
_HEADING_BODY_RE = re.compile(
    r"^(?:第?\d+[-–—]?\d*\s*)?"
    r"(?:夜|日|晨|昏|晚|凌晨|黄昏|清晨)?\s*"
    r"(?:[/／]\s*)?"
    r"(?:外|内|室外|室内)?\s*"
    r"(?P<place>.+?)\s*$"
)

#: 轻量道具词典（命中即入 props；与 _PROP_LOCKS 键对齐，可扩展）
_LIGHT_PROP_LEXICON = (
    "花轿", "旧花轿", "轿帘", "轿顶", "红盖头", "盖头", "嫁衣",
    "灯笼", "红灯笼", "油纸伞", "伞", "破缸", "布鞋", "小门", "侧门",
    "角门", "青砖", "包袱", "婚书", "铜镜", "蜡烛", "香炉", "桌案",
)


def parse_props_list(text):
    """「花轿、灯笼」/逗号/顿号 → 保序去重 list。"""
    raw = str(text or "").strip()
    if not raw:
        return []
    parts = re.split(r"[,，、;/；\|]+", raw)
    out = []
    for p in parts:
        p = p.strip().strip("。．. ")
        if p and p not in out and len(p) <= 16:
            out.append(p)
    return out


def split_desc_props(desc):
    """描述里拆出「｜道具：…」后缀。返回 (desc_wo_props, props_list)。"""
    s = str(desc or "").strip()
    m = _PROP_SUFFIX_RE.search(s)
    if not m:
        return s, []
    core = s[:m.start()].rstrip(" ｜|")
    return core.strip(), parse_props_list(m.group("props"))


def infer_props_from_text(text, extra=None):
    """子串撞轻量词典 + 额外候选；长词优先。"""
    blob = str(text or "")
    if not blob:
        return []
    cands = list(_LIGHT_PROP_LEXICON)
    for x in (extra or []):
        x = str(x or "").strip()
        if x and x not in cands:
            cands.append(x)
    ordered = sorted(cands, key=lambda n: (-len(n), n))
    hits = []
    for n in ordered:
        if n and n in blob and n not in hits:
            hits.append(n)
    return hits[:8]


def format_scene_line(name, desc="", props=None):
    """写成 scenesheet.parse_scenes 可吃的一行；道具挂后缀。"""
    name = str(name or "").strip()
    desc = str(desc or "").strip()
    props = [str(p).strip() for p in (props or []) if str(p or "").strip()]
    # 去重保序
    seen = set()
    props2 = []
    for p in props:
        if p not in seen:
            seen.add(p)
            props2.append(p)
    if not name:
        return ""
    if props2:
        tail = "｜道具：" + "、".join(props2)
        if desc:
            return "%s：%s%s" % (name, desc, tail)
        return "%s：%s" % (name, tail.lstrip("｜"))
    if desc:
        return "%s：%s" % (name, desc)
    return name


def scene_items_from_lines(text):
    """「名：描述｜道具：…」→ [{name, desc, props}]（保序）。"""
    items = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^[-*•\d]+[.．)、]\s*", "", line).strip()
        # extract-calib：兼容「场景名：地名｜环境｜道具：…」
        if line.startswith("场景名：") or line.startswith("场景名:"):
            line = re.sub(r"^场景名\s*[：:]", "", line).strip()
        m_pipe = re.match(r"^([^｜|:：]{1,16})\s*[｜|]\s*(.+)$", line)
        if m_pipe:
            line = m_pipe.group(1).strip() + "：" + m_pipe.group(2).strip()
        if "：" not in line and ":" not in line:
            # 纯名
            name = line.strip()
            if 1 <= len(name) <= 16:
                items.append({"name": name, "desc": "", "props": []})
            continue
        line = line.replace(":", "：", 1)
        name, rest = line.split("：", 1)
        name = name.strip().strip("【】[]（）()")
        name = re.sub(r"\s+", "", name)  # LLM 常输出「沈府 后巷小门」
        desc, props = split_desc_props(rest.strip())
        # 去掉模型偶发的空道具尾巴「｜」
        desc = desc.strip(" ｜|")
        if not props:
            props = infer_props_from_text("%s %s" % (name, desc))
        else:
            # 补词典命中（LLM 常漏花轿等）
            for p in infer_props_from_text("%s %s" % (name, desc)):
                if p not in props:
                    props.append(p)
        if not name or len(name) > 16 or name in ("场景名", "地点", "环境"):
            continue
        desc = sanitize_env_desc(desc)
        items.append({"name": name, "desc": desc, "props": props})
        if len(items) >= 12:
            break
    return items


def lines_from_scene_items(items):
    lines = []
    for it in items or []:
        ln = format_scene_line(it.get("name"), it.get("desc"), it.get("props"))
        if ln:
            lines.append(ln)
    return lines


def _place_from_heading_body(body):
    """从场标 body 抽出地点名。

    例：`1-1 夜/外 沈府 后巷小门` → `沈府后巷小门`
        `夜 内 沈府后院三间屋` → `沈府后院三间屋`
    """
    body = str(body or "").strip()
    if not body:
        return ""
    # 镜号 / 集场号（先剥 1-1，再剥「第3场」；避免第?\d+ 先吃掉首位）
    body = re.sub(r"^\d+\s*[-–—]\s*\d+\s*", "", body).strip()
    body = re.sub(r"^第?\d+\s*[集幕场句]\s*[:：]?\s*", "", body).strip()
    # 反复剥时空标签（夜/外、日 内 …）
    for _ in range(4):
        n = re.sub(
            r"^(夜|日|晨|昏|晚|凌晨|黄昏|清晨)"
            r"(?:\s*[/／]\s*(?:外|内|室外|室内))?\s*",
            "", body).strip()
        n = re.sub(r"^(外|内|室外|室内)\s*", "", n).strip()
        n = re.sub(r"^[/／]\s*", "", n).strip()
        if n == body:
            break
        body = n
    # 地点名去掉空白，便于撞名与文件 stem
    place = re.sub(r"\s+", "", body).strip(" -—_|/／")
    if len(place) > 16:
        place = place[:16]
    return place


def structured_parse_scenes(script_text, max_scenes=8):
    """无 LLM 兜底：从剧本场标【…】/ [场景] 抽场景 + 邻近道具。

    返回 [{name, desc, props}]。desc 取场标后至多 2 行动作描写（截断）。
    """
    text = str(script_text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return []
    lines = text.split("\n")
    found = []  # (name, desc_bits, props)
    order = []
    i = 0
    while i < len(lines):
        raw = lines[i].strip()
        m = _HEADING_RE.match(raw)
        if not m:
            i += 1
            continue
        place = _place_from_heading_body(m.group("body"))
        if not place or len(place) < 2:
            i += 1
            continue
        # 往后扫最多 6 行非场标，攒描述与道具
        bits = []
        blob = place
        j = i + 1
        while j < len(lines) and len(bits) < 8:
            nxt = lines[j].strip()
            if _HEADING_RE.match(nxt):
                break
            if not nxt or nxt.startswith("#"):
                j += 1
                continue
            blob += "\n" + nxt
            # extract-calib：对白行只撞道具，不进环境描述
            core = nxt.lstrip("△▲ ").strip()
            if _ENV_DIALOGUE_LINE.match(core) or re.match(
                    r"^[^：:]{1,12}[：:]", core):
                j += 1
                continue
            # 人物动作/描写一律不进场景板（即使含门窗屋）
            if re.search(r"(出来一个人|有人咳|二十六岁|旧袍洗得|脚上一双|眼睛落在|把鞋翻|自己走下来|跨下轿|抬脚进去|伸手摸|他把脚|他指了指|镜头推近|苏小满|沈砚白|媒婆)", core):
                j += 1
                continue
            if _ENV_ACTION_PEOPLE.search(core):
                j += 1
                continue
            bits.append(core)
            j += 1
            if sum(len(x) for x in bits) > 280:
                break
        props = infer_props_from_text(blob)
        desc = sanitize_env_desc("；".join(bits)[:360])
        if place not in order:
            order.append(place)
            found.append({"name": place, "desc": desc, "props": props})
        else:
            # 合并道具
            idx = order.index(place)
            cur = found[idx]
            for p in props:
                if p not in cur["props"]:
                    cur["props"].append(p)
            if not cur["desc"] and desc:
                cur["desc"] = desc
        i = j if j > i else i + 1
        if len(found) >= max_scenes:
            break
    return found[:max_scenes]



def polish_scene_desc(name, desc, props=None):
    """按小云雀空镜板标准，把过粗场景描述自动加细成五段环境板。

    已够细则原样（sanitize）返回；禁止写入人物/对白。
    """
    name = str(name or "").strip()
    raw = str(desc or "").strip()
    props = [str(p).strip() for p in (props or []) if str(p or "").strip()]
    if raw and not is_thin_scene_desc(raw):
        return sanitize_env_desc(raw)

    blob = "%s %s %s" % (name, raw, " ".join(props))
    cues = sanitize_env_desc(raw)

    # 时段
    if re.search(r"雨夜", blob):
        time_label = "雨夜"
    elif re.search(r"晨|清晨", blob):
        time_label = "清晨"
    elif re.search(r"昏|黄昏|傍晚", blob):
        time_label = "黄昏"
    elif re.search(r"(日间|正午|白天|日\s*内|日\s*外)", blob) and not re.search(r"夜", blob):
        time_label = "日间"
    elif re.search(r"夜|晚|午夜", blob):
        time_label = "夜内"
    else:
        time_label = "夜内" if ("夜" in name or "夜" in cues) else "日间"

    is_kitchen = bool(re.search(r"灶|厨|外间", name + cues))
    is_yard = bool(re.search(r"后院|院落|天井|院子", name + cues))
    is_alley = bool(re.search(r"巷|小门|侧门|角门|后巷", name + cues))
    is_hall = bool(re.search(r"堂屋|正房|厅堂|大厅", name + cues))
    is_three = bool(re.search(r"三间", name + cues))
    is_bridal = bool(re.search(r"花轿|喜堂|洞房|婚", name + cues + " ".join(props)))

    # 布局
    if is_kitchen and (is_three or is_yard):
        layout = (
            "布局与建筑：沈府后院三间屋外间灶房单开间，土灶贴后墙、烟道沿山墙上行，"
            "一侧小门通后院青砖甬道，纸窗对灶口，梁柱低矮进深浅"
        )
    elif is_kitchen:
        layout = (
            "布局与建筑：外间灶房单开间，土灶贴后墙、烟道上行，侧门通院，"
            "纸窗对灶口，梁柱低矮、进深浅窄"
        )
    elif is_alley:
        layout = (
            "布局与建筑：窄巷夹道一线天，一侧角门/小门嵌墙，青砖甬道纵深延伸，"
            "墙根堆杂物，尽端隐约见院落轮廓"
        )
    elif is_hall or is_three:
        layout = (
            "布局与建筑：三间正房一字排开，明间堂屋、次间厢房，灰瓦屋檐前伸，"
            "青砖甬道通向门槛，两侧廊道围合"
        )
    elif is_yard:
        layout = (
            "布局与建筑：后院院落四面墙围合，正房与厢房环抱，青砖甬道穿院，"
            "角落设杂物间与柴房，门窗面向院心"
        )
    else:
        layout = (
            "布局与建筑：%s空间层次分明，门窗墙体与通道关系清楚，"
            "建筑轮廓可读、进深与开间可辨" % (name or "场景")
        )

    # 材质：保留原文线索
    mats = []
    if re.search(r"青砖", blob):
        mats.append("青砖地面潮湿反光、砖缝积灰")
    if re.search(r"灰瓦|瓦", blob):
        mats.append("灰瓦屋檐倾斜、瓦片错落")
    if re.search(r"夯土|黄土|墙", blob):
        mats.append("夯土墙皮剥落露黄土")
    if re.search(r"木|门框|窗", blob):
        mats.append("朽木门框掉漆、纸窗发黄破损")
    if is_kitchen:
        mats.append("灶台烟熏发黑、锅膛结炭")
    if not mats:
        mats = ["青砖与夯土墙交错，木质构件斑驳掉漆，地表潮湿磨损"]
    material = "材质与表面：" + "，".join(mats[:4])

    # 光照
    if "余火" in blob or "灶火" in blob or is_kitchen:
        light = (
            "光照与时段：%s，灶口余火橘红微亮，冷月光/天光从破窗斜入，"
            "明暗硬切、地面拉出短影" % time_label
        )
    elif time_label in ("夜内", "雨夜"):
        light = (
            "光照与时段：%s，主光为冷月光与远处微弱灯火，阴影深重，"
            "墙面只留窄条反光" % time_label
        )
    elif time_label == "黄昏":
        light = (
            "光照与时段：黄昏暖橘斜光从侧方打入，长影铺地，高处渐转冷蓝"
        )
    else:
        light = (
            "光照与时段：%s，主光方向明确，受光面与背光面对比清楚，"
            "环境光柔和不漂白" % time_label
        )

    # 陈设
    prop_bits = []
    for p in props:
        if p and p not in prop_bits and p not in ("青砖",):  # 青砖是材质不是陈设
            prop_bits.append(p)
    for key, label in (
        ("土灶", "土灶余烬"), ("灶", "土灶余烬"), ("破缸", "破缸堵墙角"),
        ("案几", "空案几"), ("花轿", "花轿停靠"), ("灯笼", "熄灯笼挂墙"),
        ("柴", "柴堆靠墙"), ("草", "干草把"), ("水", "水桶与水缸"),
    ):
        if re.search(key, blob) and label not in prop_bits:
            prop_bits.append(label)
    if is_kitchen:
        for lab in ("土灶余烬", "灶边破缸", "空案几", "柴堆靠墙"):
            if lab not in prop_bits:
                prop_bits.append(lab)
    if is_alley and not prop_bits:
        prop_bits = ["墙根杂物", "石阶门槛", "半掩角门"]
    if is_bridal and "花轿停靠" not in prop_bits:
        prop_bits.append("花轿停靠")
    if not prop_bits:
        prop_bits = ["固定陈设疏落", "关键道具位置明确"]
    furnishing = "陈设道具：" + "、".join(prop_bits[:6])

    # 氛围
    if re.search(r"压抑|阴冷|死气|破败|荒凉", blob):
        mood = "氛围色调：压抑阴冷、死气沉沉、穷苦破败的灰冷调"
    elif re.search(r"喜|婚|暖", blob):
        mood = "氛围色调：喜庆中带着压抑的旧宅冷暖对照"
    elif time_label in ("夜内", "雨夜"):
        mood = "氛围色调：清冷压抑、灰蓝暗调、空镜无人"
    else:
        mood = "氛围色调：冷静克制、色调统一、空镜无人"

    # 若原文有可用短句，夹进陈设或材质补一句
    extra = ""
    if cues and len(re.findall(r"[\u4e00-\u9fff]", cues)) >= 6:
        # 避免整段重复；只当补充
        if cues not in layout and cues not in material:
            extra = "；细节：" + cues[:40]

    parts = [layout, material, light, furnishing, mood]
    out = "；".join(parts) + extra
    out = sanitize_env_desc(out)
    # 保底：若仍被判定过粗（极少），硬拼一段标准灶房/院落板
    if is_thin_scene_desc(out):
        out = (
            "布局与建筑：%s空间开间与通道清楚，门窗墙体结构可读；"
            "材质与表面：青砖地面潮湿、夯土墙剥落、木质构件斑驳；"
            "光照与时段：%s，主光方向明确、明暗对比清楚；"
            "陈设道具：%s；"
            "氛围色调：压抑清冷、空镜无人"
            % (name or "场景", time_label, "、".join(prop_bits[:4]) or "固定陈设")
        )
        out = sanitize_env_desc(out)
    return out


def polish_scene_items(items, force=False):
    """对 items 中过粗（或 force）条目自动加细。返回 (items, polished_names)。"""
    out = []
    polished = []
    for it in items or []:
        name = str((it or {}).get("name") or "").strip()
        desc = str((it or {}).get("desc") or "").strip()
        props = list((it or {}).get("props") or [])
        if not name:
            continue
        need = force or is_thin_scene_desc(desc)
        if need:
            new_desc = polish_scene_desc(name, desc, props)
            if new_desc != desc:
                polished.append(name)
            desc = new_desc
        out.append({"name": name, "desc": desc, "props": props})
    return out, polished


def polish_scenes_text(text, force=False):
    """多行「名：描述｜道具」文本 → 加细后文本 + polished_names。"""
    items = scene_items_from_lines(text)
    items, polished = polish_scene_items(items, force=force)
    return "\n".join(lines_from_scene_items(items)), polished


def merge_scene_items(primary, secondary, max_scenes=8):
    """合并两路结果。

    - primary 非空：以 primary 为准，补同名/模糊同名的 desc/props；场标里多出的干净地名可追加（LLM 漏场时兜底）。
    - primary 空：退回 secondary。
    """
    def _norm(it):
        return {
            "name": str((it or {}).get("name") or "").strip(),
            "desc": str((it or {}).get("desc") or "").strip(),
            "props": [str(p).strip() for p in ((it or {}).get("props") or []) if str(p or "").strip()],
        }

    def _enrich(dst, src):
        # 优先保留更丰富的描述（避免场标短句盖住 LLM/加细结果，也允许短句被富描述升级）
        sd, dd = src.get("desc") or "", dst.get("desc") or ""
        if sd and (not dd or (is_thin_scene_desc(dd) and not is_thin_scene_desc(sd))):
            dst["desc"] = sanitize_env_desc(sd)
        elif dd:
            dst["desc"] = sanitize_env_desc(dd)
        for p in src.get("props") or []:
            if p and p not in dst["props"]:
                dst["props"].append(p)

    prim = [_norm(it) for it in (primary or []) if _norm(it)["name"]]
    sec = [_norm(it) for it in (secondary or []) if _norm(it)["name"]]
    if not prim:
        return sec[:max_scenes]
    by_name = {it["name"]: it for it in prim}
    out = list(prim)
    for s in sec:
        sn = s["name"]
        hit = by_name.get(sn)
        if not hit:
            for pn, pit in by_name.items():
                if sn in pn or pn in sn:
                    hit = pit
                    break
        if hit:
            _enrich(hit, s)
        else:
            # LLM 漏场时，用场标解析补上新场景
            if len(out) < max_scenes:
                out.append(s)
                by_name[sn] = s
    return out[:max_scenes]
