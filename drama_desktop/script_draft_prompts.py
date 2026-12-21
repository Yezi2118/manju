# -*- coding: utf-8 -*-
"""剧本 → 预览用「画面提示词」草稿（走文本通道 LLM，默认豆包）。

v5：五条铁律 + 场景细写（布局/材质/陈设密度/光影层次）；注入定妆外貌；
拒绝集标题与剧本原文粘贴；每镜独立、动作前定格。
"""
from __future__ import annotations

import os
import re

try:
    import prompts_loader
except Exception:  # pragma: no cover
    prompts_loader = None

try:
    import charsheet
except Exception:  # pragma: no cover
    charsheet = None

CAM_ALLOWED = ("推近", "拉远", "摇移", "跟随", "固定")

SHOT_SIZE = ("远景", "全景", "中景", "近景", "特写")
ANGLE_WORDS = ("平视", "俯拍", "仰拍", "侧拍", "过肩", "斜侧", "低机位", "高机位", "正面", "侧面", "鸟瞰")
TONE_WORDS = (
    "暖黄", "暖光", "冷光", "冷月", "青灰", "昏暗", "昏黄", "油灯", "烛光",
    "月光", "冷白", "暖色", "冷色", "暗调", "亮调", "阴影", "灯影", "雨夜",
    "夜色", "烛影", "微光", "侧光", "顶光", "逆光", "柔光",
    "日光", "日色", "晨光", "夕照", "阴天", "自然光", "明亮", "金黄", "橙黄",
    "薄暮", "黄昏", "清冷", "灰蓝", "雾白",
)

# 场景细写启发式：至少命中两类，且长度够，才算「场景扎实」
SCENE_LAYOUT_WORDS = (
    "左侧", "右侧", "进深", "前景", "中景", "远角", "门口", "窗边", "角落",
    "一进", "两进", "三间", "里间", "外间", "堂屋", "厢房", "天井", "回廊",
    "门槛", "屋梁", "梁柱", "墙根", "墙角", "对面", "靠墙", "偏左", "偏右",
)
SCENE_MATERIAL_WORDS = (
    "夯土", "青砖", "青石", "木板", "木梁", "木门", "木窗", "窗纸", "瓦檐",
    "白灰", "土墙", "砖墙", "石板", "竹篱", "茅草", "竹匾", "草绳", "陶罐",
    "铜", "粗布", "素布", "油灯", "烛台", "纸窗",
)
SCENE_PROP_WORDS = (
    "桌", "椅", "凳", "床", "柜", "架", "筐", "箩", "匾", "灯", "灶",
    "箱", "屏风", "蒲团", "针线", "笸箩", "扁担", "陶罐", "水缸", "帘",
)
SCENE_LIGHT_WORDS = (
    "光晕", "光斑", "投影", "阴影", "暗角", "漏光", "窗光", "灯柱", "烟尘",
    "侧光", "逆光", "顶光", "柔光", "冷月", "暖黄", "昏黄", "光影",
)

_DEFAULT_RULES = """你是短剧分镜师。输出竖线行：镜号|画面提示词|台词|时长|运镜
画面提示词必须以景别开头，并含镜头角度、细写场景（布局+材质+陈设+光影）、画面内容、整体色调；写入角色外貌；禁止集标题与剧本原文；每镜独立；取动作发生前定格。场景禁止只写地名。
运镜仅限：推近/拉远/摇移/跟随/固定。时长 3~6。每镜提示词约 80~160 字。
"""


def load_rules() -> str:
    if prompts_loader is not None:
        try:
            t = (prompts_loader.load_prompt("script_draft_visual_prompts") or "").strip()
            if t:
                return t
        except Exception:
            pass
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts",
                        "script_draft_visual_prompts.md")
    try:
        with open(here, "r", encoding="utf-8") as f:
            t = f.read().strip()
            if t:
                return t
    except OSError:
        pass
    return _DEFAULT_RULES


def format_character_look_sheets(characters: str) -> str:
    """把角色设定整理成定妆外貌清单，供提示词作者注入。"""
    text = (characters or "").strip()
    if not text:
        return ""
    rows = []
    if charsheet is not None:
        try:
            parsed = charsheet.parse_characters(text) or []
            for c in parsed:
                name = str((c or {}).get("name") or "").strip()
                desc = str((c or {}).get("desc") or "").strip()
                if name and desc:
                    rows.append("- %s：%s" % (name, desc))
                looks = (c or {}).get("looks") or []
                for lk in looks:
                    era = str((lk or {}).get("era") or "").strip()
                    ld = str((lk or {}).get("desc") or "").strip()
                    if name and era and ld:
                        rows.append("  ·%s：%s" % (era, ld))
        except Exception:
            rows = []
    if not rows:
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "：" in line or ":" in line:
                rows.append("- " + line)
    if not rows:
        return ""
    return (
        "角色定妆外貌（撰写提示词时必须写入外貌，禁止只写名字；"
        "同一角色各镜外貌必须保持一致）：\n" + "\n".join(rows)
    )


def build_messages(
    script: str,
    target_shots: int = 0,
    drama_name: str = "",
    characters: str = "",
) -> list:
    rules = load_rules()
    script = (script or "").strip()
    target = int(target_shots or 0)
    if target <= 0:
        blocks = [b for b in re.split(r"\n\s*\n", script) if b.strip()]
        scenes = max(1, len(blocks))
        target = max(6, min(18, int(round(scenes * 3))))
    user = []
    if drama_name:
        user.append(
            "剧名/集名仅作背景参考，严禁把「%s」或任何集标题原样当作画面提示词。"
            % drama_name.strip()
        )
    looks = format_character_look_sheets(characters)
    if looks:
        user.append(looks)
    else:
        user.append(
            "未提供定妆外貌时：仍须为出场人物写清年龄体态五官发型服饰；"
            "同名角色各镜外貌保持一致。"
        )
    user.append("目标约 %d 镜（可 ±2）。" % target)
    user.append(
        "再次确认：每镜须含景别+镜头角度+【细写场景：布局/材质/陈设密度/光影层次】+画面内容+整体色调；"
        "场景禁止只写地名；取动作发生前定格；禁止跨镜指代与集标题；每镜约 80~160 字。"
    )
    user.append(
        "合格示例（格式照抄，内容按本剧本改写；注意场景细写）：\n"
        "1|中景，平视，日色沈府后院青石板后巷豁口，左侧土坯矮墙爬满牵牛花，右侧半塌竹篱露出后院夯土路径，"
        "暖黄晴日自然光从巷口斜打进来在石板上拉出短影，十六七岁杏眼圆亮水红襦裙的苏小满双手扶着竹匾尚未摆稳，"
        "四十出头微胖粗布短打的柳婶扁担刚落到地上，构图以二人为中前景重心|"
        "柳婶：苏娘子我跟你说个事|4|推近"
    )
    user.append("剧本：\n%s" % script[:12000])
    return [
        {"role": "system", "content": rules},
        {"role": "user", "content": "\n\n".join(user)},
    ]


def retry_nudge_message() -> dict:
    return {
        "role": "user",
        "content": (
            "上次输出不合格或场景过薄。请严格重写：每行五列镜号|画面提示词|台词|时长|运镜；"
            "画面提示词必须以景别开头，并含镜头角度、细写场景（空间布局+墙地材质+多件陈设方位+光源与阴影层次）、"
            "外貌化人物、整体色调；每镜约 80~160 字；禁止只写地名+一两件道具；"
            "禁止集标题、场次原文、OS、跨镜指代；取动作发生前的静帧。只输出竖线行。"
        ),
    }


def _norm_cam(v: str) -> str:
    s = (v or "").strip()
    for c in CAM_ALLOWED:
        if c in s:
            return c
    if "拉" in s:
        return "拉远"
    if "摇" in s or "移" in s:
        return "摇移"
    if "跟" in s:
        return "跟随"
    if "固" in s:
        return "固定"
    return "推近"


def _norm_sec(v: str) -> float:
    try:
        f = float(re.sub(r"[秒sS]", "", str(v or "").strip()) or "4")
    except ValueError:
        f = 4.0
    if f != f:
        f = 4.0
    return max(2.0, min(12.0, f))


_EPISODE_TITLE = re.compile(r"^第?\s*\d+\s*集\s*.{0,40}$")
_SCENE_HEAD = re.compile(r"^\d{1,3}\s+[日夜].{0,60}$")
_DEIXIS = re.compile(
    r"还是之前那个|上一个分镜|刚才那个|刚才那人|同上|那个女人|那个男人|还是刚才"
)


def is_episode_title(prompt: str) -> bool:
    p = (prompt or "").strip().replace("\n", " ")
    if not p:
        return False
    if _EPISODE_TITLE.match(p):
        return True
    if len(p) <= 24 and re.search(r"第?\s*\d+\s*集", p) and not re.search(
        r"(远景|全景|中景|近景|特写)", p
    ):
        return True
    return False


def prompt_quality_issues(prompt: str) -> list:
    """返回不合格原因列表；空列表=合格。v5：拒集号/△/日外场次/对白拼贴，并拒场景过薄。"""
    p = (prompt or "").strip()
    issues = []
    if not p:
        return ["empty"]
    if is_episode_title(p):
        return ["episode_title"]
    # 含「第N集」但不是以景别开头 → 拼贴
    if re.search(r"第?\s*\d+\s*集", p) and not re.search(r"^(远景|全景|中景|近景|特写)", p):
        issues.append("episode_in_body")
    first = p.split("\n", 1)[0].strip()
    if _SCENE_HEAD.match(first):
        issues.append("scene_head_dump")
    # 日外/夜内场次码（如「141 日外 沈府后院」）
    if re.search(r"(?:^|[\s　])\d{1,4}\s*[日夜][内外]", p) and not re.search(
        r"^(远景|全景|中景|近景|特写)", p
    ):
        issues.append("scene_code_dump")
    if "OS" in p or "内心" in p or "心里想" in p:
        issues.append("inner_os")
    if "△" in p or "▲" in p or p.count("\n") >= 3:
        issues.append("script_multiline_dump")
    if _DEIXIS.search(p):
        issues.append("cross_shot_deixis")
    if not re.search(r"^(远景|全景|中景|近景|特写)", p):
        issues.append("missing_shot_size")
    if not any(a in p for a in ANGLE_WORDS):
        issues.append("missing_angle")
    if not any(t in p for t in TONE_WORDS):
        issues.append("missing_tone")
    # 对白拼贴：两处及以上「角色：台词」
    dlg = re.findall(r"[\u4e00-\u9fff]{1,8}\s*[：:]\s*", p)
    if len(dlg) >= 2:
        issues.append("dialogue_dump")
    elif len(p) > 160 and len(re.findall(r"[：:]", p)) >= 2:
        if len(re.findall(r"[\u4e00-\u9fff]{2,6}\s*[：:]\s*", p)) >= 2:
            issues.append("dialogue_dump")
    if len(p) < 60:
        issues.append("too_short")
    # 场景细写：过短或缺少布局/材质/陈设/光影中的两类 → 过薄
    hits = 0
    if any(w in p for w in SCENE_LAYOUT_WORDS):
        hits += 1
    if any(w in p for w in SCENE_MATERIAL_WORDS):
        hits += 1
    if any(w in p for w in SCENE_PROP_WORDS):
        hits += 1
    if any(w in p for w in SCENE_LIGHT_WORDS):
        hits += 1
    if hits < 2 or len(p) < 80:
        issues.append("thin_scene")
    return issues


def looks_like_raw_script_dump(prompt: str) -> bool:
    return bool(prompt_quality_issues(prompt))


def looks_like_visualish(s: str) -> bool:
    s = (s or "").strip()
    return bool(re.match(r"^(远景|全景|中景|近景|特写)", s))


def parse_pipe_rows(text: str) -> list:
    """解析 LLM 竖线行 → [{shot_no,prompt,dialogue,seconds,camera}, ...]。"""
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []
    raw = re.sub(r"^```[a-zA-Z]*\n?", "", raw)
    raw = re.sub(r"\n?```$", "", raw)
    out = []
    for line in raw.split("\n"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("|"):
            line = line[1:]
        if line.endswith("|"):
            line = line[:-1]
        if re.match(r"^镜号\s*\|", line) or (
            "画面提示词" in line and "台词" in line and "|" in line
        ):
            continue
        if line.startswith("|---") or re.match(r"^[-|: ]+$", line):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 2:
            continue
        shot_no = parts[0]
        if not re.match(r"^\d+", shot_no):
            if len(parts) >= 1 and looks_like_visualish(parts[0]):
                parts = [str(len(out) + 1)] + parts
                shot_no = parts[0]
            else:
                continue
        prompt = parts[1] if len(parts) > 1 else ""
        dialogue = parts[2] if len(parts) > 2 else ""
        seconds = _norm_sec(parts[3] if len(parts) > 3 else "4")
        camera = _norm_cam(parts[4] if len(parts) > 4 else "推近")
        prompt = prompt.strip()
        dialogue = dialogue.strip()
        if not prompt:
            continue
        if prompt_quality_issues(prompt):
            continue
        no = str(shot_no).strip()
        m = re.match(r"^(\d+)", no)
        no = m.group(1) if m else str(len(out) + 1)
        out.append({
            "shot_no": no,
            "prompt": prompt,
            "dialogue": dialogue,
            "seconds": seconds,
            "camera": camera,
        })
    return out


def rows_ok(rows: list) -> bool:
    if not rows or len(rows) < 2:
        return False
    good = 0
    for r in rows:
        p = str((r or {}).get("prompt") or "")
        if p and not prompt_quality_issues(p):
            good += 1
    return good >= max(2, int(len(rows) * 0.8 + 0.999))


def filter_good_rows(rows: list) -> list:
    out = []
    for r in rows or []:
        p = str((r or {}).get("prompt") or "")
        if p and not prompt_quality_issues(p):
            out.append(dict(r))
    # 保留模型给出的镜号，禁止因某镜被门闸丢掉而把后面的词重编号顶到空镜上。
    for r in out:
        no = str((r or {}).get("shot_no") or "").strip()
        m = re.match(r"^(\d+)", no)
        if m:
            r["shot_no"] = m.group(1)
    return out
