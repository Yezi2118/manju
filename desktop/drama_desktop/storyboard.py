# -*- coding: utf-8 -*-
"""漫剧桌面端 · 分镜表读写（storyboard）

职责单一：**分镜表（分镜级数据）的读 / 写 / 增 / 删 / 改 / 排序**。

═══ 设计要点 ═══

1. **CSV 是权威，且严格保持 5 列**：`镜号,画面提示词,台词,时长,运镜`。
   这是既有节点（`DramaStoryboardLoad` / `DramaVoiceAll` / `DramaBuildSRT` /
   `DramaComposeEpisode`）共同约定的契约，**多一列都会破坏兼容**。
   所以「生成方式 / 参考图 / 版本 / 状态」这类**编排层扩展字段**一律旁挂到
   `<csv同目录>/shots_meta.json`，绝不塞进 CSV。

2. **镜号即稳定 ID**：任何增删/排序后，`镜号` 都会被**重新编号 1..N**，
   保证「行序 == 镜号」。这样下游按行序取镜时不会错位
   （否则重排后配音、字幕、成片会全部对不上号）。

3. **原子写入**：先写 `*.tmp` 再 `os.replace`，避免写一半被打断留下半个文件。

4. **写前备份**：默认把旧 CSV 复制成 `分镜表.csv.bak-<时间戳>`，
   手一抖改坏了还能翻回来。

5. **编码**：统一 `utf-8-sig`（带 BOM）。这是既有产物的实际编码，
   且 Excel 双击打开中文不乱码。
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import time

# 分镜表的权威列顺序（不可改！下游节点按这些中文列名取值）
COLUMNS = ("镜号", "画面提示词", "台词", "时长", "运镜")
MIN_PROMPT_CHARS = 12  # 短于此视为截断/未完成，导出与门闸可红标


# 扩展字段（存 shots_meta.json，不进 CSV）
META_NAME = "shots_meta.json"

# ⭐ 剧情结构（NTS）字段 —— 学习竞品 StoryHub 的 `nts/emotion_curve` 后新增。
#    短剧的成败在**情绪节奏**，不在画面质量；这两个字段是节奏诊断的原料。
#    ⚠️ 只存 shots_meta.json，**绝不进 CSV**（CSV 是权威 5 列，加列会让下游错位）。
EMOTION_MIN, EMOTION_MAX = 1, 5

# 时长的合理范围（秒）。超出说明数据脏了，读入时纠正而不是照单全收。
MIN_SEC, MAX_SEC = 0.5, 60.0


def parse_emotion(v):
    """把任意形态的「情绪」值转成 1~5 的整数；解析不出返回 None。

    ⭐ 为什么要有这个函数：模型/前端可能写成 `4`、`"4"`、`"情绪4"`、`"4分"`、
       `"★★★"`、`"很高"` …… 各处**必须用同一套规则**，否则
       「节点写得进、曲线读不出」（实测踩到的真问题）。
    越界一律丢弃：模型可能把它当 0~100 打分，一个 87 会把曲线拉成直线。
    """
    s = str(v if v is not None else "").strip()
    if not s:
        return None
    m = re.search(r"\d+", s)
    if m:
        n = int(m.group(0))
        return n if EMOTION_MIN <= n <= EMOTION_MAX else None
    stars = s.count("★") + s.count("*") + s.count("●")
    if stars:
        return max(EMOTION_MIN, min(EMOTION_MAX, stars))
    for kw, n in (("极", 5), ("很", 4), ("高", 4), ("中", 3), ("一般", 3),
                  ("低", 2), ("平", 1), ("无", 1)):
        if kw in s:
            return n
    return None


def parse_people(v):
    """把「关键人物」值切成名字列表（list / "a、b" 字符串都认）。"""
    if isinstance(v, (list, tuple)):
        raw = [str(x).strip() for x in v]
    else:
        s = str(v or "").strip()
        if not s:
            return []
        raw = re.split(r"[、,，;；/|]+|\s{1,}", s)
    out = []
    for p in raw:
        p = str(p).strip().strip("　.。")
        if not p or p in ("无", "空", "无人物", "none", "None", "-", "—"):
            continue
        if p not in out:
            out.append(p)
    return out


class StoryboardError(Exception):
    """分镜表读写错误。"""


# ══════════════════════════════════════════════════════════════════════
# 读取
# ══════════════════════════════════════════════════════════════════════

def _to_float(v, default=4.0):
    try:
        f = float(str(v or "").replace("s", "").replace("秒", "").strip())
    except (TypeError, ValueError):
        return default
    if f != f:                                    # NaN
        return default
    return min(max(f, MIN_SEC), MAX_SEC)


def read_shots(path):
    """读分镜表 → list[dict]，每项含 5 个权威列 + `_sid`（稳定 id）。

    列名宽容：接受 `镜头号`/`画面提示词`/`提示词`/`台词`/`时长`/`运镜` 等常见写法。
    分隔符宽容：默认逗号；若读出来只有一列（说明是 `|` / Tab 分隔），自动重试。
    文件不存在 ⇒ 返回 []（不抛错，让界面显示「还没有分镜」）。
    """
    if not path or not os.path.isfile(path):
        return []
    rows = []
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                rows = _read_rows(f)
            break
        except (UnicodeDecodeError, LookupError):
            continue
        except OSError as e:
            raise StoryboardError("读分镜表失败：%s" % e)
    out = []
    for r in rows:
        r = {(k or "").strip(): (v if isinstance(v, str) else ("" if v is None else str(v)))
             for k, v in (r or {}).items() if k}
        if not any((v or "").strip() for v in r.values()):
            continue                                  # 跳过空行
        out.append(_normalize(r))
    _renumber(out)
    # ⭐ 把旁挂元数据里的剧情结构字段合并进来（emotion / people）。
    #    放在 _renumber 之后：sid 已确定，才能正确对上 meta 的键。
    _merge_meta(out, path)
    return out


def _merge_meta(rows, csv_path):
    """把 shots_meta.json 的 emotion / people 合并进每行（就地修改）。

    合并而非覆盖：桌面端在 meta 里还存着 gen_mode / status / ref_image 等，
    这里只读我们关心的两个键，**不动其他**。
    """
    meta = read_meta(csv_path)
    if not meta:
        return rows
    for i, r in enumerate(rows, 1):
        # ⭐ 双键查找：_sid 优先，取不到再按**位置号**找。
        #    为什么需要回退：read_shots 的 _renumber 把 _sid 定成位置号，
        #    而调用方（节点 / 前端）可能用别的键写 meta —— 只认 _sid 会静默失联。
        slot = meta.get(str(r.get("_sid") or ""))
        if not isinstance(slot, dict):
            slot = meta.get(str(i))
        if not isinstance(slot, dict):
            continue
        emo = parse_emotion(slot.get("emotion"))
        if emo is not None:
            r["emotion"] = emo
        ppl = parse_people(slot.get("people"))
        if ppl:
            r["people"] = ppl
    return rows


def _read_rows(f):
    """读 CSV 行；逗号读不出多列时，依次回退到 `|`、Tab。

    ⚠️ 只在「整表只有一列」时才回退 —— 正常逗号文件绝不会误伤。
    """
    text = f.read()
    for delim in (",", "|", "\t"):
        rows = list(csv.DictReader(text.splitlines(), delimiter=delim))
        if rows and len([k for k in (rows[0] or {}) if k]) > 1:
            return rows
        if not rows:
            return []
    return list(csv.DictReader(text.splitlines()))


def _normalize(r):
    """把宽容列名归一成权威列名。"""
    def pick(*names):
        for n in names:
            if n in r and (r[n] or "").strip():
                return (r[n] or "").strip()
        return ""

    return {
        "镜号": pick("镜号", "镜头号", "编号", "序号"),
        "画面提示词": pick("画面提示词", "提示词", "画面", "描述", "prompt"),
        "台词": pick("台词", "对白", "字幕"),
        "时长": _to_float(pick("时长", "秒数", "duration"), 4.0),
        "运镜": pick("运镜", "镜头运动", "camera") or "推近",
    }


def _renumber(rows):
    """镜号重排成 1..N，并写入 _sid（稳定 id = 镜号）。"""
    for i, r in enumerate(rows, 1):
        r["镜号"] = str(i)
        r["_sid"] = str(i)
    return rows


# ══════════════════════════════════════════════════════════════════════
# 写入
# ══════════════════════════════════════════════════════════════════════

def _backup(path):
    """把现有 CSV 备份成 .bak-<时间戳>；返回备份路径或 None。"""
    if not os.path.isfile(path):
        return None
    ts = time.strftime("%Y%m%d-%H%M%S")
    dst = "%s.bak-%s" % (path, ts)
    n = 1
    while os.path.exists(dst):                       # 同秒内多次写也不覆盖
        dst = "%s.bak-%s-%d" % (path, ts, n)
        n += 1
    try:
        shutil.copy2(path, dst)
        return dst
    except OSError:
        return None


def write_shots(path, rows, backup=True):
    """原子写分镜表。返回 {"path", "backup", "count"}。

    `rows` 是 list[dict]；只取 5 个权威列，其余键（含 `_sid`）不进 CSV。
    """
    if not path:
        raise StoryboardError("分镜表路径为空")
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)

    clean = []
    for r in (rows or []):
        clean.append({
            "镜号": str(r.get("镜号") or "").strip(),
            "画面提示词": str(r.get("画面提示词") or "").strip(),
            "台词": str(r.get("台词") or "").strip(),
            "时长": _to_float(r.get("时长"), 4.0),
            "运镜": (str(r.get("运镜") or "").strip() or "推近"),
        })
    _renumber(clean)

    bak = _backup(path) if backup else None
    tmp = "%s.tmp-%d" % (path, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(COLUMNS), lineterminator="\r\n",
                               extrasaction="ignore",
                               quoting=csv.QUOTE_MINIMAL)   # 含逗号字段必须加引号，防截断
            w.writeheader()
            for r in clean:
                w.writerow({k: r[k] for k in COLUMNS})
        os.replace(tmp, path)                        # 原子替换
    except OSError as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise StoryboardError("写分镜表失败：%s" % e)
    # ⭐ 把剧情结构字段（emotion / people）写回 meta。
    #    读-改-写：桌面端在同一个文件里还存着 gen_mode/status/参考图等，不能覆盖。
    _save_meta_nts(path, rows)
    return {"path": path, "backup": bak, "count": len(clean)}


def _save_meta_nts(csv_path, rows):
    """把 rows 里的 emotion / people 写回 shots_meta.json（保留其他字段）。

    失败**不抛异常**：这两个是增强信息，写不进去不该让「保存分镜表」整个失败。
    """
    try:
        meta = read_meta(csv_path)
        changed = False
        for i, r in enumerate(rows or [], 1):
            # ⭐ 键必须是**位置号** —— read_shots 的 _renumber 就是按位置定 _sid 的。
            #    用调用方传入的 _sid 会导致「写进去的键」和「读出来的键」对不上，
            #    meta 静默失联（实测：情绪曲线一直取不到数据，就是这个原因）。
            sid = str(i)
            slot = meta.get(sid)
            if not isinstance(slot, dict):
                slot = {}
            # ⭐ 「不传该键」≠「传了空」——必须严格区分：
            #    write_shots 收到的 clean 只含 5 个权威列（emotion/people 不进 CSV），
            #    若把「没有这个键」当成「用户清空」，每保存一次就抹一次
            #    （实测：情绪/人物一直被删，正是这个原因）。
            if "emotion" in r:
                emo = parse_emotion(r.get("emotion"))
                if emo is not None:
                    if slot.get("emotion") != emo:
                        slot["emotion"] = emo
                        changed = True
                elif "emotion" in slot:
                    # 确实传了空 ⇒ 从 meta 删掉，而不是留个旧值
                    slot.pop("emotion", None)
                    changed = True
            if "people" in r:
                ppl = parse_people(r.get("people"))
                if ppl:
                    if slot.get("people") != ppl:
                        slot["people"] = ppl
                        changed = True
                elif "people" in slot:
                    slot.pop("people", None)
                    changed = True
            if slot:
                meta[sid] = slot
        if changed:
            write_meta(csv_path, meta)
    except Exception:
        pass


# ══════════════════════════════════════════════════════════════════════
# 编辑操作（全部返回新列表，不改原列表）
# ══════════════════════════════════════════════════════════════════════

def blank_shot(after=None):
    """新建一镜的空模板；`after` 给定时沿用它的运镜（手感更顺）。"""
    return {
        "镜号": "",
        "画面提示词": "",
        "台词": "",
        "时长": _to_float((after or {}).get("时长"), 4.0),
        "运镜": (after or {}).get("运镜") or "推近",
    }


def add_shot(rows, at=None, after=None):
    """在 `at`（0 基）插入一镜；`at=None` 追加到末尾。"""
    rows = list(rows or [])
    item = blank_shot(after if after is not None else (rows[-1] if rows else None))
    if at is None or at < 0 or at > len(rows):
        rows.append(item)
    else:
        rows.insert(at, item)
    _renumber(rows)
    return rows


def delete_shot(rows, index):
    """删除第 `index`（0 基）镜。"""
    rows = list(rows or [])
    if 0 <= index < len(rows):
        rows.pop(index)
    _renumber(rows)
    return rows


def move_shot(rows, index, delta):
    """把第 `index` 镜上/下移 `delta` 位（负=上移）。返回新列表。"""
    rows = list(rows or [])
    j = index + int(delta)
    if 0 <= index < len(rows) and 0 <= j < len(rows) and delta:
        rows[index], rows[j] = rows[j], rows[index]
    _renumber(rows)
    return rows


def move_to(rows, index, target):
    """把第 `index` 镜拖到 `target`（0 基）位置。"""
    rows = list(rows or [])
    if 0 <= index < len(rows) and 0 <= target < len(rows) and index != target:
        item = rows.pop(index)
        rows.insert(target, item)
    _renumber(rows)
    return rows


def merge_shot(rows, index):
    """把第 `index+1` 镜合并进第 `index` 镜（台词拼接、时长相加、描述并句）。"""
    rows = list(rows or [])
    if not (0 <= index < len(rows) - 1):
        return rows
    a, b = rows[index], rows[index + 1]
    pa = (a.get("画面提示词") or "").strip().rstrip("。，,.")
    pb = (b.get("画面提示词") or "").strip()
    if pb:
        a["画面提示词"] = (pa + "；" + pb) if pa else pb
    la = (a.get("台词") or "").strip()
    lb = (b.get("台词") or "").strip()
    a["台词"] = (la + lb) if (la and lb) else (la or lb)
    a["时长"] = _to_float(a.get("时长"), 4.0) + _to_float(b.get("时长"), 4.0)
    rows.pop(index + 1)
    _renumber(rows)
    return rows


def split_shot(rows, index):
    """把第 `index` 镜一分为二（后半为空白，用户自己填）。"""
    rows = list(rows or [])
    if not (0 <= index < len(rows)):
        return rows
    a = rows[index]
    half = round(_to_float(a.get("时长"), 4.0) / 2, 1)
    half = min(max(half, MIN_SEC), MAX_SEC)
    a["时长"] = half
    rows.insert(index + 1, blank_shot(a))
    rows[index + 1]["时长"] = half
    _renumber(rows)
    return rows


# ══════════════════════════════════════════════════════════════════════
# 旁挂元数据（生成方式 / 参考素材 / 版本 / 状态）
# ══════════════════════════════════════════════════════════════════════

def meta_path(csv_path):
    return os.path.join(os.path.dirname(os.path.abspath(csv_path)), META_NAME)


def read_meta(csv_path):
    """读扩展元数据：{sid: {...}}。文件不存在/坏了都返回 {}（不打断主流程）。"""
    p = meta_path(csv_path)
    if not os.path.isfile(p):
        return {}
    for enc in ("utf-8-sig", "utf-8"):
        try:
            with open(p, "r", encoding=enc) as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (UnicodeDecodeError, ValueError, OSError):
            continue
    return {}


def backup_meta(csv_path):
    """备份 shots_meta.json 为 .bak-<时间戳>；无文件则返回 None。"""
    p = meta_path(csv_path)
    return _backup(p)


def write_meta(csv_path, meta, backup=False):
    """原子写扩展元数据。backup=True 时先备份旧文件。"""
    p = meta_path(csv_path)
    if backup:
        backup_meta(csv_path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = "%s.tmp-%d" % (p, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(meta or {}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    except OSError as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise StoryboardError("写分镜元数据失败：%s" % e)
    return p


# ══════════════════════════════════════════════════════════════════════
# ⭐ 剧情结构（NTS）—— 情绪曲线 + 角色出场
#    学习竞品 StoryHub 的 `nts/emotion_curve`、`nts/character/relation_graph`。
#    短剧的成败在**情绪节奏**，不在画面质量：全程一个调子 = 观众划走。
#    这里在「生成画面之前」先把骨架体检一遍，比出完图再返工便宜得多。
# ══════════════════════════════════════════════════════════════════════

def emotion_series(rows):
    """情绪曲线数据点：[{idx, sid, emotion, text, camera, is_peak, is_dip}, ...]。

    只包含**填了情绪**的镜（没填的跳过，不猜）。
    同时标出高潮（=5 或局部极大）与低谷（=1 或局部极小）。
    """
    pts = []
    for i, r in enumerate(rows or [], 1):
        e = parse_emotion(r.get("emotion"))
        if e is None:
            continue
        pts.append({
            "idx": i,
            "sid": str(r.get("_sid") or i),
            "emotion": e,
            "text": (r.get("台词") or "").strip()[:24],
            "camera": (r.get("运镜") or "").strip(),
            "is_peak": e >= EMOTION_MAX,
            "is_dip": e <= EMOTION_MIN,
        })
    return pts


def emotion_diagnosis(rows):
    """情绪节奏诊断。返回 {ok, score, points, issues[], summary}。

    判据取自短剧的通用节奏经验（也是竞品 nts 的做法）：
      · 要有钩子：开头 2 镜内出现情绪 ≥3
      · 要有爆点：至少 1 镜情绪 =5
      · 要有对比：不能全程一个值（极差 ≥2）
      · 低谷不能太长：连续低情绪（≤2）不超过 3 镜
      · 结尾留钩子：最后一镜情绪 ≥3
    """
    pts = emotion_series(rows)
    total = len(rows or [])
    issues = []
    if not pts:
        return {"ok": False, "score": 0, "points": [], "issues": [
            {"level": "info", "text": "还没有情绪数据。重新跑一次「剧本 → 分镜表」即可自动生成。"}],
            "summary": "暂无情绪数据"}

    vals = [p["emotion"] for p in pts]
    peak = max(vals)
    dip = min(vals)
    span = peak - dip

    # ① 钩子
    head = vals[:2]
    if not head or max(head) < 3:
        issues.append({"level": "warn",
                       "text": "开头 2 镜情绪偏平（最高 %s）——短剧前 3 秒决定留存，"
                               "建议把冲突/悬念提到第 1~2 镜。" % (max(head) if head else "无")})
    # ② 爆点
    peaks = [p for p in pts if p["is_peak"]]
    if not peaks:
        issues.append({"level": "warn",
                       "text": "全片没有情绪 5 的爆点——反转/打脸/揭露这类最强刺激至少要有一个。"})
    # ③ 对比
    if span < 2:
        issues.append({"level": "warn",
                       "text": "情绪几乎一条直线（极差 %d）——没有起伏就没有张力，"
                               "建议安排低点做对比。" % span})
    # ④ 连续低谷
    run = 0
    worst = 0
    worst_at = 0
    for i, v in enumerate(vals, 1):
        if v <= 2:
            run += 1
            if run > worst:
                worst = run
                worst_at = i - run + 1
        else:
            run = 0
    if worst > 3:
        issues.append({"level": "warn",
                       "text": "第 %d~%d 镜连续 %d 镜低情绪——观众容易在这里划走，"
                               "建议插入一个刺激点或压缩这段。" % (worst_at, worst_at + worst - 1, worst)})
    # ⑤ 结尾钩子
    if vals and vals[-1] < 3:
        issues.append({"level": "warn",
                       "text": "结尾情绪偏低（%d）——留个钩子（≥3）更能引导看下一集。" % vals[-1]})
    # ⑥ 覆盖度
    if len(pts) < total:
        issues.append({"level": "info",
                       "text": "有 %d/%d 镜没有情绪标注（不影响出片，只是诊断不准）。"
                               % (total - len(pts), total)})

    score = 100 - 20 * len([i for i in issues if i["level"] == "warn"])
    score = max(0, min(100, score))
    summary = ("节奏良好：峰值 %d、低谷 %d、%d 个爆点"
               % (peak, dip, len(peaks))) if not issues else \
              ("%d 个建议待处理" % len([i for i in issues if i["level"] == "warn"]))
    return {"ok": not [i for i in issues if i["level"] == "warn"],
            "score": score, "points": pts, "issues": issues, "summary": summary,
            "peak": peak, "dip": dip, "span": span, "peaks": len(peaks),
            "covered": len(pts), "total": total}


def people_index(rows):
    """角色出场统计。返回 {people: [...], shots_of: {name: [idx...]}, never: [...]}。

    `people` 按出场镜数降序；`never` 是「在角色设定里写了、但一次都没出现」的角色
    —— 这通常意味着拆镜漏了人，或角色设定写了个没用上的名字。
    """
    import collections
    shots_of = collections.OrderedDict()
    for i, r in enumerate(rows or [], 1):
        for name in (r.get("people") or []):
            name = str(name).strip()
            if not name:
                continue
            shots_of.setdefault(name, []).append(i)
    people = [{"name": k, "count": len(v), "shots": v}
              for k, v in sorted(shots_of.items(), key=lambda kv: -len(kv[1]))]
    return {"people": people, "shots_of": dict(shots_of)}


def people_missing(rows, declared):
    """对照「角色设定」文本，找出声明了但从未出场的角色。

    `declared` = 界面里那串「苏晚：30岁女性…\n陆时衍：…」的多行文本。
    只做**提示**，不阻断 —— 有可能这个角色本来就还没到出场的时候。
    """
    names = []
    for line in str(declared or "").splitlines():
        line = line.strip()
        if not line:
            continue
        # 「名字：描述」取冒号前；没冒号就取整行第一个词
        for sep in ("：", ":"):
            if sep in line:
                line = line.split(sep, 1)[0]
                break
        line = line.strip().split()[0] if line.strip() else ""
        if 1 <= len(line) <= 12:
            names.append(line)
    have = set(people_index(rows)["shots_of"].keys())
    return [n for n in names if n and n not in have]


def declared_character_names(text):
    """从「角色设定」多行文本解析角色名列表（保序去重）。

    与 people_missing / refbind.parse_declared_names 同口径：
    「名字：描述」取冒号前；无冒号取首词；长度 1~12。
    """
    names = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        line = re.sub(r"^[-*•?\d]+[.、)\]]?\s*", "", line).strip()
        line = line.strip("【】[]（）()")
        m = re.match(r"^([^：:—\-]{1,40})\s*[：:—\-]{1,2}\s*(.+)$", line)
        if m:
            name = m.group(1).strip().strip("【】[]（）()")
        else:
            for sep in ("：", ":"):
                if sep in line:
                    line = line.split(sep, 1)[0]
                    break
            name = line.strip().split()[0] if line.strip() else ""
        name = str(name or "").strip()
        if 1 <= len(name) <= 12 and name not in names:
            names.append(name)
    return names
def infer_people_from_text(text, declared_names):
    """在提示词/台词里撞角色设定名单；长名优先，避免短名误伤。

    不做 LLM；纯子串碰撞。返回保序名字列表。
    """
    blob = str(text or "")
    if not blob or not declared_names:
        return []
    # 长名优先：先匹配「沈砚白」再匹配「沈」
    ordered = sorted(
        [str(n).strip() for n in declared_names if str(n or "").strip()],
        key=lambda n: (-len(n), n),
    )
    hits = []
    for n in ordered:
        if n and n in blob and n not in hits:
            hits.append(n)
    # 按设定名单原序输出（稳定、可预期）
    order = {n: i for i, n in enumerate(declared_names)}
    hits.sort(key=lambda n: order.get(n, 999))
    return hits


def fill_people(rows, characters_text="", overwrite=False):
    """就地给每行补 `people`（不写盘）。

    规则：
      - 已有非空 people 且 overwrite=False → 保留
      - 否则：角色设定名单 ∩（画面提示词 + 台词）子串碰撞
    返回 {filled, kept, empty, names, shots}。
    """
    declared = declared_character_names(characters_text)
    filled = kept = empty = 0
    for r in rows or []:
        cur = parse_people(r.get("people")) if "people" in (r or {}) else []
        if cur and not overwrite:
            r["people"] = cur
            kept += 1
            continue
        blob = "%s\n%s" % (r.get("画面提示词") or "", r.get("台词") or "")
        hits = infer_people_from_text(blob, declared)
        if hits:
            r["people"] = hits
            filled += 1
        else:
            # 明确写空列表，让 _save_meta_nts 在 overwrite 时可清；
            # 非 overwrite 且原本无键时不硬塞空（避免误删 LLM 写过的）
            if overwrite:
                r["people"] = []
            empty += 1
    return {
        "filled": filled,
        "kept": kept,
        "empty": empty,
        "names": declared,
        "shots": len(rows or []),
    }


def write_people(csv_path, characters_text="", overwrite=False):
    """读分镜 → fill_people → 经 `_save_meta_nts` 写回 shots_meta.people。

    复用既有写 people 通道（与 write_shots 旁路一致），不改 CSV 五列。
    """
    rows = read_shots(csv_path)
    stats = fill_people(rows, characters_text=characters_text, overwrite=overwrite)
    _save_meta_nts(csv_path, rows)
    # 再读 meta 确认写进去了几镜
    meta = read_meta(csv_path) or {}
    with_people = 0
    for i, _ in enumerate(rows, 1):
        slot = meta.get(str(i)) or {}
        if parse_people(slot.get("people")):
            with_people += 1
    stats["written"] = with_people
    stats["ok"] = True
    stats["csv"] = csv_path
    return stats




def declared_scene_catalog(scenes_text):
    """场景设定文本 → [{name, desc, props}]（优先走 scenesheet 解析）。"""
    try:
        import scenesheet
        items = scenesheet.scene_items_from_lines(scenes_text)
        if items:
            return items
        # 兼容无道具后缀的老「名：描述」
        basic = scenesheet.parse_scenes(scenes_text) or []
        out = []
        for c in basic:
            props = scenesheet.infer_props_from_text(
                "%s %s" % (c.get("name"), c.get("desc")))
            out.append({"name": c.get("name"), "desc": c.get("desc") or "",
                        "props": props})
        return out
    except Exception:
        # 极简兜底
        out = []
        for raw in str(scenes_text or "").splitlines():
            line = raw.strip()
            if not line or ("：" not in line and ":" not in line):
                continue
            line = line.replace(":", "：", 1)
            name, desc = line.split("：", 1)
            name, desc = name.strip(), desc.strip()
            if name and len(name) <= 16:
                out.append({"name": name, "desc": desc, "props": []})
        return out


def fill_scene_props(rows, scenes_text="", overwrite=False):
    """就地给每行补 scene / props（不写盘）。

    规则（对齐 fill_people）：
      - 已有非空 scene 且 overwrite=False → 保留 scene；props 仍可补
      - 否则：场景设定名单 ∩（画面提示词+台词）子串碰撞（长名优先）
      - props：该场景 catalog.props ∩ 提示词，或全集道具词典 ∩ 提示词
    返回 {filled_scene, kept_scene, filled_props, names, shots}。
    """
    try:
        import scenesheet
        infer_props = scenesheet.infer_props_from_text
    except Exception:
        def infer_props(text, extra=None):
            return []

    catalog = declared_scene_catalog(scenes_text)
    names = [c["name"] for c in catalog if c.get("name")]
    props_by_scene = {c["name"]: list(c.get("props") or []) for c in catalog}
    all_props = []
    for c in catalog:
        for p in (c.get("props") or []):
            if p not in all_props:
                all_props.append(p)

    filled_scene = kept_scene = filled_props = empty = 0
    for r in rows or []:
        blob = "%s\n%s" % (r.get("画面提示词") or "", r.get("台词") or "")
        cur_scene = str(r.get("scene") or "").strip()
        if cur_scene and not overwrite:
            kept_scene += 1
            scene_name = cur_scene
        else:
            hits = infer_people_from_text(blob, names)  # 同款长名优先撞名
            if hits:
                scene_name = hits[0]
                r["scene"] = scene_name
                filled_scene += 1
            else:
                scene_name = cur_scene
                if overwrite:
                    r["scene"] = ""
                empty += 1

        cur_props = r.get("props") if isinstance(r.get("props"), list) else []
        if cur_props and not overwrite:
            r["props"] = [str(x).strip() for x in cur_props if str(x).strip()]
            continue
        extra = props_by_scene.get(scene_name) or all_props
        props = infer_props(blob, extra=extra)
        # 若场景 catalog 声明了道具且出现在提示词，已含；再补全局
        if props:
            r["props"] = props
            filled_props += 1
        elif overwrite:
            r["props"] = []
    return {
        "filled_scene": filled_scene,
        "kept_scene": kept_scene,
        "filled_props": filled_props,
        "empty": empty,
        "names": names,
        "shots": len(rows or []),
        "catalog": catalog,
    }


def write_scene_props(csv_path, scenes_text="", overwrite=False):
    """读分镜 → fill_scene_props → 写回 shots_meta.scene / shots_meta.props。

    不改 CSV 五列；保留 meta 其他字段。
    """
    rows = read_shots(csv_path)
    stats = fill_scene_props(rows, scenes_text=scenes_text, overwrite=overwrite)
    meta = read_meta(csv_path) or {}
    changed = False
    written_scene = written_props = 0
    for i, r in enumerate(rows, 1):
        sid = str(i)
        slot = dict(meta.get(sid) or {})
        if "scene" in r:
            sc = str(r.get("scene") or "").strip()
            if sc:
                if slot.get("scene") != sc:
                    slot["scene"] = sc
                    changed = True
                written_scene += 1
            elif overwrite and "scene" in slot:
                slot.pop("scene", None)
                changed = True
        if "props" in r:
            props = r.get("props") if isinstance(r.get("props"), list) else []
            props = [str(x).strip() for x in props if str(x or "").strip()]
            if props:
                if slot.get("props") != props:
                    slot["props"] = props
                    changed = True
                written_props += 1
            elif overwrite and "props" in slot:
                slot.pop("props", None)
                changed = True
        meta[sid] = slot
    # 剧集级场景清单（特殊键，下游可读；不影响按镜迭代时需跳过 _ 前缀）
    catalog = stats.get("catalog") or []
    cat_lines = []
    try:
        import scenesheet
        cat_lines = scenesheet.lines_from_scene_items(catalog)
    except Exception:
        cat_lines = ["%s：%s" % (c.get("name"), c.get("desc") or "") for c in catalog]
    if cat_lines:
        prev = meta.get("_scenes")
        if prev != cat_lines:
            meta["_scenes"] = cat_lines
            changed = True
    if changed:
        write_meta(csv_path, meta)
    stats["written_scene"] = written_scene
    stats["written_props"] = written_props
    stats["changed"] = changed
    stats["ok"] = True
    stats["csv"] = csv_path
    return stats

# ══════════════════════════════════════════════════════════════════════
# 产物清点（界面用来显示「哪几镜已生成」）
# ══════════════════════════════════════════════════════════════════════

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
VIDEO_EXT = (".mp4", ".webm", ".mov", ".mkv")
VOICE_EXT = (".wav", ".mp3", ".m4a", ".flac")


def _list_files(folder):
    try:
        return sorted(os.listdir(folder))
    except OSError:
        return []


def scan_artifacts(episode_dir, shots):
    """扫出每镜的产物（图/视频/配音）与版本号。

    产物命名沿用既有约定：`镜NNN`（3 位补零），
    版本后缀 `_vN` 是本项目新增（重生成时旧版保留）。
    返回 {sid: {"image":…, "video":…, "voice":…, "versions":[…]}}。
    """
    ep = episode_dir or ""
    shots_dir = os.path.join(ep, "shots")
    clips_dir = os.path.join(ep, "clips")
    voices_dir = os.path.join(ep, "voices")

    def collect(folder, exts):
        """{镜号(int): {版本(int|0): 文件名}}"""
        out = {}
        for fn in _list_files(folder):
            base, ext = os.path.splitext(fn)
            if ext.lower() not in exts:
                continue
            m = re.search(r"镜\s*(\d+)", base)
            if not m:
                continue
            no = int(m.group(1))
            mv = re.search(r"_v(\d+)$", base)
            ver = int(mv.group(1)) if mv else 0
            out.setdefault(no, {})[ver] = os.path.join(folder, fn)
        return out

    imgs = collect(shots_dir, IMAGE_EXT)
    vids = collect(clips_dir, VIDEO_EXT)
    voic = collect(voices_dir, VOICE_EXT)

    result = {}
    for i, s in enumerate(shots or [], 1):
        sid = s.get("_sid") or str(i)
        iv = imgs.get(i, {})
        vv = vids.get(i, {})
        ov = voic.get(i, {})
        versions = []
        for ver in sorted(iv):
            versions.append({"v": ver or 1, "file": iv[ver]})
        # 无后缀的 镜NNN 是当前成片；_vN 是重生成时留下的旧版。
        # 不能用 max(版本号)，否则 镜006_v1 会被当成比 镜006 更新，预览会打开旧图。
        def current(d):
            if not d:
                return None
            if 0 in d:
                return d[0]
            return d[max(d)]
        result[sid] = {
            "image": current(iv),
            "video": current(vv),
            "voice": current(ov),
            "versions": versions,
            "has_image": bool(iv),
            "has_video": bool(vv),
            "has_voice": bool(ov),
        }
    return result


# ══════════════════════════════════════════════════════════════════════
# 分镜 SSOT 对齐（CSV 权威）—— 剧本→成片链路补缺
# ══════════════════════════════════════════════════════════════════════

def prompt_too_short(text, min_chars=None):
    """画面提示词是否短到像被截断（如「近景，苏」）。"""
    n = int(MIN_PROMPT_CHARS if min_chars is None else min_chars)
    return len(str(text or "").strip()) < n


def short_prompt_report(rows, min_chars=None):
    """扫描 CSV 行，返回短提示词镜列表。"""
    out = []
    for i, r in enumerate(rows or [], 1):
        p = (r.get("画面提示词") if isinstance(r, dict) else "") or ""
        if prompt_too_short(p, min_chars=min_chars):
            out.append({
                "sid": str(r.get("_sid") or i),
                "index": i,
                "shot_no": (r.get("镜号") if isinstance(r, dict) else i),
                "len": len(str(p).strip()),
                "prompt": str(p).strip()[:40],
            })
    return out


def reconcile_episode_ssot(csv_path, reset_generating=True):
    """以 CSV 为唯一权威，修剪 shots_meta 孤儿键、复位卡死 generating。

    **不删** shots/ 目录下的图文件（只报告 orphan_shot_files 建议）；
    避免误删用户历史 takes。导出侧应只打 CSV 有的镜号。

    返回 {ok, csv_shots, meta_pruned, status_fixed, short_prompts, changed, ...}。
    """
    rows = read_shots(csv_path)
    meta = read_meta(csv_path) or {}
    valid = set()
    for i, r in enumerate(rows, 1):
        valid.add(str(i))
        sid = str((r or {}).get("_sid") or i)
        valid.add(sid)

    kept = {}
    pruned = []
    for k, v in list(meta.items()):
        ks = str(k)
        if ks.startswith("_"):
            kept[ks] = v
            continue
        if ks in valid:
            kept[ks] = v
        else:
            pruned.append(ks)

    status_fixed = []
    for i, r in enumerate(rows, 1):
        sid = str(i)
        slot = kept.get(sid)
        if not isinstance(slot, dict):
            continue
        if reset_generating and str(slot.get("status") or "") == "generating":
            slot = dict(slot)
            slot["status"] = "empty"
            kept[sid] = slot
            status_fixed.append(sid)

    short_prompts = short_prompt_report(rows)
    changed = bool(pruned) or bool(status_fixed)
    if changed:
        write_meta(csv_path, kept, backup=True)

    # 磁盘孤儿图（仅报告，不删）
    orphan_shot_files = []
    ep = os.path.dirname(os.path.abspath(csv_path))
    shots_dir = os.path.join(ep, "shots")
    if os.path.isdir(shots_dir):
        for fn in sorted(os.listdir(shots_dir)):
            base, ext = os.path.splitext(fn)
            if ext.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                continue
            m = re.search(r"镜\s*(\d+)", base)
            if not m:
                continue
            if re.search(r"_v\d+$", base):
                continue
            idx = int(m.group(1))
            if str(idx) not in valid:
                orphan_shot_files.append(fn)

    return {
        "ok": True,
        "csv_shots": len(rows),
        "meta_keys_kept": sorted([k for k in kept.keys() if not str(k).startswith("_")],
                                 key=lambda x: int(x) if str(x).isdigit() else 999),
        "meta_pruned": pruned,
        "status_fixed": status_fixed,
        "short_prompts": short_prompts,
        "orphan_shot_files": orphan_shot_files,
        "changed": changed,
    }
