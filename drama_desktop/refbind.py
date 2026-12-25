# -*- coding: utf-8 -*-
"""P0 参考资产：自动绑定 / zone2 硬约束 / 路径收集（供 remote 同步）。

不改 CSV 五列；只读写 shots_meta.json 的 ref_image / ref_scene。
"""
from __future__ import annotations

import os
import re

import storyboard

REF_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")

def is_stub_ref(path, min_bytes=12000, max_unique=48):
    """可解码但无内容的占位图（纯色/近纯色或过小）。

    实测：媒婆/沈砚白/场景 stub ≈2.8KB 纯色；真定妆照通常 >100KB。
    这类图若当参考喂给 Gemini，权重远高于文字，会把情节带飞。
    remote SD 虽不吃参考，但 autobind/gate 会把 stub 当成「已有资产」。
    """
    try:
        if not path or not os.path.isfile(path):
            return True
        sz = os.path.getsize(path)
        if sz < min_bytes:
            return True
        # 真定妆照通常 >100KB；平涂/条漫缩到 32x32 时 unique 色会很少，
        # 不能单靠色数把 1MB+ 成图误判成 stub（否则 autobind/gate 全空）。
        if sz >= 100000:
            return False
        from PIL import Image
        im = Image.open(path).convert("RGB")
        small = im.resize((32, 32))
        uniq = len(set(small.getdata()))
        return uniq <= max_unique
    except Exception:
        return True




def _stem(fn):
    return os.path.splitext(os.path.basename(fn))[0]


def list_ref_files(ep, kind, include_stubs=False):
    """列出 <ep>/refs/<kind>/ 下的图片文件名（basename，排序）。

    默认跳过 stub 占位图；include_stubs=True 时全列（排查用）。
    """
    d = os.path.join(ep, "refs", kind)
    if not os.path.isdir(d):
        return []
    out = []
    for fn in sorted(os.listdir(d)):
        if os.path.splitext(fn)[1].lower() in REF_IMAGE_EXTS:
            fp = os.path.join(d, fn)
            if os.path.isfile(fp):
                if include_stubs or not is_stub_ref(fp):
                    out.append(fn)
    return out


def parse_declared_names(text):
    """从角色/场景设定文本解析名字列表（保序去重）。"""
    names = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        line = re.sub(r"^[-*·•\d]+[.、)）]?\s*", "", line).strip()
        line = line.strip("【】[]（）()")
        m = re.match(r"^([^：:—\-]{1,40})\s*[：:—\-]{1,2}\s*(.+)$", line)
        if m:
            name = m.group(1).strip().strip("【】[]（）()")
        else:
            name = line.split()[0] if line else ""
        if name and name not in names:
            names.append(name)
    return names


def match_files_for_names(names, files, ep=None, kind="character"):
    """名字 → 匹配到的文件名列表（保序）。优先精确 stem，再 startswith / 包含。

    同名多候选时按 mtime 取最新（定妆重生后避免粘住旧图）。
    ep+kind 用于读磁盘 mtime；缺省则保持原顺序首个命中。
    """
    if not names or not files:
        return []
    # stem → [fn, ...]
    by_stem = {}
    for f in files:
        by_stem.setdefault(_stem(f), []).append(f)

    def _pick(cands):
        if not cands:
            return None
        if len(cands) == 1 or not ep:
            return cands[0]
        best, best_mt = cands[0], -1.0
        for fn in cands:
            fp = os.path.join(ep, "refs", kind, fn)
            try:
                mt = os.path.getmtime(fp) if os.path.isfile(fp) else -1.0
            except Exception:
                mt = -1.0
            if mt >= best_mt:
                best, best_mt = fn, mt
        return best

    got = []
    for n in names:
        n = str(n or "").strip()
        if not n:
            continue
        hit = None
        if n in by_stem:
            hit = _pick(by_stem[n])
        else:
            cands = []
            for st, fns in by_stem.items():
                if st.startswith(n) or n.startswith(st) or (n in st):
                    cands.extend(fns)
            hit = _pick(cands)
        if hit and hit not in got:
            got.append(hit)
    return got


def invalidate_char_sheet_refs(csv_path, names=None):
    """清掉 shots_meta.ref_image 里指向指定定妆文件名的槽，迫使下次 autobind 重挂最新图。

    names=None → 清全部定妆槽；返回 {ok, cleared_slots, cleared_names}.
    """
    meta = storyboard.read_meta(csv_path) or {}
    want = None
    if names:
        want = set()
        for n in names:
            n = str(n or "").strip()
            if not n:
                continue
            want.add(n)
            if not n.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                want.add(n + ".png")
    cleared_slots = 0
    cleared_names = []
    changed = False
    for sid, slot in list(meta.items()):
        if not isinstance(slot, dict):
            continue
        slot = dict(slot)
        refs = _norm_ref_image(slot.get("ref_image"))
        if not refs:
            continue
        if want is None:
            keep = []
        else:
            keep = [r for r in refs if r not in want and _stem(r) not in { _stem(x) for x in want }]
        dropped = [r for r in refs if r not in keep]
        if dropped:
            cleared_slots += 1
            for d in dropped:
                if d not in cleared_names:
                    cleared_names.append(d)
            if keep:
                slot["ref_image"] = keep
            else:
                slot.pop("ref_image", None)
            meta[sid] = slot
            changed = True
    if changed:
        storyboard.write_meta(csv_path, meta)
    return {"ok": True, "changed": changed, "cleared_slots": cleared_slots,
            "cleared_names": cleared_names}


def _shot_people(row, meta_slot, declared_chars):
    """本镜出场人物：meta.people → 提示词里撞上的角色名 / @角色。"""
    ppl = storyboard.parse_people((meta_slot or {}).get("people") or row.get("people"))
    if ppl:
        return ppl
    pos = str(row.get("画面提示词") or "")
    hits = [n for n in declared_chars if n and (n in pos or ("@" + n) in pos)]
    return hits



_SCENE_PREFIX_MIN = 4


def best_scene_name_in_prompt(declared_scenes, prompt):
    pos = str(prompt or "")
    best_name = ""
    best_score = 0
    for raw in (declared_scenes or []):
        n = str(raw or "").strip()
        if not n:
            continue
        if n in pos or ("@" + n) in pos:
            score = 10000 + len(n)
            if score >= best_score:
                best_name, best_score = n, score
            continue
        hit_len = 0
        for L in range(len(n), _SCENE_PREFIX_MIN - 1, -1):
            if n[:L] in pos:
                hit_len = L
                break
        if hit_len >= _SCENE_PREFIX_MIN:
            score = hit_len
            if score > best_score or (score == best_score and len(n) > len(best_name)):
                best_name, best_score = n, score
    return best_name


def _shot_scenes(row, meta_slot, declared_scenes, scene_files, ep=None):
    """本镜场景：meta 已有 → 提示词撞名 → 仅一张场景图时兜底挂上。"""
    cur = (meta_slot or {}).get("ref_scene")
    if cur:
        return str(cur).strip()
    # P1-3：shots_meta.scene 已由 extract/zone1 写入时，优先按场景名匹配文件
    sc_name = str((meta_slot or {}).get("scene") or row.get("scene") or "").strip()
    if sc_name:
        matched = match_files_for_names([sc_name], scene_files, ep=ep, kind="scene")
        if matched:
            return matched[0]
    pos = str(row.get("画面提示词") or "")
    hit_name = best_scene_name_in_prompt(declared_scenes, pos)
    if hit_name:
        matched = match_files_for_names([hit_name], scene_files, ep=ep, kind="scene")
        if matched:
            return matched[0]
    for fn in scene_files:
        st = _stem(fn)
        if st and st in pos:
            return fn
        if st and best_scene_name_in_prompt([st], pos):
            return fn
    if len(scene_files) == 1:
        # 仅一张场景图时兜底挂上。旧逻辑用「门/街/外」等字做正向条件，
        # 室内戏不写全名时会漏绑（如「夯土木屋」对不上「沈府后院三间屋」）。
        return scene_files[0]
    # 兜底按「场景资产数」而不是「文件数」：<名>_vN 是同场景的版本，
    # 多版本不应让兜底失效（删定稿/多版本后曾全量漏绑）。优先挂定稿文件。
    uniq = []
    for fn in scene_files:
        st = _stem(fn)
        base = re.sub(r"_v\d+$", "", st)
        if base and base not in uniq:
            uniq.append(base)
    if len(uniq) == 1:
        finals = [fn for fn in scene_files if _stem(fn) == uniq[0]]
        return finals[0] if finals else scene_files[0]
    return ""


def _norm_ref_image(val):
    if isinstance(val, (list, tuple)):
        return [str(x).strip() for x in val if str(x or "").strip()]
    if val:
        return [x.strip() for x in str(val).split("|") if x.strip()]
    return []


def auto_bind_refs(csv_path, ep, characters_text="", scenes_text="",
                   overwrite=False, repair_mismatch=True):
    """按出场人物/场景，把 refs 资产写进 shots_meta。

    overwrite=False 时不覆盖已有非空 ref_image / ref_scene。
    repair_mismatch=True（默认）时：若 people 已有、但 ref_image 含**不在**
    people 里的角色（如镜 2/3 错挂媒婆），剔除错挂并按出场重绑——
    这不是静默 overwrite 全量，只修「people 与 ref 不一致」。
    返回 {ok, bound_char, bound_scene, shots, char_files, scene_files, changed}。
    """
    rows = storyboard.read_shots(csv_path)
    meta = storyboard.read_meta(csv_path) or {}
    char_files = list_ref_files(ep, "character")
    scene_files = list_ref_files(ep, "scene")
    declared_chars = parse_declared_names(characters_text)
    # 文件 stem 也当候选名（定妆照常以角色名命名）
    for fn in char_files:
        st = _stem(fn)
        if st and st not in declared_chars:
            declared_chars.append(st)
    declared_scenes = parse_declared_names(scenes_text)
    for fn in scene_files:
        st = _stem(fn)
        if st and st not in declared_scenes:
            declared_scenes.append(st)

    # P0-F：先把角色设定名单 + 提示词撞名写进 shots_meta.people，
    #       再绑 ref；避免 autobind 每次只靠瞬时 prompt 匹配、meta 永远空。
    try:
        pstats = storyboard.write_people(
            csv_path, characters_text=characters_text, overwrite=False)
        if pstats.get("filled"):
            # write_people 改了 meta，重新读；rows 也要带上 people
            meta = storyboard.read_meta(csv_path) or {}
            rows = storyboard.read_shots(csv_path)
            changed_people = True
        else:
            changed_people = False
    except Exception:
        pstats = {}
        changed_people = False

    bound_char = bound_scene = 0
    changed = bool(changed_people)
    for i, row in enumerate(rows, 1):
        sid = str(row.get("_sid") or i)
        slot = dict(meta.get(sid) or {})
        # 定妆
        cur_refs = _norm_ref_image(slot.get("ref_image"))
        people = _shot_people(row, slot, declared_chars)
        # 若 meta 仍空但本次撞名成功，落盘 people（双保险）
        if people and not storyboard.parse_people(slot.get("people")):
            slot["people"] = people
            changed = True
        matched = match_files_for_names(people, char_files, ep=ep, kind="character") if people else []
        need_rebind = bool(overwrite or not cur_refs)
        repaired = False
        if (not need_rebind) and repair_mismatch and people and cur_refs:
            people_set = set(people)
            foreign = []
            kept = []
            for fn in cur_refs:
                st = _stem(fn)
                if st in people_set or any(st.startswith(p) or (p and p in st) for p in people_set):
                    kept.append(fn)
                else:
                    foreign.append(fn)
            if foreign:
                # people 与 ref 不一致 → 用匹配结果（或 kept+补齐）重写
                if matched:
                    if cur_refs != matched:
                        slot["ref_image"] = matched
                        changed = True
                        repaired = True
                elif kept != cur_refs:
                    slot["ref_image"] = kept
                    changed = True
                    repaired = True
                need_rebind = False
                bound_char += 1
        if need_rebind:
            if matched:
                if cur_refs != matched:
                    slot["ref_image"] = matched
                    changed = True
                bound_char += 1
            elif people and not matched and char_files and not cur_refs:
                # 有出场但没匹配上文件：不瞎挂，留给 gate 报错
                pass
        elif not repaired:
            bound_char += 1
        # 场景
        cur_scene = str(slot.get("ref_scene") or "").strip()
        if overwrite or not cur_scene:
            sc = _shot_scenes(row, slot, declared_scenes, scene_files, ep=ep)
            if sc:
                if cur_scene != sc:
                    slot["ref_scene"] = sc
                    changed = True
                bound_scene += 1
        else:
            bound_scene += 1
        meta[sid] = slot

    if changed:
        storyboard.write_meta(csv_path, meta)
    n = len(rows) or 1
    return {
        "ok": True,
        "changed": changed,
        "shots": len(rows),
        "bound_char": bound_char,
        "bound_scene": bound_scene,
        "char_ratio": bound_char / n,
        "scene_ratio": bound_scene / n,
        "char_files": char_files,
        "scene_files": scene_files,
        "people": pstats if isinstance(pstats, dict) else {},
    }


class RefGateError(Exception):
    """zone2 缺参考硬拦截。"""


def zone2_ref_gate(csv_path, ep, shot=None):
    """剧集已有定妆/场景资产时，禁止空参考槽跑 zone2。

    shot=None 检查整集；否则只检查该镜。
    成功返回 {ok, checked, ...}；失败抛 RefGateError（中文说明）。
    """
    char_files = list_ref_files(ep, "character")
    scene_files = list_ref_files(ep, "scene")
    if not char_files and not scene_files:
        return {"ok": True, "skipped": True, "reason": "无定妆/场景资产，跳过硬约束"}

    rows = storyboard.read_shots(csv_path)
    meta = storyboard.read_meta(csv_path) or {}
    want = None
    if shot is not None:
        try:
            want = {int(shot)}
        except (TypeError, ValueError):
            want = None

    missing_char, missing_scene = [], []
    checked = 0
    for i, row in enumerate(rows, 1):
        if want is not None and i not in want:
            continue
        checked += 1
        sid = str(row.get("_sid") or i)
        slot = meta.get(sid) or {}
        refs = _norm_ref_image(slot.get("ref_image"))
        scene = str(slot.get("ref_scene") or "").strip()
        pos = str(row.get("画面提示词") or "")
        people = storyboard.parse_people(slot.get("people") or row.get("people"))
        # 有人物资产：本镜像人物戏（people 非空或提示词撞上任一角色 stem）时必须挂定妆
        if char_files:
            stems = [_stem(f) for f in char_files]
            looks_people = bool(people) or any(s and s in pos for s in stems)
            if looks_people and not refs:
                missing_char.append(i)
        if scene_files and not scene:
            missing_scene.append(i)

    msgs = []
    if missing_char:
        msgs.append(
            "第 %s 镜缺少定妆照参考（refs/character/ 已有 %s，请先自动绑定或上传）"
            % ("、".join(map(str, missing_char)), "、".join(char_files[:6]))
        )
    if missing_scene:
        msgs.append(
            "第 %s 镜缺少场景图参考（refs/scene/ 已有 %s，请先自动绑定或上传）"
            % ("、".join(map(str, missing_scene)), "、".join(scene_files[:6]))
        )
    if msgs:
        raise RefGateError(
            "zone2 双参考硬约束未通过：\n- "
            + "\n- ".join(msgs)
            + "\n可先调 /api/refs/autobind，或在分镜卡挂上参考后再跑。"
        )
    return {
        "ok": True,
        "checked": checked,
        "char_files": char_files,
        "scene_files": scene_files,
    }


def collect_ref_local_paths(csv_path, ep, shot=None):
    """收集本机需要同步到远端的参考图绝对路径。"""
    rows = storyboard.read_shots(csv_path)
    meta = storyboard.read_meta(csv_path) or {}
    want = None
    if shot is not None:
        try:
            want = {int(shot)}
        except (TypeError, ValueError):
            want = None
    paths = []
    seen = set()
    for i, row in enumerate(rows, 1):
        if want is not None and i not in want:
            continue
        sid = str(row.get("_sid") or i)
        slot = meta.get(sid) or {}
        for kind, key in (("character", "ref_image"), ("scene", "ref_scene")):
            raw = slot.get(key)
            names = _norm_ref_image(raw) if key == "ref_image" else (
                [str(raw).strip()] if raw else [])
            for name in names:
                if not name:
                    continue
                cands = [
                    os.path.join(ep, "refs", kind, name),
                    os.path.join(ep, "refs", name),
                    os.path.join(ep, name),
                ]
                for c in cands:
                    if os.path.isfile(c):
                        ap = os.path.normpath(c)
                        if ap not in seen:
                            seen.add(ap)
                            paths.append(ap)
                        break
    return paths


def purge_stub_refs_from_meta(csv_path, ep):
    """从 shots_meta 去掉指向 stub 文件的 ref_image / ref_scene。"""
    meta = storyboard.read_meta(csv_path) or {}
    changed = False
    cleared = {"char": 0, "scene": 0}
    for sid, slot in list(meta.items()):
        if not isinstance(slot, dict):
            continue
        slot = dict(slot)
        refs = _norm_ref_image(slot.get("ref_image"))
        keep = []
        for name in refs:
            fp = os.path.join(ep, "refs", "character", name)
            if is_stub_ref(fp):
                cleared["char"] += 1
                changed = True
            else:
                keep.append(name)
        if keep:
            slot["ref_image"] = keep
        elif "ref_image" in slot:
            slot.pop("ref_image", None)
            changed = True
        sc = str(slot.get("ref_scene") or "").strip()
        if sc:
            fp = os.path.join(ep, "refs", "scene", sc)
            if is_stub_ref(fp):
                slot.pop("ref_scene", None)
                cleared["scene"] += 1
                changed = True
        meta[sid] = slot
    if changed:
        storyboard.write_meta(csv_path, meta)
    return {"ok": True, "changed": changed, "cleared": cleared}


# ── P1-1 资产批准门闸 ──────────────────────────────────────────────
ASSET_STATUS_APPROVED = frozenset({
    "approved", "ok", "ready", "yes", "1", "true",
})


class AssetGateError(Exception):
    """批量 zone2/i2v 时 shots_meta.asset_status 未批准。"""


def is_asset_approved(slot):
    """shots_meta 单镜 slot 是否已批准资产。"""
    if not isinstance(slot, dict):
        return False
    st = str(slot.get("asset_status") or "").strip().lower()
    return st in ASSET_STATUS_APPROVED


def asset_approval_gate(csv_path, shot_ids, stage="zone2"):
    """批量出图/静转动前检查资产批准态。

    - 0 镜：直接放行
    - **恰好 1 镜**：单镜调试旁路（产品设计；无单独 bypass 开关）
    - 2+ 镜：每镜须 `asset_status` ∈ approved/ok/ready/yes/true/1
      否则抛 AssetGateError（中文说明未批准镜号）
    """
    ids = []
    for x in (shot_ids or []):
        try:
            ids.append(int(x))
        except (TypeError, ValueError):
            raise AssetGateError("资产批准门闸：镜头号不合法：%r" % (x,))
    ids = sorted(set(ids))
    if not ids:
        return {"ok": True, "checked": 0, "stage": stage}
    if len(ids) == 1:
        return {
            "ok": True,
            "bypassed": True,
            "reason": "单镜调试旁路资产批准门闸",
            "shot": ids[0],
            "stage": stage,
        }
    meta = storyboard.read_meta(csv_path) or {}
    bad = []
    for i in ids:
        slot = meta.get(str(i)) or {}
        if not is_asset_approved(slot):
            bad.append(i)
    if bad:
        raise AssetGateError(
            "资产批准门闸：批量「%s」被拒绝——以下镜尚未批准资产"
            "（shots_meta.asset_status ≠ approved）：\n"
            "第 %s 镜\n"
            "→ 点顶栏/底栏「全部标记资产已批准」一键批准并保存后再批量；"
            "或在分镜卡勾选「资产已批准」；"
            "或只跑单镜（单镜调试可旁路此门闸）。"
            % (stage, "、".join(map(str, bad)))
        )
    return {"ok": True, "checked": len(ids), "stage": stage, "approved": ids}


def pipeline_assets_ready(characters_text, scenes_text, ep, require_sheets=True):
    """流水线级资产是否齐（角色/场景文本 + 可选定妆/场景图文件）。

    与 asset_approval_gate（每镜 approved）互补；供 /api/assets/readiness 与 UI 共用语义。
    返回 {ready, blockers, char_names, scene_names, char_sheet_count, scene_sheet_count}.
    """
    import re as _re

    def _count_names(text):
        n = 0
        for raw in str(text or "").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if _re.match(r"^[·•\-]\s*\S+[:：]", line):
                continue
            if "：" in line or ":" in line or len(line) <= 16:
                n += 1
        return n

    char_names = _count_names(characters_text)
    scene_names = _count_names(scenes_text)
    char_files = list_ref_files(ep, "character") if ep else []
    scene_files = list_ref_files(ep, "scene") if ep else []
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
    return {
        "ready": len(blockers) == 0,
        "blockers": blockers,
        "char_names": char_names,
        "scene_names": scene_names,
        "char_sheet_count": len(char_files),
        "scene_sheet_count": len(scene_files),
        "char_files": char_files,
        "scene_files": scene_files,
    }
