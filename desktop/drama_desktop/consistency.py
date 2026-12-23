# -*- coding: utf-8 -*-
"""角色一致性 · 生成后校验（P2-1 的「生成后校验」环节）。

━━━ 为什么需要它 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
「角色一致性」光靠提示词和参考图是**不保证**的：参考图喂进去了，
模型照样可能把女主画成另一个人。用户不可能逐张肉眼比对几十镜，
所以必须有一个**自动的、生成后的**检查，把「哪几镜可能漂了」指出来。

━━━ 它到底在做什么（务必如实理解）━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
这是一个**启发式**检查，不是人脸识别，也不是鉴定。它比较的是
「画面整体感知特征」，判据只有两条：

  ① 该镜产物 vs 该镜指定的参考图  —— 漂了没有
  ② 同集各镜产物 两两之间          —— 各镜之间像不像

用的是两个经典指标（零额外依赖，PIL + numpy 而已）：
  · **pHash**（DCT 感知哈希）：对缩放、压缩、亮度微变鲁棒，
    抓「构图 + 大体色调」是否一致；
  · **色调直方图**（HSV 的 H，按 S·V 加权）：抓「人物肤色/发色/服装主色」。

两者加权 = 综合相似度（0..1，越大越像）。

━━━ 阈值是怎么定的（不要凭感觉改）━━━━━━━━━━━━━━━━━━━━━━━━━━━━
阈值由**真实产物标定**得出（见 `_t_consistency.py` 的标定输出），
分三档：>=OK 通过；WARN~OK 提示；< WARN 告警。

⚠️ **同一个角色在不同姿势/景别/光照下，分数天然就不高** —— 这是
感知哈希的固有局限。所以：
  · 绝对分只作参考，**更重要的是「同集内的相对离群」**：
    某镜显著低于同集中位数 → 那一镜大概率真的漂了；
  · 报告里每一条都带 `level` 和 `note`，界面据此显示「提示/告警」，
    **不做自动拦截**（绝不因为一个启发式判断就阻断用户生成）。

━━━ 安全约束 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
**纯只读**：只 open 图片文件读取，绝不写、绝不删、绝不改任何产物。
"""

import math
import os

# ── 阈值（由标定集实测得出，见模块文档）──────────────────────────────
# 标定集（合成真值，9 张）：负例最高 0.792（换服装色+换发色），
# 正例最低 0.723（同角色换机位换背景）→ TH_OK 取 0.80，
# 保证「负例绝不判 ok」（不漏报）、「正例绝不判 bad」（不误报）。
TH_OK = 0.80        # >= 判通过
TH_WARN = 0.68      # [WARN, OK) 提示；< WARN 告警

# ── 权重（经标定修正，务必理解为什么这样分）──────────────────────────
# 最初把 pHash（空间结构）设为主力，标定后**方向是错的**：
# 换服装/发色（角色漂移的最强信号）得分 0.833，而整体位移只挪几像素
# 却掉到 0.776 —— 相当于「换了个人」比「挪了下镜头」更像。
#
# 对「角色一致性」这个目标，**颜色分布才是主信号**：
#   · 同一角色换姿势/景别/机位 → 颜色统计几乎不变 → 该判「像」
#   · 换了角色（肤色/发色/服装色变）→ 颜色统计明显变 → 该判「不像」
#
# ⚠️ 但只用**色相**会漏一类真实差异（实测踩到）：色相分不出
# 「浅蓝背景」和「深蓝背景」——两者色相相同、明度天差地别。
# 一集里换了个场景（白天 → 夜晚），画面完全变了却判「一致」。
# 所以补一个**整体明度**特征，并用「容差式」比对：
#   · 小幅亮度波动（打光/曝光，ΔV≈0.13）→ 几乎不罚，仍是同一镜
#   · 大幅明暗差异（白天 vs 夜景，ΔV≈0.7）→ 重罚
# 这比最初的「明度直方图」稳：直方图对整体平移过敏（硬分档边界），
# 而「均值 + 容差」只关心整体亮度差了多少。
W_HUE = 0.62        # 色相直方图（S·V 加权，环形）—— 主信号：人物主色
W_PHASH = 0.24      # 感知哈希 —— 兜底「画面内容明显不同」（中心裁剪后，抗位移）
W_BRIGHT = 0.14     # 整体明度（容差式）—— 抓「换场景/昼夜」这类大差异

# 明度容差：ΔV 到这个量级时相似度衰减到约 1/e
BRIGHT_TOL = 0.35

# pHash 参数：先缩到 32x32，DCT 后取左上 8x8 低频
_PH_SIZE = 32
_PH_LOW = 8
# pHash 前先中心裁剪掉四周，降低「整体位移/边框」的敏感度
_PH_CROP = 0.10

# 色相直方图：H 分 12 档（每档 30°）
_HUE_BINS = 12

# 离群检测：样本太少时 MAD 不可靠，直接跳过
_MIN_FOR_OUTLIER = 4
_MAD_K = 2.5        # 低于 median - k*MAD 视为离群

# 参考图允许的扩展名（与桌面端 REF_EXTS 一致）
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


# ══════════════════════════════════════════════════════════════════
# 图像特征提取
# ══════════════════════════════════════════════════════════════════

def _dct_matrix(n):
    """DCT-II 变换矩阵（n×n），用于手写 pHash（避免依赖 scipy）。"""
    import numpy as np
    k = np.arange(n)
    m = np.cos(math.pi * (2 * k[None, :] + 1) * k[:, None] / (2.0 * n))
    m[0, :] *= math.sqrt(1.0 / n)
    m[1:, :] *= math.sqrt(2.0 / n)
    return m


_DCT_CACHE = {}


def _get_dct(n):
    if n not in _DCT_CACHE:
        _DCT_CACHE[n] = _dct_matrix(n)
    return _DCT_CACHE[n]


def features(path):
    """把一张图提成可比对的特征。失败返回 None（调用方跳过这一张）。

    返回：
      {"phash": int(64bit),          # 感知哈希（空间结构，兜底）
       "hue":   np.ndarray(12),      # 色相直方图（主信号）
       "skin":  float,               # 肤色占比（人脸/皮肤量的粗略代理）
       "color": np.ndarray(12),      # 中心区色相（人物通常居中）
       "bright": float}              # 整体明度（抓换场景/昼夜）
    """
    try:
        import numpy as np
        from PIL import Image, ImageOps
    except Exception:
        return None
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")

            # ── pHash：中心裁剪 → 灰度 → 32x32 → DCT → 左上 8x8 ──
            w, h = im.size
            cx = int(w * _PH_CROP)
            cy = int(h * _PH_CROP)
            core = im.crop((cx, cy, max(cx + 1, w - cx), max(cy + 1, h - cy)))
            g = core.convert("L").resize((_PH_SIZE, _PH_SIZE), Image.LANCZOS)
            a = np.asarray(g).astype(np.float64)
            d = _get_dct(_PH_SIZE) @ a @ _get_dct(_PH_SIZE).T
            low = d[:_PH_LOW, :_PH_LOW].copy()
            low[0, 0] = 0.0                       # 去掉 DC（整体亮度）
            med = float(np.median(low))
            bits = (low > med).flatten()
            ph = 0
            for b in bits:
                ph = (ph << 1) | (1 if b else 0)

            # ── 色相直方图（按 S·V 加权，暗/灰像素不计）──
            small = im.resize((96, 96), Image.LANCZOS)
            hsv = np.asarray(small.convert("HSV")).astype(np.float64)
            hh = hsv[:, :, 0] * (360.0 / 255.0)   # PIL 的 H 是 0..255
            ss = hsv[:, :, 1] / 255.0
            vv = hsv[:, :, 2] / 255.0
            wgt = ss * vv
            hue = np.zeros(_HUE_BINS, dtype=np.float64)
            if wgt.sum() > 1e-6:
                idx = np.clip((hh / (360.0 / _HUE_BINS)).astype(np.int32),
                              0, _HUE_BINS - 1)
                np.add.at(hue, idx.flatten(), wgt.flatten())
                hue /= (hue.sum() or 1.0)

            # ── 肤色占比（粗代理）：H 在 0~50°，S 适中，V 偏亮 ──
            skin_mask = ((hh < 50.0) & (ss > 0.10) & (ss < 0.75) & (vv > 0.35))
            skin = float(skin_mask.mean())

            # ── 整体明度：用**中位数**而非均值，抗「一小块极亮/极暗」干扰 ──
            bright = float(np.median(vv))

            # ── 中心区色相（人物通常居中）──
            cw, ch = small.size
            c0, c1 = int(cw * 0.25), int(cw * 0.75)
            r0, r1 = int(ch * 0.15), int(ch * 0.85)
            hsv_c = hsv[r0:r1, c0:c1]
            hh_c = hsv_c[:, :, 0] * (360.0 / 255.0)
            ss_c = hsv_c[:, :, 1] / 255.0
            vv_c = hsv_c[:, :, 2] / 255.0
            wc = ss_c * vv_c
            color = np.zeros(_HUE_BINS, dtype=np.float64)
            if wc.sum() > 1e-6:
                ic = np.clip((hh_c / (360.0 / _HUE_BINS)).astype(np.int32),
                             0, _HUE_BINS - 1)
                np.add.at(color, ic.flatten(), wc.flatten())
                color /= (color.sum() or 1.0)

            return {"phash": ph, "hue": hue, "skin": skin,
                    "color": color, "bright": bright}
    except Exception:
        return None


# ══════════════════════════════════════════════════════════════════
# 比对
# ══════════════════════════════════════════════════════════════════

def _hamming(a, b):
    return bin((a ^ b) & 0xFFFFFFFFFFFFFFFF).count("1")


def _smooth_hist(h, circular=False):
    """给直方图做一档平滑 —— 解决「整体小幅平移就完全错开」的固有问题。

    ⚠️ 为什么必须做：直方图是**硬分档**的。整体亮度×0.85 这种单调变化，
    会把所有像素推到隔壁档，两个直方图**完全不重叠** → Bhattacharyya 掉到
    接近 0 → 明明是同一张图却被判「不像」。实测踩过：亮度微降只有 0.750，
    比「换了一身衣服」还低 —— 判据方向是反的。

    平滑后相邻档位有重叠，小幅平移只损失一点相似度，符合直觉。
    circular=True 用于**色相**（0° 与 330° 是相邻的，是个环）。
    """
    import numpy as np
    h = np.asarray(h, dtype=np.float64)
    if h.size == 0:
        return h
    k = np.array([0.25, 0.5, 0.25])
    if circular:
        out = np.convolve(np.concatenate([h[-1:], h, h[:1]]), k, mode="valid")
    else:
        out = np.convolve(np.concatenate([h[:1], h, h[-1:]]), k, mode="valid")
    s = out.sum()
    return out / s if s > 1e-9 else out


def _hist_sim(a, b, circular=False):
    """两个归一化直方图的相似度（Bhattacharyya 系数，0..1，越大越像）。

    ⚠️ 不用余弦：直方图是**概率分布**，余弦会忽略「质量去哪了」；
    Bhattacharyya 对分布的整体形状敏感，正是我们要的。
    比对前先平滑（见 `_smooth_hist`），避免硬分档的边界效应。
    """
    import numpy as np
    a = _smooth_hist(a, circular=circular)
    b = _smooth_hist(b, circular=circular)
    bc = float(np.sum(np.sqrt(np.clip(a, 0, None) * np.clip(b, 0, None))))
    return max(0.0, min(1.0, bc))


def compare(fa, fb):
    """两个特征 → 相似度明细。返回 {"score","phash","hue","skin","bright"}。"""
    import math as _m
    bits = _PH_LOW * _PH_LOW
    p_sim = max(0.0, 1.0 - _hamming(fa["phash"], fb["phash"]) / float(bits))
    h_sim = _hist_sim(fa["hue"], fb["hue"], circular=True)
    # 中心区色相是「人物主色」的更好代理，与全局色相取平均
    c_sim = _hist_sim(fa["color"], fb["color"], circular=True)
    hue_sim = 0.5 * h_sim + 0.5 * c_sim
    # 明度：容差式（小幅波动几乎不罚，大差异重罚）
    dv = abs(float(fa["bright"]) - float(fb["bright"]))
    b_sim = _m.exp(-(dv / BRIGHT_TOL) ** 2)
    # 肤色占比差 → 相似度（差 0.10 以内基本算同一角色）
    sk = max(0.0, 1.0 - abs(float(fa["skin"]) - float(fb["skin"])) / 0.25)
    tw = W_HUE + W_PHASH + W_BRIGHT
    score = (W_HUE * hue_sim + W_PHASH * p_sim + W_BRIGHT * b_sim) / tw
    # 肤色是强信号：只在「明显不同」时施加惩罚，避免误伤（浅肤色/暖光）
    if sk < 0.5:
        score *= (0.85 + 0.15 * sk / 0.5)
    return {"score": round(score, 4), "phash": round(p_sim, 4),
            "hue": round(hue_sim, 4), "skin": round(sk, 4),
            "bright": round(b_sim, 4)}


def level_of(score, th_ok=TH_OK, th_warn=TH_WARN):
    if score is None:
        return "skip"
    if score >= th_ok:
        return "ok"
    if score >= th_warn:
        return "warn"
    return "bad"


# ══════════════════════════════════════════════════════════════════
# 参考图定位
# ══════════════════════════════════════════════════════════════════


def _norm_ref_names(val):
    """把 shots_meta.ref_image（list / 'a|b' / 单名）归一成文件名列表。

    切勿对 list 直接 str()——会得到 "['苏小满.png', ...]"，resolve_ref 全失败。
    """
    try:
        import refbind
        return refbind._norm_ref_image(val)
    except Exception:
        if isinstance(val, (list, tuple)):
            return [str(x).strip() for x in val if str(x or "").strip()]
        if val:
            return [x.strip() for x in str(val).split("|") if x.strip()]
        return []


def resolve_ref(name, episode_dir, kind="character"):
    """参考素材名 → 绝对路径。找不到返回 ""。

    与取镜节点 `_resolve_ref_file` 的查找顺序保持一致：
    ① 剧集目录/refs/<kind>/  ② 剧集目录/refs/（兼容历史平铺）
    ③ 剧集目录/  ④ 原样当绝对路径。

    ⭐ ① 必须在前：定妆照现在落在 refs/character/、场景图落在 refs/scene/，
    少了这一条，新上传的图在一致性校验里会「找不到」而被误判成缺参考图。
    ② 保留是为了老剧集（早期 ref_image 就平铺在 refs/ 根下）。
    """
    name = (name or "").strip()
    if not name:
        return ""
    if os.path.isabs(name) and os.path.isfile(name):
        return name
    for c in (os.path.join(episode_dir or "", "refs", kind, name),
              os.path.join(episode_dir or "", "refs", name),
              os.path.join(episode_dir or "", name)):
        try:
            if os.path.isfile(c):
                return c
        except OSError:
            continue
    return ""


# ══════════════════════════════════════════════════════════════════
# 主入口
# ══════════════════════════════════════════════════════════════════

def check_episode(episode_dir, rows, meta, artifacts=None,
                  th_ok=TH_OK, th_warn=TH_WARN):
    """对一集做一致性校验。**只读**。

    参数：
      episode_dir —— 剧集目录
      rows        —— storyboard.read_shots() 的结果（含 _sid）
      meta        —— storyboard.read_meta() 的结果（含每镜 ref_image）
      artifacts   —— storyboard.scan_artifacts() 的结果；不给就自己扫

    返回结构见模块顶部注释；`available=False` 表示环境缺 PIL/numpy。
    """
    try:
        import numpy  # noqa: F401
        from PIL import Image  # noqa: F401
    except Exception as e:
        return {"ok": False, "available": False,
                "reason": "缺 Pillow/numpy，无法做生成后校验（%s）" % e,
                "shots": [], "summary": {"verdict": "skip", "checked": 0}}

    if artifacts is None:
        try:
            import storyboard
            artifacts = storyboard.scan_artifacts(episode_dir, rows)
        except Exception:
            artifacts = {}

    meta = meta or {}
    feat_cache = {}

    def F(p):
        if p not in feat_cache:
            feat_cache[p] = features(p)
        return feat_cache[p]

    shots_out = []
    scored = []          # [(sid, index, score)]
    checked = skipped = 0
    reasons = {}

    for i, r in enumerate(rows or [], 1):
        sid = r.get("_sid") or str(i)
        m = meta.get(sid) or {}
        a = (artifacts or {}).get(sid) or {}
        out_rel = a.get("image")
        ref_names = _norm_ref_names(m.get("ref_image"))
        ref_name = ref_names[0] if ref_names else ""
        scene_name = str(m.get("ref_scene") or "").strip()
        rec = {"sid": sid, "index": i, "shot_no": r.get("镜号", str(i)),
               "ref": ref_names if len(ref_names) > 1 else ref_name,
               "scene": scene_name, "out": out_rel, "score": None,
               "phash": None, "hue": None, "level": "skip", "note": ""}

        if not out_rel:
            rec["note"] = "还没有分镜图，无从校验"
            reasons["no_image"] = reasons.get("no_image", 0) + 1
            skipped += 1
            shots_out.append(rec)
            continue
        if not os.path.isfile(out_rel):
            rec["note"] = "分镜图文件不在了"
            reasons["missing_file"] = reasons.get("missing_file", 0) + 1
            skipped += 1
            shots_out.append(rec)
            continue
        if not ref_names:
            rec["note"] = "本镜没配参考图 —— 拿不到比对基准"
            reasons["no_ref"] = reasons.get("no_ref", 0) + 1
            skipped += 1
            shots_out.append(rec)
            continue
        fo = F(out_rel)
        if fo is None:
            rec["note"] = "图片读不出（可能损坏或格式不支持）"
            reasons["unreadable"] = reasons.get("unreadable", 0) + 1
            skipped += 1
            shots_out.append(rec)
            continue
        # 多参考：逐个比对，取最高分（主角色优先排在 list 前面）
        best_cm = None
        best_ref = ""
        for rn in ref_names:
            rp = resolve_ref(rn, episode_dir, kind="character")
            if not rp:
                continue
            fr = F(rp)
            if fr is None:
                continue
            cm_try = compare(fr, fo)
            if best_cm is None or float(cm_try.get("score") or 0) > float(best_cm.get("score") or 0):
                best_cm = cm_try
                best_ref = rn
        if best_cm is None:
            rec["note"] = "参考图「%s」找不到" % ("|".join(ref_names))
            reasons["ref_missing"] = reasons.get("ref_missing", 0) + 1
            skipped += 1
            shots_out.append(rec)
            continue
        ref_name = best_ref or ref_name
        rec["ref"] = ref_names if len(ref_names) > 1 else ref_name
        cm = best_cm
        rec.update(cm)
        rec["level"] = level_of(cm["score"], th_ok, th_warn)
        rec["note"] = {"ok": "与参考图一致",
                       "warn": "与参考图有偏差，建议看一眼",
                       "bad": "与参考图差异较大，角色可能漂了"}[rec["level"]]
        checked += 1
        scored.append((sid, i, cm["score"]))
        shots_out.append(rec)

    # ── 同集统计量（**与离群检测解耦**）─────────────────────────────
    # ⚠️ 曾经把中位数/MAD 的计算写在 `if len(scored) >= _MIN_FOR_OUTLIER`
    # 里面 —— 结果只有 2~3 镜时，界面拿到的 median/mad/min/max 全是 None，
    # 明明校验了却显示不出任何统计（实测踩到）。统计量只要 ≥1 镜就该有；
    # 只有**离群判定**才需要足够样本（MAD 在样本太少时不可靠）。
    outliers = []
    med = mad = None
    if scored:
        vals = sorted(s for _, _, s in scored)
        n = len(vals)
        med = (vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2.0)
        devs = sorted(abs(v - med) for v in vals)
        mad = (devs[n // 2] if n % 2 else (devs[n // 2 - 1] + devs[n // 2]) / 2.0)
    if len(scored) >= _MIN_FOR_OUTLIER and mad and mad > 1e-6:
        cut = med - _MAD_K * mad
        for sid, i, s in scored:
            # ⚠️ 必须同时满足「低于统计门槛」**且**「绝对分也没过 OK 线」。
            # 只用统计门槛会误报（实测踩到）：当全组分数都极高（0.98+）时
            # MAD 极小，门槛被压到 0.95 附近，于是「只挪了 2 像素」的镜
            # （0.88）也被当成离群 —— 而 0.88 明明是好分数。
            # 加绝对下限后：只有**确实偏低**的镜才会被点名。
            if s < cut and s < th_ok:
                outliers.append({
                    "sid": sid, "index": i, "score": round(s, 4),
                    "median": round(med, 4),
                    "note": "同集里明显偏低（中位 %.2f），最可能角色不一致" % med,
                })
                for rec in shots_out:
                    if rec["sid"] == sid and rec["level"] != "bad":
                        rec["level"] = "bad"
                        rec["note"] = outliers[-1]["note"]

    # ── 同集两两相似度（直接命中「各镜人物长得不一样」）────────────
    pairwise = None
    if len(scored) >= 2:
        feats = {}
        for sid, i, _ in scored:
            rec = next((x for x in shots_out if x["sid"] == sid), None)
            if rec and rec.get("out"):
                f = F(rec["out"])
                if f is not None:
                    feats[sid] = f
        if len(feats) >= 2:
            ids = list(feats)
            vals = []
            worst = None
            for x in range(len(ids)):
                for y in range(x + 1, len(ids)):
                    s = compare(feats[ids[x]], feats[ids[y]])["score"]
                    vals.append(s)
                    if worst is None or s < worst[2]:
                        worst = (ids[x], ids[y], s)
            if vals:
                pairwise = {
                    "pairs": len(vals),
                    "avg": round(sum(vals) / len(vals), 4),
                    "min": round(min(vals), 4),
                    "worst": [worst[0], worst[1]] if worst else [],
                    "note": ("同集各镜之间的整体相似度；越低说明各镜画面差异越大"
                             "（跨镜一致性越弱）"),
                }

    # ── 汇总裁决 ───────────────────────────────────────────────────
    levels = [r["level"] for r in shots_out]
    n_ok = levels.count("ok")
    n_warn = levels.count("warn")
    n_bad = levels.count("bad")
    scores = [s for _, _, s in scored]
    if n_bad:
        verdict = "bad"
    elif n_warn:
        verdict = "warn"
    elif n_ok:
        verdict = "ok"
    else:
        verdict = "skip"

    if verdict == "skip":
        if checked == 0 and reasons.get("no_ref"):
            headline = "本集还没有镜配了参考图，无法校验角色一致性"
        elif checked == 0 and reasons.get("no_image"):
            headline = "本集还没有分镜图，无法校验"
        else:
            headline = "没有可校验的镜（缺产物或缺参考图）"
    else:
        parts = []
        if n_ok:
            parts.append("%d 镜通过" % n_ok)
        if n_warn:
            parts.append("%d 镜有偏差" % n_warn)
        if n_bad:
            parts.append("%d 镜差异较大" % n_bad)
        headline = "、".join(parts) + "（共校验 %d 镜）" % checked
        if outliers:
            headline += "；其中 %d 镜在同集里明显偏低" % len(outliers)

    return {
        "ok": True,
        "available": True,
        "episode_dir": episode_dir,
        "thresholds": {"ok": th_ok, "warn": th_warn,
                       "weights": {"phash": W_PHASH, "hue": W_HUE}},
        "shots": shots_out,
        "summary": {
            "verdict": verdict, "headline": headline,
            "checked": checked, "skipped": skipped,
            "ok": n_ok, "warn": n_warn, "bad": n_bad,
            "avg": round(sum(scores) / len(scores), 4) if scores else None,
            "median": round(med, 4) if med is not None else None,
            "mad": round(mad, 4) if mad is not None else None,
            "min": round(min(scores), 4) if scores else None,
            "max": round(max(scores), 4) if scores else None,
            "outliers": outliers,
            "pairwise": pairwise,
            "reasons": reasons,
            "disclaimer": ("这是**启发式**提示，不是人脸识别：同一角色换姿势/景别/"
                           "光照时分数天然会降。请把它当「该看哪几镜」的路标，"
                           "而不是判决。"),
        },
    }



# ══════════════════════════════════════════════════════════════════
# P1-5：Vision / 多模态一致性抽检（生成后）
# ══════════════════════════════════════════════════════════════════
# 定位：在启发式 pHash/色相之外，用 Vision 模型「抽几镜」核对角色/场景
# 是否漂。仍然只做提示，不自动阻断出图。
#
# 网络调用由调用方注入 chat_fn（app 里打 OpenAI 兼容 /chat/completions）。
# mock_results 供离线冒烟：不触网也能跑通编排与 UI 接线。

import base64
import io
import json as _json
import re as _re


_VISION_MODEL_HINTS = (
    "gpt-4o", "gpt-4.1", "gpt-4-vision", "gpt-4-turbo",
    "gemini", "claude-3", "claude-4", "claude-sonnet", "claude-opus",
    "qwen-vl", "qwen2-vl", "qwen2.5-vl", "qwen3-vl",
    "llava", "internvl", "minicpm-v", "glm-4v", "glm-4.1v",
    "step-1v", "yi-vision", "moonshot-v1-vision", "doubao-vision",
    "skylark-vision", "vision", "-vl-", "-vl",
)


def looks_like_vision_model(name):
    n = str(name or "").strip().lower()
    if not n:
        return False
    return any(h in n for h in _VISION_MODEL_HINTS)


def resolve_vision_settings(settings):
    """从 settings 解析 Vision 端点。

    优先 vision_*；若 vision_model 空而 llm_model 像多模态，可复用 llm_*。
    返回 dict: base/key/model/source/ok/reason
    """
    s = settings or {}
    v_base = str(s.get("vision_base_url") or "").strip()
    v_key = str(s.get("vision_api_key") or "").strip()
    v_model = str(s.get("vision_model") or "").strip()
    l_base = str(s.get("llm_base_url") or "").strip()
    l_key = str(s.get("llm_api_key") or "").strip()
    l_model = str(s.get("llm_model") or "").strip()

    base = v_base or l_base
    key = v_key or l_key
    source = "vision" if (v_base or v_key or v_model) else "llm"

    if v_model:
        model = v_model
        source = "vision"
    elif looks_like_vision_model(l_model) and (v_base or l_base) and (v_key or l_key):
        model = l_model
        source = "llm_multimodal"
    else:
        model = v_model

    if not (base and key and model):
        why = []
        if not base:
            why.append("缺 base_url（vision_base_url 或 llm_base_url）")
        if not key:
            why.append("缺 api_key（vision_api_key 或 llm_api_key）")
        if not model:
            if l_model and not looks_like_vision_model(l_model):
                why.append(
                    "当前 llm_model=%s 看起来不是多模态；请在设置里填 vision_model"
                    "（如 gpt-4o / qwen-vl）或换支持图像的模型" % l_model)
            else:
                why.append("缺 vision_model（或可用的多模态 llm_model）")
        return {
            "ok": False, "base": base, "key": key, "model": model or "",
            "source": source, "reason": "；".join(why) or "Vision 未配置",
        }
    return {
        "ok": True, "base": base, "key": key, "model": model,
        "source": source, "reason": "",
    }


def image_to_data_url(path, max_side=768, quality=85):
    """读图 → data:image/jpeg;base64,...（缩边控 token）。失败返回 ""。"""
    try:
        from PIL import Image, ImageOps
    except Exception:
        return ""
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            w, h = im.size
            m = max(w, h)
            if m > max_side and m > 0:
                scale = float(max_side) / float(m)
                im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))),
                               Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=int(quality), optimize=True)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            return "data:image/jpeg;base64," + b64
    except Exception:
        return ""


def parse_vision_verdict(text):
    """从模型输出抠 JSON → {pass:bool, score:float|None, reasons:list, raw}。"""
    raw = str(text or "").strip()
    if not raw:
        return {"pass": False, "score": None, "reasons": ["模型返回为空"],
                "level": "fail", "raw": raw}
    blob = raw
    # fenced ```json ... ```
    m = _re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", raw, _re.I)
    if m:
        blob = m.group(1)
    else:
        i, j = raw.find("{"), raw.rfind("}")
        if i >= 0 and j > i:
            blob = raw[i:j + 1]
    data = None
    try:
        data = _json.loads(blob)
    except Exception:
        data = None
    if not isinstance(data, dict):
        low = raw.lower()
        if any(k in low for k in ("pass", "通过", "consistent", "一致")) and \
           not any(k in low for k in ("fail", "不通过", "inconsistent", "不一致", "漂移")):
            return {"pass": True, "score": None, "reasons": [raw[:240]],
                    "level": "pass", "raw": raw}
        return {"pass": False, "score": None,
                "reasons": ["无法解析 Vision 输出为 JSON", raw[:240]],
                "level": "fail", "raw": raw}

    # accept pass / ok / verdict
    passed = data.get("pass", data.get("ok", None))
    if passed is None:
        v = str(data.get("verdict") or data.get("level") or "").strip().lower()
        if v in ("pass", "ok", "通过", "consistent", "yes", "true"):
            passed = True
        elif v in ("fail", "bad", "不通过", "inconsistent", "no", "false"):
            passed = False
    if isinstance(passed, str):
        passed = passed.strip().lower() in ("1", "true", "yes", "ok", "pass", "通过")
    passed = bool(passed)

    score = data.get("score", data.get("confidence", None))
    try:
        score = float(score) if score is not None else None
    except Exception:
        score = None

    reasons = data.get("reasons") or data.get("reason") or data.get("issues") or []
    if isinstance(reasons, str):
        reasons = [reasons] if reasons.strip() else []
    if not isinstance(reasons, list):
        reasons = [str(reasons)]
    reasons = [str(x).strip() for x in reasons if str(x).strip()][:8]
    if not reasons:
        reasons = ["通过" if passed else "未通过（模型未给出具体原因）"]

    level = "pass" if passed else "fail"
    # soft warn band if model supplies score in (0.55, 0.75)
    if score is not None and passed is False and 0.55 <= score < 0.75:
        level = "warn"
    elif score is not None and passed and score < 0.55:
        level = "warn"
        passed = False
    return {"pass": passed, "score": score, "reasons": reasons,
            "level": level, "raw": raw[:800], "extra": {
                k: data.get(k) for k in ("issues", "notes", "focus")
                if k in data}}


def _vision_system_prompt(kind):
    kind = (kind or "character").strip().lower()
    if kind == "scene":
        focus = ("场景/环境一致性：布局、主要道具、色调氛围、建筑结构是否与参考场景图一致。"
                 "允许机位/景别/昼夜变化，但不应换成完全不同的地点。")
    elif kind == "both":
        focus = ("同时检查角色外形与场景环境是否与参考一致。"
                 "角色看脸型/发型/服装主色；场景看地点与关键道具。")
    else:
        focus = ("角色外形一致性：脸型、发型发色、服装主色、年龄气质是否与定妆/参考图为同一人。"
                 "允许姿势/表情/景别/光照变化；不应换成另一个人。")
    return (
        "你是短剧分镜质检助手。根据给定的参考图与生成图，判断一致性。\n"
        "关注点：%s\n"
        "只输出一个 JSON 对象，不要 Markdown，不要解释。字段：\n"
        '{"pass": true/false, "score": 0.0到1.0, "reasons": ["中文短句", ...]}\n'
        "score 越大越像；pass=true 表示可接受；reasons 写 1~3 条关键依据。"
    ) % focus


def build_vision_user_content(ref_data_url, shot_data_url, meta_hint="", kind="character"):
    """OpenAI 多模态 content 列表。"""
    hint = str(meta_hint or "").strip()
    text = "请比较【参考图】与【生成分镜图】的一致性。"
    if hint:
        text += "\n镜头信息：" + hint
    text += "\n第一张是参考图，第二张是生成图。按系统要求只输出 JSON。"
    return [
        {"type": "text", "text": text},
        {"type": "image_url", "image_url": {"url": ref_data_url}},
        {"type": "image_url", "image_url": {"url": shot_data_url}},
    ]


def _norm_shot_filter(shots_filter, rows):
    if shots_filter in (None, "", "all", "*", []):
        return None
    out = set()
    seq = shots_filter
    if isinstance(seq, (str, int)):
        seq = [seq]
    for x in seq:
        try:
            out.add(int(x))
        except Exception:
            xs = str(x).strip()
            if xs.isdigit():
                out.add(int(xs))
    return out or None


def check_episode_vision(episode_dir, rows, meta, artifacts=None,
                         chat_fn=None, shots_filter=None, kind="character",
                         mock_results=None, max_shots=12):
    """Vision 抽检。

    chat_fn(messages) -> str：由 app 注入；mock_results 非空时不调用。
    mock_results: dict[sid|index] -> {pass, reasons, score?} 或 list 对齐 rows。
    """
    meta = meta or {}
    artifacts = artifacts or {}
    kind = (kind or "character").strip().lower() or "character"
    want = _norm_shot_filter(shots_filter, rows)
    mock_map = {}
    if isinstance(mock_results, dict):
        mock_map = {str(k): v for k, v in mock_results.items()}
    elif isinstance(mock_results, list):
        for i, v in enumerate(mock_results, 1):
            mock_map[str(i)] = v

    shots_out = []
    reasons = {}
    checked = skipped = 0
    failed_ids = []
    used_mock = bool(mock_map) or (chat_fn is None and mock_results is not None)

    for i, r in enumerate(rows, 1):
        if want is not None and i not in want:
            continue
        sid = str(r.get("镜号") or i)
        m = meta.get(sid) or meta.get(str(i)) or {}
        # resolve output image
        out_rel = ""
        art = artifacts.get(sid) or artifacts.get(str(i)) or {}
        if isinstance(art, dict):
            out_rel = str(art.get("image") or art.get("shot") or art.get("path") or "")
        if not out_rel:
            # conventional shots/shot_XXX.png
            for cand in (
                os.path.join(episode_dir or "", "shots", "shot_%03d.png" % i),
                os.path.join(episode_dir or "", "shots", "shot_%03d.jpg" % i),
                os.path.join(episode_dir or "", "shots", "%s.png" % sid),
            ):
                if os.path.isfile(cand):
                    out_rel = cand
                    break
        if out_rel and not os.path.isabs(out_rel):
            cand2 = os.path.join(episode_dir or "", out_rel)
            if os.path.isfile(cand2):
                out_rel = cand2

        ref_names = _norm_ref_names(m.get("ref_image") or m.get("ref"))
        ref_name = ref_names[0] if ref_names else ""
        scene_name = str(m.get("ref_scene") or m.get("scene") or "").strip()
        rec = {
            "sid": sid, "index": i, "shot_no": r.get("镜号", str(i)),
            "ref": ref_name, "scene": scene_name, "out": out_rel or "",
            "level": "skip", "pass": None, "score": None,
            "reasons": [], "note": "", "provider": "mock" if mock_map else "vision",
        }

        if want is not None and len([x for x in shots_out if x.get("level") != "pending"]) >= 0:
            pass
        if checked >= int(max_shots or 12) and (sid not in mock_map and str(i) not in mock_map):
            # still allow explicit mock entries; otherwise soft-cap live calls
            if not mock_map:
                rec["note"] = "已达本次抽检上限（%d），跳过" % int(max_shots or 12)
                reasons["capped"] = reasons.get("capped", 0) + 1
                skipped += 1
                shots_out.append(rec)
                continue

        if not out_rel or not os.path.isfile(out_rel):
            rec["note"] = "还没有分镜图，无从 Vision 校验"
            reasons["no_image"] = reasons.get("no_image", 0) + 1
            skipped += 1
            shots_out.append(rec)
            continue

        # pick reference by kind
        ref_path = ""
        if kind in ("character", "both"):
            for rn in (ref_names or ([ref_name] if ref_name else [])):
                if not rn:
                    continue
                ref_path = resolve_ref(rn, episode_dir, kind="character")
                if ref_path:
                    ref_name = rn
                    break
            if not ref_path:
                # fallback: first file in refs/character
                cdir = os.path.join(episode_dir or "", "refs", "character")
                if os.path.isdir(cdir):
                    for fn in sorted(os.listdir(cdir)):
                        if os.path.splitext(fn)[1].lower() in IMAGE_EXTS:
                            ref_path = os.path.join(cdir, fn)
                            ref_name = fn
                            break
        if kind == "scene" or (kind == "both" and not ref_path):
            sn = scene_name or ref_name
            if sn:
                ref_path = resolve_ref(sn, episode_dir, kind="scene")
            if not ref_path:
                sdir = os.path.join(episode_dir or "", "refs", "scene")
                if os.path.isdir(sdir):
                    for fn in sorted(os.listdir(sdir)):
                        if os.path.splitext(fn)[1].lower() in IMAGE_EXTS:
                            ref_path = os.path.join(sdir, fn)
                            break

        if not ref_path:
            rec["note"] = "没有可用参考图（定妆/场景），无法 Vision 比对"
            reasons["no_ref"] = reasons.get("no_ref", 0) + 1
            skipped += 1
            shots_out.append(rec)
            continue

        # mock path
        mk = mock_map.get(sid) or mock_map.get(str(i)) or mock_map.get(i)
        if mk is not None:
            if isinstance(mk, bool):
                mk = {"pass": mk, "reasons": ["mock"]}
            if not isinstance(mk, dict):
                mk = {"pass": False, "reasons": [str(mk)]}
            passed = bool(mk.get("pass", mk.get("ok", False)))
            rs = mk.get("reasons") or mk.get("reason") or []
            if isinstance(rs, str):
                rs = [rs]
            score = mk.get("score", None)
            rec["pass"] = passed
            rec["score"] = score
            rec["reasons"] = list(rs)[:8] or (["mock 通过"] if passed else ["mock 未通过"])
            rec["level"] = "pass" if passed else "fail"
            rec["note"] = "；".join(rec["reasons"])
            rec["provider"] = "mock"
            checked += 1
            if not passed:
                failed_ids.append(i)
            shots_out.append(rec)
            continue

        if chat_fn is None:
            rec["note"] = "未配置 Vision 调用（无 chat_fn 且无 mock）"
            reasons["no_provider"] = reasons.get("no_provider", 0) + 1
            skipped += 1
            shots_out.append(rec)
            continue

        ref_url = image_to_data_url(ref_path)
        shot_url = image_to_data_url(out_rel)
        if not ref_url or not shot_url:
            rec["note"] = "图片读不出或无法编码"
            reasons["unreadable"] = reasons.get("unreadable", 0) + 1
            skipped += 1
            shots_out.append(rec)
            continue

        hint = "镜号=%s；画面=%s；角色参考=%s；场景=%s" % (
            sid,
            str(r.get("画面描述") or "")[:120],
            ref_name or os.path.basename(ref_path),
            scene_name or "",
        )
        messages = [
            {"role": "system", "content": _vision_system_prompt(kind)},
            {"role": "user",
             "content": build_vision_user_content(ref_url, shot_url, hint, kind)},
        ]
        try:
            raw = chat_fn(messages)
        except Exception as e:
            rec["note"] = "Vision 调用失败：%s" % e
            rec["level"] = "skip"
            reasons["api_error"] = reasons.get("api_error", 0) + 1
            skipped += 1
            shots_out.append(rec)
            continue

        verdict = parse_vision_verdict(raw)
        rec["pass"] = verdict.get("pass")
        rec["score"] = verdict.get("score")
        rec["reasons"] = list(verdict.get("reasons") or [])
        rec["level"] = verdict.get("level") or ("pass" if verdict.get("pass") else "fail")
        rec["note"] = "；".join(rec["reasons"])
        rec["raw"] = verdict.get("raw") or ""
        checked += 1
        if rec["level"] in ("fail", "warn") or not rec["pass"]:
            if rec["level"] == "warn":
                # warn counts as soft-fail for optional retry (user may still retry)
                failed_ids.append(i)
            else:
                failed_ids.append(i)
        shots_out.append(rec)

    n_pass = sum(1 for x in shots_out if x.get("level") == "pass")
    n_fail = sum(1 for x in shots_out if x.get("level") == "fail")
    n_warn = sum(1 for x in shots_out if x.get("level") == "warn")
    n_skip = sum(1 for x in shots_out if x.get("level") == "skip")
    if n_fail:
        verdict = "fail"
    elif n_warn:
        verdict = "warn"
    elif n_pass:
        verdict = "pass"
    else:
        verdict = "skip"

    if verdict == "skip":
        if reasons.get("no_provider"):
            headline = "Vision 未配置或不可用"
        elif reasons.get("no_ref"):
            headline = "没有参考图，无法 Vision 抽检"
        elif reasons.get("no_image"):
            headline = "还没有分镜图，无法 Vision 抽检"
        else:
            headline = "没有可抽检的镜"
    else:
        parts = []
        if n_pass:
            parts.append("%d 镜通过" % n_pass)
        if n_warn:
            parts.append("%d 镜存疑" % n_warn)
        if n_fail:
            parts.append("%d 镜未通过" % n_fail)
        headline = "、".join(parts) + "（Vision 抽检 %d 镜）" % checked
        if failed_ids:
            headline += "；建议重试镜 %s" % ",".join(str(x) for x in failed_ids)

    return {
        "ok": True,
        "available": True,
        "mode": "vision",
        "kind": kind,
        "used_mock": bool(used_mock and mock_map),
        "episode_dir": episode_dir,
        "shots": shots_out,
        "failed_shots": list(failed_ids),
        "summary": {
            "verdict": verdict,
            "headline": headline,
            "checked": checked,
            "skipped": skipped,
            "pass": n_pass,
            "warn": n_warn,
            "fail": n_fail,
            "skip": n_skip,
            "reasons": reasons,
            "disclaimer": (
                "Vision 抽检是抽样质检提示，不是法律鉴定；"
                "姿势/景别/光照变化可能导致误报。未通过镜可一键重试区二。"
            ),
        },
    }
