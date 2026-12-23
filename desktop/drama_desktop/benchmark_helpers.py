# -*- coding: utf-8 -*-
"""对标漫剧全流程优化辅助：妆造解析、资产影响面、Takes、导出包、首尾帧连贯。"""
from __future__ import annotations

import os
import re
import shutil
import zipfile
from datetime import datetime


LOOK_SUB = re.compile(
    r"^\s*[·•\-]\s*(?P<era>[^：:]{1,16})\s*[：:]\s*(?P<ldesc>.+?)\s*$"
)
CHAR_MAIN = re.compile(r"^([^：:]{1,16})\s*[：:]\s*(.+)$")


def parse_characters_with_looks(text: str):
    out = []
    cur = None
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        sub = LOOK_SUB.match(line)
        if sub and cur is not None:
            era = (sub.group("era") or "").strip()
            ld = (sub.group("ldesc") or "").strip()
            if era and ld:
                cur.setdefault("looks", []).append({"era": era, "desc": ld})
            continue
        m = CHAR_MAIN.match(line)
        if not m:
            continue
        name = m.group(1).strip()
        desc = m.group(2).strip()
        if not name or not desc:
            continue
        cur = {"name": name, "desc": desc, "looks": []}
        out.append(cur)
    return out


def resolve_look_desc(characters_text: str, people, look_era: str):
    """按镜级 look_era + 出场人物，解析妆造描述；找不到返回空串。"""
    era = str(look_era or "").strip()
    if not era:
        return ""
    names = []
    if isinstance(people, (list, tuple)):
        names = [str(x).strip() for x in people if str(x or "").strip()]
    chars = parse_characters_with_looks(characters_text)
    # 优先匹配 people 中的第一个有该 era 的角色；否则任意角色
    ordered = []
    if names:
        by = {c["name"]: c for c in chars}
        for n in names:
            if n in by:
                ordered.append(by[n])
    if not ordered:
        ordered = list(chars)
    for c in ordered:
        for lk in c.get("looks") or []:
            if str(lk.get("era") or "").strip() == era:
                return str(lk.get("desc") or "").strip()
    return ""


def inject_look_into_prompt(prompt: str, look_desc: str, era: str = ""):
    """把妆造描述注入提示词（幂等：已含关键片段则不重复叠）。"""
    p = str(prompt or "").strip()
    d = str(look_desc or "").strip()
    if not d:
        return p
    key = d[:24]
    if key and key in p:
        return p
    tag = ("【妆造·%s】" % era) if era else "【妆造】"
    if tag in p or "【妆造" in p:
        # 已有妆造块：替换整段到句末/下一【
        return re.sub(r"【妆造[^】]*】[^【]*", "%s%s。" % (tag, d), p, count=1)
    if not p:
        return "%s%s。" % (tag, d)
    return "%s。%s%s。" % (p.rstrip("。.;；"), tag, d)


def compute_asset_impact(characters_text: str, scenes_text: str, shots):
    """返回被角色/场景设定引用的镜号列表（1-based）与摘要。"""
    char_names = {c["name"] for c in parse_characters_with_looks(characters_text)}
    scene_names = set()
    for raw in str(scenes_text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or LOOK_SUB.match(line):
            continue
        m = CHAR_MAIN.match(line)
        if m:
            scene_names.add(m.group(1).strip())

    impacted = []
    reasons = {}
    for i, s in enumerate(shots or [], 1):
        if not isinstance(s, dict):
            continue
        hit = []
        people = s.get("people") or []
        if isinstance(people, str):
            people = [x.strip() for x in re.split(r"[、,，|/]+", people) if x.strip()]
        for n in people:
            if n in char_names:
                hit.append("角色:%s" % n)
        prompt = str(s.get("prompt") or s.get("画面提示词") or "")
        for n in char_names:
            if n and (("@%s" % n) in prompt or n in prompt):
                label = "角色:%s" % n
                if label not in hit:
                    hit.append(label)
        scene = str(s.get("scene") or s.get("ref_scene") or "").strip()
        # ref_scene 可能是文件名；也扫提示词里的场景名
        for n in scene_names:
            if not n:
                continue
            if n == scene or (("@%s" % n) in prompt) or (n in prompt):
                label = "场景:%s" % n
                if label not in hit:
                    hit.append(label)
        if hit:
            impacted.append(i)
            reasons[str(i)] = hit[:6]
    return {
        "count": len(impacted),
        "shots": impacted,
        "reasons": reasons,
        "char_names": sorted(char_names),
        "scene_names": sorted(scene_names),
    }


def next_version_path(path: str):
    """给定 镜001.png，返回未占用的 镜001_vN.png。"""
    folder, name = os.path.split(path)
    base, ext = os.path.splitext(name)
    base = re.sub(r"_v\d+$", "", base)
    n = 1
    while True:
        cand = os.path.join(folder, "%s_v%d%s" % (base, n, ext))
        if not os.path.exists(cand):
            return cand
        n += 1
        if n > 999:
            raise RuntimeError("version overflow")


def archive_file_as_version(path: str):
    """把现有产物改名为 _vN，返回新路径；不存在则 None。"""
    if not path or not os.path.isfile(path):
        return None
    dst = next_version_path(path)
    os.rename(path, dst)
    return dst


def promote_take(episode_dir: str, shot_no: int, version_file: str, kind: str = "image"):
    """把某版本提升为当前正式产物；现有正式版先归档为 _vN。

    kind: image|video
    version_file: 绝对路径或相对 episode 的路径/文件名
    """
    ep = episode_dir or ""
    if not ep or not os.path.isdir(ep):
        raise ValueError("episode_dir missing")
    sub = "shots" if kind == "image" else "clips"
    folder = os.path.join(ep, sub)
    os.makedirs(folder, exist_ok=True)

    src = version_file
    if not os.path.isabs(src):
        cand = os.path.join(folder, src)
        if os.path.isfile(cand):
            src = cand
        else:
            src = os.path.join(ep, src)
    if not os.path.isfile(src):
        raise FileNotFoundError(src)

    ext = os.path.splitext(src)[1].lower() or (".png" if kind == "image" else ".mp4")
    canonical = os.path.join(folder, "镜%03d%s" % (int(shot_no), ext))

    # 若提升的就是正式版，直接返回
    try:
        if os.path.samefile(src, canonical):
            return {"ok": True, "path": canonical, "archived": None, "noop": True}
    except Exception:
        if os.path.abspath(src) == os.path.abspath(canonical):
            return {"ok": True, "path": canonical, "archived": None, "noop": True}

    archived = None
    if os.path.isfile(canonical):
        archived = archive_file_as_version(canonical)

    # 若源在同目录且是 _vN，复制到正式名（保留版本文件）
    shutil.copy2(src, canonical)
    return {"ok": True, "path": canonical, "archived": archived, "noop": False}


def build_continuity_motion_addon(prev_prompt: str, next_prompt: str = ""):
    """可灵/即梦风格：视频提示词侧重动作过渡，不重写身份。"""
    prev = re.sub(r"\s+", " ", str(prev_prompt or "")).strip()
    nxt = re.sub(r"\s+", " ", str(next_prompt or "")).strip()
    bits = ["保持角色与场景一致，承接上一镜尾态自然过渡"]
    if prev:
        bits.append("上一镜尾态参考：%s" % (prev[:60] + ("…" if len(prev) > 60 else "")))
    if nxt:
        bits.append("本镜动作目标：%s" % (nxt[:60] + ("…" if len(nxt) > 60 else "")))
    return "；".join(bits)


def export_episode_pack(episode_dir: str, shots, dest_zip: str = None):
    """按镜号整理导出包（对标剪映衔接）：S001.png / S001.mp4 + prompts.md + 设定。"""
    ep = episode_dir or ""
    if not ep or not os.path.isdir(ep):
        raise ValueError("episode_dir missing")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    if not dest_zip:
        dest_zip = os.path.join(ep, "export_pack_%s.zip" % stamp)
    shots_dir = os.path.join(ep, "shots")
    clips_dir = os.path.join(ep, "clips")
    refs_dir = os.path.join(ep, "refs")

    prompt_lines = ["# 分镜提示词导出", ""]
    for i, s in enumerate(shots or [], 1):
        if not isinstance(s, dict):
            continue
        no = str(s.get("shot_no") or i)
        prompt_lines.append("## S%03d · 镜%s" % (i, no))
        prompt_lines.append(str(s.get("prompt") or s.get("画面提示词") or "").strip() or "(空)")
        dlg = str(s.get("dialogue") or s.get("台词") or "").strip()
        if dlg:
            prompt_lines.append("")
            prompt_lines.append("台词：%s" % dlg)
        prompt_lines.append("")

    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("prompts.md", "\n".join(prompt_lines))
        # 设定原文
        for name in ("characters.txt", "scenes.txt", "script.txt", "分镜表.csv"):
            # 也尝试中文文件名
            pass
        for fn in os.listdir(ep):
            low = fn.lower()
            if fn in ("分镜表.csv", "shots_meta.json") or low in (
                "characters.txt", "scenes.txt", "script.txt", "script_summary.txt"
            ):
                fp = os.path.join(ep, fn)
                if os.path.isfile(fp):
                    zf.write(fp, arcname="project/%s" % fn)

        # CSV / shots 列表为 SSOT：只导出表内镜号，避免把历史孤儿图打进交付包
        allowed_idxs = set()
        for i, s in enumerate(shots or [], 1):
            if not isinstance(s, dict):
                allowed_idxs.add(i)
                continue
            for cand in (s.get("index"), s.get("shot_no"), s.get("sid"), i):
                try:
                    allowed_idxs.add(int(str(cand).strip()))
                    break
                except (TypeError, ValueError):
                    continue

        def add_media(folder, prefix, exts):
            if not os.path.isdir(folder):
                return 0
            n = 0
            skipped_orphan = 0
            for fn in sorted(os.listdir(folder)):
                base, ext = os.path.splitext(fn)
                if ext.lower() not in exts:
                    continue
                m = re.search(r"镜\s*(\d+)", base)
                if not m:
                    continue
                # 跳过版本档，只导出正式版（无 _vN）
                if re.search(r"_v\d+$", base):
                    continue
                idx = int(m.group(1))
                if allowed_idxs and idx not in allowed_idxs:
                    skipped_orphan += 1
                    continue
                arc = "%s/S%03d%s" % (prefix, idx, ext.lower())
                zf.write(os.path.join(folder, fn), arcname=arc)
                n += 1
            add_media.skipped = getattr(add_media, "skipped", 0) + skipped_orphan
            return n

        add_media.skipped = 0
        n_img = add_media(shots_dir, "images", {".png", ".jpg", ".jpeg", ".webp"})
        n_vid = add_media(clips_dir, "videos", {".mp4", ".webm", ".mov"})
        n_orphan_skipped = int(getattr(add_media, "skipped", 0) or 0)

        # 资产参考
        if os.path.isdir(refs_dir):
            for root, _dirs, files in os.walk(refs_dir):
                for fn in files:
                    fp = os.path.join(root, fn)
                    rel = os.path.relpath(fp, ep).replace("\\", "/")
                    zf.write(fp, arcname=rel)

        # 清单
        zf.writestr(
            "README.txt",
            "漫剧导出包\n"
            "images/SNNN.* = 分镜图（正式版，不含 _vN 历史 takes）\n"
            "videos/SNNN.* = 视频片段\n"
            "prompts.md = 画面提示词与台词\n"
            "project/ = 分镜表与设定\n"
            "refs/ = 定妆/场景参考（若有）\n"
            "可直接导入剪映/CapCut 按镜号对齐。\n"
            "images=%d videos=%d\n" % (n_img, n_vid),
        )

    return {
        "ok": True,
        "path": dest_zip,
        "images": n_img,
        "videos": n_vid,
        "name": os.path.basename(dest_zip),
        "orphans_skipped": int(locals().get("n_orphan_skipped") or 0),
    }


if __name__ == "__main__":
    # smoke
    chars = "苏小满：长发少女\n·出嫁：红嫁衣金钗\n·逃亡：灰斗篷"
    assert resolve_look_desc(chars, ["苏小满"], "出嫁").startswith("红嫁衣")
    p = inject_look_into_prompt("厨房对峙", "红嫁衣金钗", "出嫁")
    assert "妆造" in p and "红嫁衣" in p
    imp = compute_asset_impact(chars, "灶房：锅灶", [{"prompt": "@苏小满 在灶房", "people": ["苏小满"]}])
    assert imp["count"] == 1
    print("benchmark_helpers OK")
