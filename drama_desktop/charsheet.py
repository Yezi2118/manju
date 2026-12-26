"""角色定妆照生成 —— 从「角色设定」文本一键出定妆照。

═══ 为什么需要这个模块 ═══════════════════════════════════════════════

以前整条链的入口是 ComfyUI 里的「漫剧·03 定妆照提示词」节点：
它**只拼一段提示词文本**，真正出图还得手工接
CheckpointLoader → CLIPTextEncode → KSampler → VAEDecode → SaveImage。
桌面端界面里则完全没有「生成定妆照」的入口，只有「上传」。

用户的实际诉求是：「我写了角色设定，帮我把它画成定妆照」。
所以这里补上自动化：解析角色设定 → 拼六段式提示词 → 走**现有的出图通道**
（与区二逐镜出图同一条链路，云端 / 本地 / 直连 / 远端都能用）→ 落盘到
`<剧集>/character/`，并登记到参考素材库。

⚠️ 刻意不重写一套采样参数：出图通道由 `img_channel()` 统一裁决，
   这里只负责「把角色描述变成一条能画的分镜行」再交给区二同款管线。
   重写一套 = 模型/步数/比例会在两条链上分叉（本项目反复踩过的坑）。
"""

import os
import re

#: 角色设定行的分隔特征：`苏小满：……` / `苏小满: ……` / `1. 苏小满 —— ……`
_LINE_HEAD = re.compile(
    r"^\s*(?:[-*·•]\s*|\d+[.、)]\s*)?"
    r"(?P<name>[^：:，,。\s][^：:，,。\n]{0,15}?)"
    r"\s*(?:[：:]|——|--)\s*"
    r"(?P<desc>.+?)\s*$")

def parse_characters(text):
    """把「角色设定」多行文本拆成 [{name, desc, looks?}].

    只认「名字 + 分隔符 + 描述」的主行；不合格式的行跳过而不是猜。
    多时空妆造子行（·出嫁：… / - 逃亡：…）挂到上一角色的 looks 列表，
    定妆出图仍用主 desc；looks 供后续一等公民 UI / 提取钩子使用。
    """
    out = []
    look_sub = re.compile(
        r"^\s*[·•\-]\s*(?P<era>[^：:]{1,16})\s*[：:]\s*(?P<ldesc>.+?)\s*$")
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        sub = look_sub.match(line)
        if sub and out:
            era = (sub.group("era") or "").strip()
            ld = (sub.group("ldesc") or "").strip()
            if era and ld:
                out[-1].setdefault("looks", []).append({"era": era, "desc": ld})
            continue
        m = _LINE_HEAD.match(line)
        if not m:
            continue
        name = m.group("name").strip(" 　·-—")
        desc = m.group("desc").strip()
        if not name or not desc:
            continue
        # 名字里带句读说明这行不是「名字：描述」
        if len(name) > 12:
            continue
        out.append({"name": name, "desc": desc, "looks": []})
    return out


#: age extract (`26岁` / `二十六岁`)
_AGE = re.compile(r"(\d{1,2})\s*岁|([一二三四五六七八九十两]{1,3})岁")

_CN_NUM = {"零":0,"一":1,"二":2,"两":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8,"九":9,"十":10}

def _cn_age_to_int(s):
    s = (s or "").strip()
    if not s: return None
    if s.isdigit(): return int(s)
    if s == "十": return 10
    if s.startswith("十"):
        rest = _CN_NUM.get(s[1:]); return 10+rest if rest is not None else None
    if s.endswith("十"):
        head = _CN_NUM.get(s[:-1]); return head*10 if head is not None else None
    if "十" in s:
        a,b = s.split("十",1); hi=_CN_NUM.get(a); lo=_CN_NUM.get(b) if b else 0
        if hi is None or lo is None: return None
        return hi*10+lo
    return _CN_NUM.get(s)

def _age_phrase(desc):
    m = _AGE.search(str(desc or ""))
    if not m: return ""
    n = int(m.group(1)) if m.group(1) else _cn_age_to_int(m.group(2))
    if not n or n<1 or n>99: return ""
    return "%d-year-old" % n

_ANCIENT_LOCK = (
    "ancient Chinese period character portrait, traditional hanfu costume, "
    "historical China Ming-Qing vernacular dress, NOT modern western evening gown, "
    "NOT wedding dress photoshoot, NOT glasses fashion portrait, "
    "full-body standing on plain background, entire figure head to feet visible, "
    "not a cropped 3/4 portrait that hides or shortens the legs"
)
_ANCIENT_MARKERS = (
    "古言","古装","汉服","穿越","宫廷","江湖","仙侠","武侠",
    "红嫁衣","花嫁","花轿","盖头","ancient","hanfu","period",
)

# 定妆照身材比例锁：长袍/汉服易把下肢画短，每条 sheet prompt 必须显式约束。
_CHIBI_MARKERS = ("Q版", "三头身")

def is_chibi_style(*parts):
    """画风是否明确要求 Q版三头身（否定说法不算）。"""
    blob = " ".join(str(p or "") for p in parts)
    if not blob.strip():
        return False
    low = blob.lower()
    if any(k in low for k in ("not chibi", "no chibi", "anti-chibi", "anti chibi", "not-chibi")):
        if any(k in blob for k in _CHIBI_MARKERS):
            return True
        return False
    if any(k in blob for k in _CHIBI_MARKERS):
        return True
    import re as _re
    return bool(_re.search(r"(?<![A-Za-z])chibi(?![A-Za-z])", blob, _re.I))


_PROPORTION_LOOK_PHRASE = (
    "成年全身站姿约七八头身，腿长约占身高一半或略长，胯线高度正确，不拉长上身；"
    "长袍汉服须显现正确腿长，衣摆及踝，勿画成短腿圆柱或下肢过短"
)
_CHIBI_LOOK_PHRASE = "Q版三头身比例，头大身短，肢体圆润可爱"

_PROPORTION_LOCK = (
    "full-body standing character reference sheet, anatomically correct adult proportions, "
    "about 7 to 8 heads tall, legs occupy roughly half or slightly more of the total height, "
    "crotch and hip line at the correct height, natural torso length not elongated, "
    "head, shoulders, arms, waist and legs consistent, "
    "long robes or hanfu must not visually shorten the legs: "
    "show correct leg length under or through the garment, hem at the ankles, "
    "not a short-legged column, no dwarf or stumpy lower body, not chibi"
)
_CHIBI_PROPORTION_LOCK = (
    "full-body standing Q-version chibi character, three-heads-tall stylized proportions as requested, "
    "consistent cute chibi anatomy, not realistic 7-8 heads tall adult body"
)
_PROPORTION_NEGATIVE = (
    "short legs, stumpy legs, long torso, short lower body, dwarf proportions, "
    "chibi, three-heads-tall, disproportionate body, elongated torso, legs too short, "
    "robe hiding short legs, column-like lower body, crotch too low, hips too low, "
    "incorrect anatomy, stubby limbs"
)
_CHIBI_NEGATIVE = (
    "realistic 7-8 heads adult proportions, elongated realistic legs, fashion model height, "
    "photoreal adult anatomy"
)


def _append_proportion_look(text, name="", genre="", style=""):
    """把身材比例短语补进 LOOK 正文（已有则跳过）。"""
    out = str(text or "").strip()
    if is_chibi_style(name, out, genre, style):
        if "三头身" not in out and "Q版" not in out:
            out = (out.rstrip("，, ") + "，" + _CHIBI_LOOK_PHRASE) if out else _CHIBI_LOOK_PHRASE
    else:
        if "七八头身" not in out and "7-8头身" not in out and "七头身" not in out:
            out = (out.rstrip("，, ") + "，" + _PROPORTION_LOOK_PHRASE) if out else _PROPORTION_LOOK_PHRASE
    return out

# P1-7 supporting-role aura locks (媒婆等定妆气质)
_ROLE_AURA = (
    (("媒婆","媒人","matchmaker"),
     "(middle-aged Chinese matchmaker auntie 45 years old:1.55), (mature woman in her forties:1.4), plump matronly figure, soft facial wrinkles, slightly double chin, round cheerful face, shrewd warm smile, traditional jacket-skirt (aoqun), headscarf or ornate hairpin, vernacular Ming-Qing matchmaker look, NOT young beauty, NOT idol face, NOT slim teenage girl, NOT glamorous actress, NOT bridal gown, NOT 20s woman"),
    (("婆婆","岳母","老太太","老妇人","老妇"),
     "(elderly Chinese matron:1.3), aged face with soft wrinkles, grey-streaked hair in bun, plain traditional jacket-skirt, NOT young woman, NOT glamorous makeup"),
    (("公公","岳父","老爷","员外"),
     "(middle-aged or elderly Chinese patriarch:1.25), traditional robe and hat, dignified bearing, NOT young idol actor"),
    (("丫鬟","婢女","侍女","小丫鬟"),
     "(young Chinese maidservant:1.2), simple hair bun, plain servant hanfu, modest posture, NOT noble lady, NOT red bridal gown, NOT heavy jewelry"),
    (("管家","家丁","仆役","小厮"),
     "(Chinese male steward or manservant:1.2), plain traditional robe, respectful posture, practical hair, NOT glamorous young master"),
    (("街坊","邻人","路人甲","路人乙","看客"),
     "(ordinary Ming-Qing vernacular townsfolk:1.15), everyday clothing, NOT protagonist glamour lighting"),
)

def _needs_ancient_lock(hint="", desc=""):
    blob = ("%s %s" % (hint or "", desc or "")).lower()
    for m in _ANCIENT_MARKERS:
        if m.lower() in blob: return True
    return False

def _role_aura_lock(char):
    name = str((char or {}).get("name") or "")
    desc = str((char or {}).get("desc") or "")
    blob = name + " " + desc
    for markers, lock in _ROLE_AURA:
        for mk in markers:
            if mk in blob: return lock
    return ""

def _role_default_age(char):
    """When desc has no explicit age, force a role-typical age phrase (媒婆 etc.)."""
    name = str((char or {}).get("name") or "")
    desc = str((char or {}).get("desc") or "")
    blob = name + " " + desc
    if _age_phrase(desc):
        return ""
    if "中年" in desc or "半老" in desc:
        return "middle-aged woman, about 45 years old"
    if "老年" in desc or "年迈" in desc:
        return "elderly woman, about 60 years old"
    if any(k in desc for k in ("年轻", "少女", "少年")):
        return ""
    rules = (
        (("媒婆", "媒人", "matchmaker"), "45-year-old middle-aged Chinese woman, mature auntie"),
        (("婆婆", "岳母", "老太太", "老妇人", "老妇"), "60-year-old elderly Chinese matron"),
        (("公公", "岳父", "老爷", "员外"), "55-year-old middle-aged Chinese man"),
        (("管家",), "50-year-old Chinese steward"),
    )
    for markers, phrase in rules:
        for mk in markers:
            if mk in blob:
                return phrase
    return ""


def sheet_negative(char=None, style="", hint=""):
    """Extra negatives for look bible: supporting-role anti-young, plus anatomy."""
    base = (
        "young girl, teenage, idol face, glamorous makeup, fashion model, "
        "modern clothing, western evening gown, wedding dress photoshoot, "
        "glasses, selfie, blurry, low quality, extra people, busy background"
    )
    name = str((char or {}).get("name") or "")
    desc = str((char or {}).get("desc") or "")
    blob = name + " " + desc
    if any(k in blob for k in ("媒婆", "媒人", "matchmaker", "婆婆", "老太太", "老妇")):
        base += (
            ", young beauty, 20-year-old, slim teenage girl, bridal red gown, "
            "hanfu goddess, flawless skin no wrinkles, V-shaped face influencer"
        )
    if is_chibi_style(name, desc, style, hint):
        base += ", " + _CHIBI_NEGATIVE
    else:
        base += ", " + _PROPORTION_NEGATIVE
    return base



# ── extract-calib：定妆 LOOK 清洗（禁止剧情/对白混入角色设定）────────
_LOOK_PLOT_PATTERNS = [
    re.compile(p, re.I) for p in (
        r"(?:因|因为)[^，,。；;]{0,24}(?:抵债|抵账|卖[^，,。]{0,10}|抵[^，,。]{0,8})",
        r"(?:爹|父|母|娘|家人?)[^，,。；;]{0,36}(?:欠|债|卖|牢|银两|两银)",
        r"(?:欠|抵)[^，,。；;]{0,16}(?:两|银)",
        r"领[^，,。；;]{0,20}到[^，,。；;]{0,24}",
        r"(?:把她|将她|把她卖|卖给|卖到)[^，,。；;]{0,24}",
        r"(?:对白|台词|说道|喊道|问道|答道)[^，,。；;]{0,20}",
        r"(?:走进|走下|跨下|抬脚|抬头看|蹲下|伸手|站直|直视|回头看|自己走)[^，,。；;]{0,30}",
    )
]
_LOOK_DIALOGUE_CHUNK = re.compile(
    r"(?:^|[，,；;。])\s*[\u4e00-\u9fffA-Za-z0-9_]{1,12}\s*[：:]\s*[^，,；;。]+")
_LOOK_KEEP_HINTS = (
    "岁", "袍", "衣", "裙", "衫", "髻", "发", "冠", "钗", "巾", "伞", "鞋", "袖",
    "盖头", "嫁衣", "凤冠", "霞帔", "汉服", "褙子", "青灰", "磨毛", "布鞋",
    "中年", "年轻", "老年", "妇人", "书生", "新娘", "媒婆", "气质", "五官",
    "身形", "消瘦", "清瘦", "丰腴", "圆脸", "禁止", "勿", "脸", "眉", "眼",
)


def sanitize_look_desc(desc):
    """Strip plot/dialogue/scene-action; keep face/clothes/hair/accessories/age vibe."""
    s = str(desc or "").strip()
    if not s:
        return ""
    parts = re.split(r"[，,；;、]+", s)
    kept = []
    for p in parts:
        p = p.strip(" 。．. ")
        if not p:
            continue
        if _LOOK_DIALOGUE_CHUNK.match("," + p) or re.match(
                r"^[\u4e00-\u9fffA-Za-z0-9_]{1,12}\s*[：:]", p):
            continue
        if any(pat.search(p) for pat in _LOOK_PLOT_PATTERNS):
            continue
        if re.search(r"(抵债|三百两|卖了|领到|后门|正门|牢里|祠堂|抵到)", p):
            if not any(h in p for h in _LOOK_KEEP_HINTS):
                continue
        kept.append(p)
    out = "，".join(kept)
    out = re.sub(r"[，,]{2,}", "，", out).strip("，, ")
    return out


def format_character_line(name, desc=""):
    name = str(name or "").strip()
    desc = sanitize_look_desc(desc)
    if not name:
        return ""
    return ("%s：%s" % (name, desc)) if desc else name


def clean_character_lines(text):
    """Parse + sanitize 「名：描述」多行；供提取后处理与设定框自愈。"""
    lines = []
    for c in parse_characters(text):
        ln = format_character_line(c.get("name"), c.get("desc"))
        if ln and "：" in ln:
            lines.append(ln)
    return "\n".join(lines)




# ── LOOK 完整性 / 结构化字段（提取与 UI 共用语义）────────────────
_TRUNC_TAIL = re.compile(
    r"(?:[，,、；;：:\s])?(?:"
    r"眉|眼|发|髻|衣|裙|袍|衫|袖|鞋|帽|冠|钗|脸|颊|唇|鼻|肩|腰|手|足|"
    r"身|形|色|光|质|感|年|岁|约"
    r")$")
_FIELD_PATS = {
    "age": re.compile(r"((?:约)?(?:[一二三四五六七八九十两]{2,6}|\d{1,2})(?:至|到)?(?:[一二三四五六七八九十两]{0,4}|\d{0,2})?\s*岁(?:上下|左右|感)?|二十岁上下|年轻女子|少年|少女|中年|老年)"),
    "body": re.compile(r"((?:身形|体态|身材|体型)[^，,；;。]{2,24}|清瘦利落|肩背挺直|丰腴|消瘦|高挑|娇小)"),
    "face": re.compile(r"((?:面庞|五官|眉眼)[^，,；;。]{1,24}|(?:眉毛|凤眼|杏眼|长眉)[^，,；;。]{0,16})"),
    "hair": re.compile(r"((?:黑发|长发|短发|散发|发髻|高髻|双髻|鬓发|辫|头饰|发饰|钗|冠)[^，,；;。]{0,20})"),
    "outfit": re.compile(r"([^，,；;。]{0,10}(?:嫁衣|盖头|斗篷|长袍|布裙|布鞋|汉服|袄裙|褙子|霞帔|衣衫|粗布|布衣|短打|铠甲|盔甲|战袍|披风|绣鞋|草鞋|鞋履|配饰|腰带|玉佩|襦裙|深衣|官服|袈裟|僧袍|短褐|装束|着装|身着|服装|盔|甲|袍|衫|裙|袄|褂|履|靴)[^，,；;。]{0,28})"),
}


def is_truncated_look_desc(desc):
    """描写是否像被截断（句中切断、过短、或以未完成词收尾）。"""
    s = str(desc or "").strip().rstrip("。．.;；,，、 ")
    if not s:
        return True
    if len(s) < 12:
        return True
    # 以常见外貌词根突然结束且无后续修饰 → 截断
    if _TRUNC_TAIL.search(s) and not re.search(r"[。！!？?…]$", str(desc or "").strip()):
        # 若尾词已带完整短语（如「眉眼细长」）则不算截断
        tail = s[-6:]
        if re.search(r"(眉眼|眉毛|秀眉|长眉|凤眼|杏眼|黑发|发髻|嫁衣|盖头|布鞋|长袍)$", s):
            return False
        if _TRUNC_TAIL.search(s):
            # 「面庞清秀，眉」这类：尾字是词根且前有逗号
            if re.search(r"[，,、]\s*[\u4e00-\u9fff]{1,2}$", s):
                return True
    return False


def structure_look_fields(desc):
    """从自由描写里尽量抽出 age/body/face/hair/outfit（缺的为空）。"""
    s = str(desc or "").strip()
    out = {k: "" for k in ("age", "body", "face", "hair", "outfit")}
    if not s:
        return out
    for k, pat in _FIELD_PATS.items():
        m = pat.search(s)
        if m:
            out[k] = m.group(1).strip(" ，,")
    return out


def format_structured_look(fields, fallback=""):
    """把结构化字段拼回一句完整 LOOK；缺字段时回落 fallback。"""
    f = fields or {}
    bits = []
    for k in ("age", "body", "face", "hair", "outfit"):
        v = str(f.get(k) or "").strip()
        if v and v not in bits:
            bits.append(v)
    if bits:
        return "，".join(bits)
    return sanitize_look_desc(fallback)


def ensure_full_look_desc(desc):
    """清洗 + 截断检测。返回 (desc, truncated:bool)。"""
    raw = str(desc or "").strip()
    cleaned = sanitize_look_desc(raw) or raw
    trunc = is_truncated_look_desc(cleaned)
    # 若清洗后反而更残，保留更长的 raw（仍过 sanitize 的剧情过滤）
    if trunc and raw and len(raw) > len(cleaned) + 4:
        alt = sanitize_look_desc(raw)
        if alt and not is_truncated_look_desc(alt):
            return alt, False
        if len(raw) > len(cleaned):
            # 仍可能截断，但信息更多
            return (alt or cleaned), is_truncated_look_desc(alt or cleaned)
    return cleaned, trunc



# ── 服装/装备硬约束（定妆 LOOK 必含）────────────────────────────
_CLOTHING_MARKERS = re.compile(
    r"(嫁衣|盖头|斗篷|长袍|布裙|布鞋|汉服|袄裙|褙子|霞帔|"
    r"衣衫|粗布|布衣|短打|铠甲|盔甲|战袍|披风|绣鞋|草鞋|鞋履|配饰|腰带|玉佩|"
    r"襦裙|深衣|官服|袈裟|僧袍|短褐|装束|着装|身着|穿着|服装|装备|"
    r"盔|甲|袍|衫|裙|袄|褂|履|靴|"
    # 现代服装词（2026-12-26 现代职场剧踩坑：卫衣/运动鞋/西装全不匹配被判缺装）
    r"卫衣|毛衣|西装|西服|西裤|衬衫|外套|夹克|牛仔|工装|运动鞋|皮鞋|帆布鞋|"
    r"高跟鞋|板鞋|短裙|长裤|短裤|半身裙|连衣裙|开衫|大衣|风衣|T恤|t恤|帽衫|"
    r"工牌|手表|保温杯|眼镜|领带|领结|背包|手绳|发饰)"
)


def has_clothing_segment(desc):
    """LOOK 是否含真实服装/装备（「未提及」不算有服装）。"""
    s = str(desc or "").strip()
    if not s:
        return False
    if "未提及" in s and re.search(r"(服装|装备|鞋履|配饰|装束).{0,8}未提及|未提及.{0,6}(服装|装备|鞋履|配饰)", s):
        # 仅有「服装…未提及」占位 → 视为缺装
        fields = structure_look_fields(re.sub(r"[^，,；;。]{0,12}未提及(?:（[^）]*）)?", "", s))
        if not str(fields.get("outfit") or "").strip():
            s2 = re.sub(r"[^，,；;。]{0,12}未提及(?:（[^）]*）)?", "", s)
            if not _CLOTHING_MARKERS.search(s2):
                return False
    fields = structure_look_fields(s)
    outfit = str(fields.get("outfit") or "").strip()
    if outfit and "未提及" not in outfit:
        return True
    if _CLOTHING_MARKERS.search(s) and "未提及" not in (s[max(0, m.start()-6):m.end()+6] if (m := _CLOTHING_MARKERS.search(s)) else ""):
        # 有具体服装词且该匹配附近不是「未提及」分析
        for m in _CLOTHING_MARKERS.finditer(s):
            near = s[max(0, m.start() - 8): m.end() + 8]
            if "未提及" in near:
                continue
            return True
        return False
    return False


def ensure_clothing_in_desc(desc, placeholder=""):
    """缺服装时按身份补一套可出图服装。返回 (desc, added:bool)。"""
    s = str(desc or "").strip()
    if has_clothing_segment(s):
        return s, False
    filled = fill_look_defaults(s)
    if has_clothing_segment(filled):
        return filled, True
    fallback = placeholder or "青布短衫配布鞋"
    if not s:
        return fallback, True
    return (s.rstrip("，,；;、 ") + "，" + fallback), True


_META_LOOK_CHUNK = re.compile(
    r"(?:体态|五官|发型发饰|发型|发饰|服装装备|鞋履与配饰|鞋履|配饰|装束|着装)?"
    r"[^，,；;。]{0,8}未提及"
    r"(?:（[^）]{0,100}）)?"
    r"|除这身[^，,；;。]{0,30}均未提及"
    r"|具体[^，,；;。]{0,16}未写"
    r"|剧本只交代[^，,；;。]{0,80}"
    r"|[^，,；;。]{0,8}未写[^，,；;。]{0,20}"
)


def scrub_meta_look(desc):
    """去掉「未提及 / 剧本只交代」类分析套话，保留真实外形词。"""
    s = str(desc or "").strip()
    if not s:
        return ""
    s = _META_LOOK_CHUNK.sub("", s)
    s = re.sub(r"[（(]\s*未[^）)]{0,40}[）)]", "", s)
    s = re.sub(r"[，,；;、]{2,}", "，", s)
    s = re.sub(r"^[，,；;、\s]+|[，,；;、\s]+$", "", s)
    return s.strip(" ，,；;。")


def _infer_gender_blob(name, desc):
    blob = "%s %s" % (name or "", desc or "")
    female = ("女", "娘", "妻", "姐", "妹", "丫鬟", "婢", "媒婆", "婆婆", "新娘", "嫁", "夫人", "姑娘", "少女")
    male = ("男", "郎", "夫", "兄", "弟", "少爷", "公子", "书生", "老爷", "员外", "大爷", "汉子", "少年")
    if any(k in blob for k in ("媒婆", "新娘", "嫁衣", "盖头", "丫鬟", "少女", "姑娘")):
        return "f"
    if any(k in blob for k in ("少爷", "公子", "书生", "老爷", "汉子", "少年")):
        return "m"
    # name heuristics: 白/砚 often male in this drama; 满 often female bride
    if any(k in (name or "") for k in ("小满", "晚", "知微", "青禾", "青禾")):
        return "f"
    if any(k in (name or "") for k in ("砚", "舟", "承", "泽")):
        return "m"
    fscore = sum(1 for k in female if k in blob)
    mscore = sum(1 for k in male if k in blob)
    if fscore > mscore:
        return "f"
    if mscore > fscore:
        return "m"
    return "u"


def fill_look_defaults(desc, name="", genre="", style=""):
    """把残缺/含「未提及」的 LOOK 补成可出图五段外形；绝不输出未提及。"""
    raw = scrub_meta_look(desc)
    try:
        cleaned = sanitize_look_desc(raw) or raw
    except Exception:
        cleaned = raw
    fields = structure_look_fields(cleaned)
    gender = _infer_gender_blob(name, cleaned + " " + str(desc or ""))
    blob = "%s %s %s" % (name or "", cleaned, genre or "")
    ancient = _needs_ancient_lock(genre, blob) or any(
        k in blob for k in ("古", "嫁", "花轿", "沈府", "棉袄", "汉服", "盖头", "衙门", "书生")
    )

    age = str(fields.get("age") or "").strip()
    body = str(fields.get("body") or "").strip()
    face = str(fields.get("face") or "").strip()
    hair = str(fields.get("hair") or "").strip()
    outfit = str(fields.get("outfit") or "").strip()
    if "未提及" in outfit:
        outfit = ""

    # Prefer full clothing clauses from scrubbed text (keep embroidery / wear details)
    src_for_cloth = scrub_meta_look(str(desc or "")) or cleaned
    cloth_bits = []
    for part in re.split(r"[，,；;、]+", src_for_cloth):
        part = part.strip(" 。．. ")
        if not part or "未提及" in part:
            continue
        if re.search(
            r"(嫁衣|盖头|棉袄|长衫|长袍|斗篷|袄裙|布裙|汉服|铠甲|官服|袈裟|短褐|粗布|"
            r"衣衫|单衣|布鞋|绣鞋|鞋履|配饰|金线|缎|袍|衫|裙|袄|褂|履|靴|霞帔|襦裙)",
            part,
        ):
            cloth_bits.append(part)
    if cloth_bits:
        joined = "，".join(cloth_bits)
        if (not outfit) or (len(joined) > len(outfit) + 4):
            outfit = joined
    if outfit and not re.search(r"(鞋|履|靴)", outfit):
        if re.search(r"(嫁衣|新娘|盖头)", outfit + blob):
            outfit = outfit.rstrip("，, ") + "，红绣鞋"
        else:
            outfit = outfit.rstrip("，, ") + "，配布鞋"

    if not age:
        if any(k in blob for k in ("媒婆", "媒人")):
            age = "约四十五岁中年妇人"
        elif any(k in blob for k in ("婆婆", "老太太", "老妇")):
            age = "约六十岁老年妇人"
        elif any(k in blob for k in ("少女", "新嫁", "新娘", "十六", "十七")) or ("嫁" in blob and gender != "m"):
            age = "约十六七岁少女"
        elif gender == "f":
            age = "约二十岁年轻女子"
        elif gender == "m":
            if any(k in blob for k in ("旧棉袄", "十年", "穷")):
                age = "约二十五至三十岁青年男子"
            else:
                age = "约二十五岁青年男子"
        else:
            age = "约二十岁上下"

    if not body:
        if any(k in blob for k in ("偏瘦", "清瘦", "消瘦")):
            body = "体态清瘦"
        elif gender == "f":
            body = "体态纤细肩线柔和"
        elif gender == "m":
            body = "体态清瘦肩背微佝"
        else:
            body = "体态匀称"

    if not face:
        if gender == "f":
            face = "眉眼清秀面庞端正肤色白净"
        elif gender == "m":
            face = "剑眉薄唇面庞清癯略显风霜"
        else:
            face = "五官端正面容干净"

    if not hair:
        if any(k in blob for k in ("嫁", "新娘", "嫁衣", "盖头")) and gender != "m":
            hair = "乌发挽新娘髻配珠花额饰与红盖头"
        elif gender == "f":
            hair = "乌发挽低髻插一支简单银钗"
        elif gender == "m":
            if ancient:
                hair = "短黑发微乱额前碎发"
            else:
                hair = "短黑发自然分缝"
        else:
            hair = "黑发整齐"

    if not outfit:
        if any(k in blob for k in ("嫁", "新娘")) and gender != "m":
            outfit = "大红缎面嫁衣压金线绣纹，红绣鞋与简单金银配饰"
        elif "旧棉袄" in blob or "棉袄" in blob:
            outfit = "穿了多年的旧棉袄肘部磨破内衬旧单衣，配布鞋"
        elif gender == "f" and ancient:
            outfit = "青布袄裙配布鞋，腰间无华饰"
        elif gender == "m" and ancient:
            outfit = "洗白的粗布长衫与布鞋，衣缘起毛"
        elif gender == "f":
            outfit = "素色长裙与布鞋"
        else:
            outfit = "素色短衫长裤与布鞋"

    # Drop any residual 未提及
    bits = []
    for v in (age, body, face, hair, outfit):
        v = scrub_meta_look(v)
        if v and "未提及" not in v and v not in bits:
            bits.append(v)
    out = "，".join(bits)
    if "未提及" in out:
        out = scrub_meta_look(out.replace("未提及", ""))
    out = _append_proportion_look(out, name=name, genre=genre, style=style)
    if "未提及" in out:
        out = scrub_meta_look(out.replace("未提及", ""))
    return out


def enrich_character_line(name, desc, genre=""):
    """主行：清洗 + 补全五段；供提取后处理。"""
    name = str(name or "").strip()
    desc2 = fill_look_defaults(desc, name=name, genre=genre)
    return format_character_line(name, desc2)


def missing_clothing_names(chars):
    """列出主描述或缺装的多时空妆造。返回 ['苏小满', '苏小满·逃亡', ...]。"""
    out = []
    for c in chars or []:
        name = str((c or {}).get("name") or "").strip() or "?"
        if not has_clothing_segment((c or {}).get("desc")):
            out.append(name)
        for lk in (c or {}).get("looks") or []:
            era = str((lk or {}).get("era") or "").strip() or "?"
            if not has_clothing_segment((lk or {}).get("desc")):
                out.append("%s·%s" % (name, era))
    return out


def clothing_lock_for_prompt(desc, hint=""):
    """定妆出图用的服装锁：有具体服装则强调；缺装由上层拒绝前的兜底英文锁。"""
    s = str(desc or "")
    fields = structure_look_fields(s)
    outfit = str(fields.get("outfit") or "").strip()
    if outfit and "未提及" not in outfit:
        return "wearing %s, clear visible outfit and footwear, costume reference" % outfit
    if has_clothing_segment(s) and ("未提及" not in s):
        return "clear visible clothing outfit and footwear as described, costume reference sheet"
    return (
        "must wear clear visible period-appropriate clothing and footwear, "
        "full outfit required, costume reference, NOT nude, NOT blank wardrobe"
    )


EXTRACT_LOOK_SPEC = (
    "每行一个角色，严格写成：名字：年龄感；体态；五官；发型发饰；服装装备（含鞋履配饰）。 "
    "五段必须齐。剧本未写外貌时，按题材/时代/身份合理补全可出图外形（古装新娘、旧棉袄穷书生等），"
    "禁止写未提及、未写、剧本只交代等分析套话，禁止括号里解释缺省。 "
    "多时空妆造子行也必须含完整外形与服装装备。 "
    "不要中途切断。只写可见外形；禁止剧情/对白/动作场面。面向纯白背景定妆照。"
    "体态须写明身材比例：非Q版时为成年全身站姿约七八头身，腿长约占身高一半或略长，胯线正确、不拉长上身；"
    "长袍汉服须见正确腿长、衣摆及踝，禁止短腿圆柱。仅当画风为Q版三头身时才写三头身。"
)


def sheet_prompt(char, style="", hint="", background="纯白背景"):
    """定妆照提示词：LOOK 描述 → 年龄 → 身份气质 → 古装锁 → hint/style/bg。

    extract-calib：desc 先走 ensure_full_look_desc（清洗+截断检测），
    再尽量补齐 age/body/face/hair/outfit 结构化字段后整段入模。
    """
    name = str((char or {}).get("name") or "").strip()
    desc, _trunc = ensure_full_look_desc((char or {}).get("desc") or "")
    try:
        desc = fill_look_defaults(desc, name=name, genre=str(hint or ""), style=str(style or "")) or desc
    except Exception:
        desc = _append_proportion_look(desc, name=name, genre=str(hint or ""), style=str(style or ""))
    fields = structure_look_fields(desc)
    structured = format_structured_look(fields, fallback=desc)
    if structured and len(structured) >= len(desc):
        desc = structured
        # 结构化重组可能丢掉比例短语，补回去
        try:
            desc = _append_proportion_look(desc, name=name, genre=str(hint or ""), style=str(style or ""))
        except Exception:
            pass
    bits = []
    if name: bits.append("character %s" % name)
    # 显式性别标记：推断为女/男时一定写进提示词，杜绝中性渲染
    try:
        _g = _infer_gender_blob(name, desc)
        if _g == "f":
            bits.append("女性角色，female character, feminine body silhouette, no masculine features")
        elif _g == "m":
            bits.append("男性角色，male character, masculine body silhouette, no feminine features")
    except Exception:
        pass
    if desc: bits.append(desc)
    try:
        bits.append(clothing_lock_for_prompt(desc, hint))
    except Exception:
        bits.append("clear visible clothing outfit and footwear, costume reference")
    bits.append("pure white background character reference sheet, look bible portrait, no scene, no other people")
    try:
        if is_chibi_style(name, desc, style, hint):
            bits.append(_CHIBI_PROPORTION_LOCK)
        else:
            bits.append(_PROPORTION_LOCK)
    except Exception:
        bits.append(_PROPORTION_LOCK)
    age = _age_phrase(desc) or _role_default_age(char)
    if age: bits.append(age)
    aura = _role_aura_lock(char)
    if aura: bits.append(aura)
    if any(k in (name + desc) for k in ("媒婆", "媒人", "matchmaker", "婆婆", "老太太")):
        bits.append("mature facial features, visible age-appropriate skin texture")
    ancient = _needs_ancient_lock(hint, desc)
    if not ancient and any(k in (name+desc) for k in ("媒婆","媒人","婆婆","丫鬟","管家","公公")):
        ancient = True
    if ancient:
        bits.append(_ANCIENT_LOCK)
        if any(k in desc for k in ("嫁","盖头","新娘","花轿")) and ("媒婆" not in name) and ("媒人" not in desc):
            bits.append("(traditional Chinese red bridal hanfu gown:1.3), (red veil or holding red bridal veil:1.15)")
    for b in (hint, style, background):
        s = str(b or "").strip()
        if s: bits.append(s)
    return ", ".join(bits)

def sheet_rows(chars, style="", hint="", background="纯白背景"):
    rows = []
    for i, c in enumerate(chars, 1):
        rows.append({
            "镜号": str(i),
            "画面提示词": sheet_prompt(c, style, hint, background),
            "台词": "",
            "时长": "4.0",
            "运镜": "固定",
            "_name": c.get("name") or ("角色%d" % i),
        })
    return rows



def safe_filename(name):
    """角色名 → 可落盘的文件名（去掉 Windows 非法字符）。"""
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(name or "").strip())
    s = s.strip(" ._")
    return s[:40] or "character"

# ── P1-4 多视图 / turnaround（对齐 Comfy 节点 DramaMultiView）──────────
# VIEW_MODES 与 custom_nodes/comfyui_drama_pipeline/nodes.py 保持同文；
# 产品 API 不 import nodes.py（避免拖 torch），改表时两边一起改。

VIEW_MODES = {
    "三视图（正/侧/背）":
        "生成正面、侧面、背面三视图，同一角色，纯白背景，等距并排，多角度多景别",
    "四视图（正/侧/背/四分之三）":
        "生成正面、侧面、背面、四分之三侧四个视图，同一角色，纯白背景，等距并排",
    "六视图（含顶视）":
        "生成正面、左侧、右侧、背面、顶视、四分之三侧六个视图，同一角色，纯白背景，等距并排",
    "十五视图（全角度）":
        "生成 15 个不同角度的角色视图，覆盖从正面到背面各角度，同一角色，纯白背景，等距并排",
    "九十六分镜图":
        "生成 96 张不同角度与景别的分镜图，同一角色，保持人物外观一致性",
}
VIEW_MODE_CHOICES = list(VIEW_MODES.keys())
DEFAULT_VIEW_MODE = "三视图（正/侧/背）"
DEFAULT_MV_ANCHOR = "保持人物主体一致性"


def normalize_view_mode(view_mode):
    """未知模式回落到默认三视图。"""
    vm = str(view_mode or "").strip()
    if vm in VIEW_MODES:
        return vm
    return DEFAULT_VIEW_MODE


def multiview_prompt(sheet_prompt, view_mode=None, anchor=None, style="", extra=""):
    """定妆照提示词 → 多视图提示词（镜像 DramaMultiView.build）。

    只拼文本，不出图；出图由桌面端 /api/characters/multiview 走区二同款通道。
    """
    base = (sheet_prompt or "").strip()
    if not base:
        return ""
    vm = normalize_view_mode(view_mode)
    layout = VIEW_MODES.get(vm, "")
    st = (style or "").strip()
    if st and st.lower() in base.lower():
        st = ""
    anc = (anchor if anchor is not None else DEFAULT_MV_ANCHOR)
    parts = [b for b in (st, base, layout,
                         (extra or "").strip(), (anc or "").strip()) if b]
    return ", ".join(parts)


def multiview_dir_name(name):
    """角色名 → refs/character 下的多视图子目录名：<safe>_mv"""
    return safe_filename(name) + "_mv"


def multiview_rows(chars, style="", hint="", background="纯白背景",
                   view_mode=None, anchor=None):
    """角色列表 → 多视图分镜行（画面提示词已扩成 turnaround）。"""
    rows = []
    vm = normalize_view_mode(view_mode)
    for i, c in enumerate(chars, 1):
        sheet = sheet_prompt(c, style, hint, background)
        rows.append({
            "镜号": str(i),
            "画面提示词": multiview_prompt(sheet, view_mode=vm, anchor=anchor,
                                         style=""),
            "台词": "",
            "时长": "4.0",
            "运镜": "固定",
            "_name": c.get("name") or ("角色%d" % i),
            "_view_mode": vm,
            "_sheet_prompt": sheet,
        })
    return rows
