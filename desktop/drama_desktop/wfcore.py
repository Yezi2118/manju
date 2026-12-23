# -*- coding: utf-8 -*-
"""漫剧桌面端 · 工作流核心（wfcore）

职责：把 ComfyUI **UI 格式** 的工作流 JSON 转成 **API 格式** 的 prompt，
并支持按「角色」定位节点、覆写控件值、离线校验。

纯标准库，无第三方依赖（便于日后 PyInstaller 打包）。

═══ 为什么需要这个模块 ═══
ComfyUI 的 `POST /prompt` 只接受 API 格式：
    {"12": {"class_type": "KSampler", "inputs": {...}}, ...}
而工作流文件是 UI 格式（nodes/links/widgets_values）。二者必须转换。

═══ 控件（widget）→ 名称 的映射规则（实测 61 节点全部命中）═══
规则 A（首选）：`node.inputs[]` 中带 `"widget": {"name": ...}` 的条目，
             其出现顺序与 `widgets_values` **逐位对应**。
             实测覆盖了 GeminiNanoBanana2V2(11)、KlingImage2VideoNode(7)、
             KSampler(7) 等最刁钻的节点（含前端动态生成的控件）。
规则 B（回退）：若 A 的长度对不上，改用 `/object_info` 声明的控件名
             （required 在前、optional 在后，按声明顺序）。
             用于 inputs[] 为空的老式节点：ResolutionSelector、LoadImage、
             ComfySwitchNode。
             LoadImage 多出的第 2 个值是「上传按钮」控件 → 丢弃。
             ComfySwitchNode 多出的 ["1",0]/["2",0] 是未连接的
             MatchType 插槽的序列化残留 → 丢弃。

═══ 丢弃项 ═══
- `control_after_generate`：前端给 seed 自动加的伴生控件，不是 API 输入。
- 长度超出名称表的尾部值：前端按钮类控件。
- 链接优先于控件值：控件被转成输入且已连线时，取连线，不取 widgets_values。
"""

from __future__ import annotations

import json
import os
import re

__all__ = [
    "WorkflowError",
    "load_workflow",
    "WorkflowDoc",
    "widget_names",
    "to_api_prompt",
    "validate_prompt",
    "ROLE_SPECS",
    "apply_overrides",
    "resolve_roles",
]

# ── 被声明为「字符串形式的控件类型」的集合 ───────────────────────────────
# 新版 ComfyUI 用 ("COMBO", {...}) 这种字符串形式表示动态下拉框，
# 它同样会渲染成控件（ResolutionSelector.aspect_ratio 就是这样）。
WIDGET_STR_TYPES = {"INT", "FLOAT", "STRING", "BOOLEAN", "COMBO"}

# 不是 API 输入的伴生控件
NON_API_WIDGETS = {"control_after_generate"}

# 节点模式
MODE_ALWAYS = 0
MODE_MUTED = 2
MODE_BYPASS = 4

# 不参与执行的节点类型（纯注释）
IGNORED_TYPES = {"Note", "MarkdownNote"}


class WorkflowError(Exception):
    """工作流转换/校验失败。message 面向用户，可直接展示。"""


# ══════════════════════════════════════════════════════════════════════
# 加载
# ══════════════════════════════════════════════════════════════════════

def load_workflow(path):
    """读取工作流 JSON，返回 dict。失败抛 WorkflowError。"""
    if not os.path.isfile(path):
        # ⭐ 这条错误会被体检原样显示，所以必须带上「怎么办」。
        #    轻装版（只走云端）根本没有工作流文件，旧文案只有一行路径，
        #    用户会以为装坏了。
        raise WorkflowError(
            "找不到工作流文件：%s\n"
            "→ 想用本机 / 云服务器的 ComfyUI：到「系统设置 → 剧本与设定」把"
            "「工作流」指到 漫剧工作流-00端到端.json；\n"
            "→ 只用云端通道：这个版本不带工作流文件，忽略这项体检即可。"
            % path)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise WorkflowError("工作流文件读取失败（%s）：%s" % (path, e))
    if not isinstance(data, dict) or "nodes" not in data:
        raise WorkflowError("不是有效的 ComfyUI 工作流（缺少 nodes）：%s" % path)
    return data


class WorkflowDoc(object):
    """工作流文档 + 索引。"""

    def __init__(self, data):
        self.data = data
        self.nodes = [n for n in data.get("nodes", []) if isinstance(n, dict)]
        self.by_id = {}
        for n in self.nodes:
            self.by_id[n.get("id")] = n
        self.links_by_id = {}
        for L in data.get("links", []) or []:
            # 6 元组 [id, src_node, src_slot, dst_node, dst_slot, type]
            if isinstance(L, list) and len(L) >= 5:
                self.links_by_id[L[0]] = L
        # 兼容旧格式：链接内联在节点 inputs 里（这里不处理，仅提示）
        self._title_cache = None

    # -- 查询 ----------------------------------------------------------
    def titles(self):
        if self._title_cache is None:
            self._title_cache = [(n.get("id"), n.get("type"), (n.get("title") or ""))
                                 for n in self.nodes]
        return self._title_cache

    def find(self, ntype=None, title_contains=None, nth=0, required=True, title_any=None):
        """按类型 + 标题片段定位节点。标题是生成器写死的，比 id 稳。

        `title_any` = 候选片段列表，命中任意一个即可。写生成器的另一个 agent
        会改标题（实测 `接口①` 被改成 `STEP4-7 出图接口开关`），单一片段太脆；
        多给几个「语义上稳定」的候选，能扛住前缀重命名。
        """
        alts = None
        if title_any:
            alts = [a for a in title_any if a]
        elif title_contains is not None:
            alts = [title_contains]
        hits = []
        for n in self.nodes:
            if ntype is not None and n.get("type") != ntype:
                continue
            if alts is not None:
                t = n.get("title") or ""
                if not any(a in t for a in alts):
                    continue
            hits.append(n)
        if not hits:
            if required:
                raise WorkflowError("工作流里找不到节点：type=%s title含%s" % (ntype, alts))
            return None
        hits.sort(key=lambda n: n.get("id") or 0)
        if nth >= len(hits):
            if required:
                raise WorkflowError("节点数量不足：type=%s title含%s 需要第%d个，只有%d个"
                                    % (ntype, alts, nth + 1, len(hits)))
            return None
        return hits[nth]

    def node_title(self, node_id):
        n = self.by_id.get(node_id)
        return (n or {}).get("title") or ""

    def node_type(self, node_id):
        n = self.by_id.get(node_id)
        return (n or {}).get("type") or ""


# ══════════════════════════════════════════════════════════════════════
# 控件名推导
# ══════════════════════════════════════════════════════════════════════

def _is_widget_type(t, opts):
    if not isinstance(opts, dict):
        opts = {}
    if opts.get("forceInput"):
        return False
    if isinstance(t, list):
        return True
    return isinstance(t, str) and t in WIDGET_STR_TYPES


def declared_widget_names(class_type, object_info):
    """规则 B：从 /object_info 推导控件名（required 在前、optional 在后）。"""
    spec = object_info.get(class_type)
    if not spec:
        return []
    inp = spec.get("input") or {}
    out = []
    for sec in ("required", "optional"):
        for name, s in (inp.get(sec) or {}).items():
            if not isinstance(s, (list, tuple)) or not s:
                continue
            t = s[0]
            opts = s[1] if len(s) > 1 and isinstance(s[1], dict) else {}
            if _is_widget_type(t, opts):
                out.append(name)
    return out


def widget_names(node, object_info):
    """推导某节点的 `widgets_values` 逐位对应的控件名（可能短于值表）。

    返回 (names, source)，source 取值 'inputs' / 'object_info'。
    names 允许比 widgets_values 短 —— 多出的值会在转换时被丢弃。
    """
    wv = node.get("widgets_values")
    n_vals = len(wv) if isinstance(wv, list) else (0 if wv is None else 1)

    names = []
    for e in (node.get("inputs") or []):
        if not isinstance(e, dict):
            continue
        w = e.get("widget")
        if isinstance(w, dict) and w.get("name"):
            names.append(w["name"])
        elif isinstance(w, str) and w:
            names.append(w)

    if len(names) == n_vals:
        return names, "inputs"

    fb = declared_widget_names(node.get("type"), object_info)
    if len(fb) == n_vals:
        return fb, "object_info"
    # 长度仍对不上：以较长者为准，短的一侧视为「尾部多余值被丢弃」
    if len(fb) > len(names):
        return fb, "object_info"
    return names, "inputs"


# ══════════════════════════════════════════════════════════════════════
# UI → API
# ══════════════════════════════════════════════════════════════════════

def _normalise_widgets_values(wv):
    """widgets_values 可能是 list / dict / 标量，统一成 list。"""
    if wv is None:
        return []
    if isinstance(wv, list):
        return list(wv)
    if isinstance(wv, dict):
        # 新版前端偶尔存成 {name: value}
        return list(wv.values())
    return [wv]


def declared_widget_specs(class_type, object_info):
    """{控件名: (type, opts)}，按声明顺序。"""
    spec = object_info.get(class_type)
    if not spec:
        return {}
    inp = spec.get("input") or {}
    out = {}
    for sec in ("required", "optional"):
        for name, s in (inp.get(sec) or {}).items():
            if not isinstance(s, (list, tuple)) or not s:
                continue
            opts = s[1] if len(s) > 1 and isinstance(s[1], dict) else {}
            if _is_widget_type(s[0], opts):
                out[name] = (s[0], opts)
    return out


def _default_for(t, opts):
    """取控件的兜底默认值。返回 (found, value)。"""
    if "default" in opts and opts["default"] is not None:
        return True, opts["default"]
    if isinstance(t, list):
        return (True, t[0]) if t else (False, None)
    # 字符串形式的动态下拉：选项在 opts["options"] 里
    if t == "COMBO":
        o = opts.get("options")
        return (True, o[0]) if isinstance(o, list) and o else (False, None)
    if t == "BOOLEAN":
        return True, False
    if t == "INT":
        return True, opts.get("min", 0)
    if t == "FLOAT":
        return True, opts.get("min", 0.0)
    if t == "STRING":
        return True, ""
    return False, None


# ── 动态输入展开（镜像 comfy_api.latest._io.parse_class_inputs）─────────
#
# 背景：新版 ComfyUI 有「动态输入」类型，它们的子输入在 API prompt 里必须用
# **点号全名**，否则 ComfyUI 会报 required_input_missing，并且只是把下游节点
# 静默剔除（HTTP 仍然 200）—— 非常隐蔽。
#
#   COMFY_DYNAMICCOMBO_V3（如 GeminiNanoBanana2V2.model）
#     → 按选中项展开子输入：model.aspect_ratio / model.resolution / model.thinking_level
#   COMFY_AUTOGROW_V3（如上面那个选项里的 images）
#     → 展开成 model.image_1 … model.image_14（min=0 时全部 optional）
#
# /object_info 里已经带了展开所需的全部信息（options[].key/inputs、
# template.names/template.input），所以无需导入 ComfyUI 运行时即可推导。

DYNAMIC_COMBO = "COMFY_DYNAMICCOMBO_V3"
DYNAMIC_AUTOGROW = "COMFY_AUTOGROW_V3"


def _as_value(v):
    """连线是 [node, slot]；取控件值时把连线还原成 0 号元素。"""
    return v[0] if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) else v


def finalized_schema(class_type, live_inputs, object_info):
    """返回 (required, optional)，键是 API prompt 里真正要用的输入名（含点号全名）。

    镜像 ComfyUI `get_finalized_class_inputs` 的展开结果。
    """
    spec = object_info.get(class_type)
    if not spec:
        return {}, {}
    req, opt = {}, {}

    def walk(d, prefix):
        for sec in ("required", "optional"):
            target = req if sec == "required" else opt
            for name, s in (d.get(sec) or {}).items():
                if not isinstance(s, (list, tuple)) or not s:
                    continue
                t = s[0]
                opts = s[1] if len(s) > 1 and isinstance(s[1], dict) else {}
                full = (prefix + "." + name) if prefix else name

                if t == DYNAMIC_COMBO:
                    target[full] = (t, opts)
                    chosen = _as_value((live_inputs or {}).get(full))
                    for o in (opts.get("options") or []):
                        if o.get("key") == chosen:
                            walk(o.get("inputs") or {}, full)
                            break
                elif t == DYNAMIC_AUTOGROW:
                    tpl = opts.get("template") or {}
                    names = tpl.get("names")
                    if names is None and tpl.get("prefix") is not None:
                        names = ["%s%d" % (tpl["prefix"], i)
                                 for i in range(int(tpl.get("max") or 0))]
                    mn = int(tpl.get("min") or 0)
                    subs = tpl.get("input") or {}
                    for i, nm in enumerate(names or []):
                        tgt = req if i < mn else opt
                        for _ss, dd in (subs or {}).items():
                            for sn, sv in (dd or {}).items():
                                st = sv[0]
                                so = sv[1] if len(sv) > 1 and isinstance(sv[1], dict) else {}
                                tgt[full + "." + nm] = (st, so)
                else:
                    target[full] = (t, opts)

    walk(spec.get("input") or {}, "")
    return req, opt


def rename_to_dynamic_names(node_inputs, class_type, object_info, report=None):
    """把裸名改成点号全名。

    前端/生成器在 inputs[] 里写的是裸名（image_1、aspect_ratio），但 API prompt
    要求点号全名（model.image_1、model.aspect_ratio）。这里按「裸名不在合法集合
    里、但某个动态父节点下有同名子输入」的规则改写。
    """
    req, opt = finalized_schema(class_type, node_inputs, object_info)
    valid = set(req) | set(opt)
    if not valid:
        return node_inputs
    # 建 裸名 → 全名 索引（只处理动态展开出来的名字）
    bare = {}
    for full in valid:
        if "." in full:
            bare.setdefault(full.rsplit(".", 1)[1], full)
    renamed = {}
    for k, v in node_inputs.items():
        if k in valid or k not in bare:
            renamed[k] = v
            continue
        full = bare[k]
        if full in node_inputs:
            continue        # 已经有正确名字了，丢弃裸名这份
        renamed[full] = v
        if report is not None:
            report["renamed_dynamic"].append((class_type, k, full))
    return renamed


def to_api_prompt(doc, object_info, strict=True, fill_defaults=True):
    """UI 格式 → API 格式。

    返回 (prompt, report)。report 记录被丢弃/被绕过/被补默认值的节点，便于排查。
    strict=True 时，遇到未知节点类型直接抛 WorkflowError（自定义节点缺失）。
    fill_defaults=True 时，为「声明了但工作流没写值」的控件补上默认值 ——
    与前端行为一致（前端总会把全部控件值一起提交）。
    """
    prompt = {}
    report = {"muted": [], "bypassed": [], "unknown_types": [], "widget_source": {},
              "dropped_widget_values": [], "widgetless_nodes": [],
              "filled_defaults": [], "allowed_inputs": {}, "renamed_dynamic": []}

    # ── 先算出每个节点的有效链接（bypass 需要重定向） ────────────────
    # out_redirect[(node_id, slot)] = (node_id, slot)  —— bypass 后的真实来源
    out_redirect = {}

    def resolve_output(node_id, slot):
        """跟随 bypass 链，找到真正的输出源。"""
        seen = set()
        while True:
            key = (node_id, slot)
            if key in seen:
                return key
            seen.add(key)
            nxt = out_redirect.get(key)
            if nxt is None:
                return key
            node_id, slot = nxt

    for n in doc.nodes:
        nid = n.get("id")
        mode = n.get("mode", MODE_ALWAYS)
        if mode == MODE_MUTED:
            report["muted"].append(nid)
        elif mode == MODE_BYPASS:
            report["bypassed"].append(nid)

    # bypass：把每个输出槽映射到「类型匹配的输入」的来源
    for nid in report["bypassed"]:
        n = doc.by_id[nid]
        outs = n.get("outputs") or []
        ins = n.get("inputs") or []
        for oi, o in enumerate(outs):
            otype = o.get("type")
            olinks = o.get("links") or []
            if not olinks:
                continue
            # 找一个类型兼容的输入
            chosen = None
            for e in ins:
                if e.get("type") == otype and e.get("link") is not None:
                    chosen = e
                    break
            if chosen is None:
                for e in ins:
                    if e.get("link") is not None and (
                            isinstance(e.get("type"), str) and isinstance(otype, str)
                            and (otype in e["type"] or e["type"] in otype)):
                        chosen = e
                        break
            if chosen is None:
                continue
            L = doc.links_by_id.get(chosen["link"])
            if not L:
                continue
            out_redirect[(nid, oi)] = resolve_output(L[1], L[2])

    # ── 逐节点转换 ──────────────────────────────────────────────────
    for n in doc.nodes:
        nid = n.get("id")
        ntype = n.get("type")
        mode = n.get("mode", MODE_ALWAYS)
        if ntype in IGNORED_TYPES:
            continue
        if mode in (MODE_MUTED, MODE_BYPASS):
            continue
        if ntype not in object_info:
            report["unknown_types"].append(ntype)
            if strict:
                raise WorkflowError(
                    "ComfyUI 不认识节点类型「%s」（节点 #%s %s）。"
                    "通常是缺少自定义节点或版本不匹配。" % (ntype, nid, doc.node_title(nid)))
            continue

        inputs = {}

        # 1) 连线（插槽）—— 先放，控件值不覆盖已连线的输入
        allowed = set()
        for e in (n.get("inputs") or []):
            if not isinstance(e, dict):
                continue
            allowed.add(e.get("name"))
            link_id = e.get("link")
            if link_id is None:
                continue
            L = doc.links_by_id.get(link_id)
            if not L:
                continue
            src_node, src_slot = resolve_output(L[1], L[2])
            if src_node not in doc.by_id:
                continue
            inputs[e.get("name")] = [str(src_node), src_slot]

        # 2) 控件值
        wv = _normalise_widgets_values(n.get("widgets_values"))
        if wv:
            names, src = widget_names(n, object_info)
            report["widget_source"]["%s:%s" % (nid, ntype)] = src
            if len(names) < len(wv):
                report["dropped_widget_values"].append(
                    (nid, ntype, len(wv) - len(names)))
            for i, val in enumerate(wv):
                if i >= len(names):
                    break
                name = names[i]
                allowed.add(name)
                if name in NON_API_WIDGETS:
                    continue
                if name in inputs:
                    # 该控件已连线 → 连线优先
                    continue
                inputs[name] = val
        elif not (n.get("inputs") or []):
            report["widgetless_nodes"].append((nid, ntype))

        # 3) 动态输入展开：裸名 → 点号全名（model.image_1 / model.aspect_ratio …）
        inputs = rename_to_dynamic_names(inputs, ntype, object_info, report)

        # 4) 补齐缺失的必填控件（前端总会带上全部控件值；生成器可能省略尾部控件）
        if fill_defaults:
            dreq, dopt = finalized_schema(ntype, inputs, object_info)
            for wname, (wt, wopts) in dreq.items():
                if wname in inputs or wname in NON_API_WIDGETS:
                    continue
                found, dval = _default_for(wt, wopts)
                if found:
                    inputs[wname] = dval
                    report["filled_defaults"].append((nid, ntype, wname, dval))

        # allowed 是给 validate_prompt 用的「前端会生成、但 /object_info 里看不到」
        # 的输入名白名单。这里必须把**动态子输入的裸名别名**剔掉：
        # 它们本该被 rename_to_dynamic_names 改成点号全名，若还留在白名单里，
        # validate_prompt 的 dynamic_alias_bare 检查就被架空了 ——
        # 而那条检查挡的正是「界面上改了参数、工作流里却没变」这种静默失效。
        _alias = bare_alias_map(ntype, object_info)
        report["allowed_inputs"][str(nid)] = sorted(
            x for x in allowed if x and not ("." not in x and x in _alias))
        prompt[str(nid)] = {
            "class_type": ntype,
            "inputs": inputs,
            "_meta": {"title": doc.node_title(nid) or ntype},
        }

    # ── 清理：被静音/绕过节点的下游连线（源已被移除） ────────────────
    dead = set(report["muted"]) | set(report["bypassed"])
    if dead:
        for nid_s, node in prompt.items():
            for k, v in list(node["inputs"].items()):
                if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                    try:
                        src = int(v[0])
                    except ValueError:
                        continue
                    if src in dead:
                        del node["inputs"][k]

    return prompt, report


# ══════════════════════════════════════════════════════════════════════
# 离线校验（镜像 ComfyUI execution.validate_inputs 的核心检查）
# ══════════════════════════════════════════════════════════════════════

def _link_type_ok(v):
    return isinstance(v, list) and len(v) == 2 and isinstance(v[0], str)


# 这些只是「提醒」，不阻塞执行 —— 因为 ComfyUI 自己也不一定拦。
#
# ① min/max：execution.validate_inputs 里有一句
#     if x not in validate_function_inputs and not validate_has_kwargs:
# 只要节点自己定义了 validate_inputs(**kwargs)，范围检查就整段跳过。
# 实测 ByteDanceSeedreamNodeV2 / Krea2ImageNode / OpenAIGPTImageNodeV2 /
# GrokImageNode 的 seed 超出 INT32 时 ComfyUI 仍然接受。
#
# ② 未声明的输入名：validate_inputs 是「遍历已声明的输入，去 prompt 里找值」，
#    它从来不反向遍历 prompt 去找多余的名字 —— 所以多余的输入 ComfyUI 根本不报错，
#    只是在 get_input_data 里被静默丢掉（input_category is None 时不会进 input_data_all）。
#    对「必填项丢了值」这种真正的伤害，required_missing 会单独报出来，
#    所以这里降级成 warn 既保留了排查线索，又不会比 ComfyUI 更严而误拦。
WARN_KINDS = {"out_of_range", "unknown_input"}


# 自动增长槽位：「连一个就多一个」的输入名，如 ImpactSwitch 的 input1/input2/…
_SLOT_RE = re.compile(r"^(.*?)(\d+)$")


def dynamic_slot_prefix(class_type, object_info):
    """返回该节点「自动增长槽位」的名字前缀（如 'input'），没有则 None。

    Impact Pack 的 ImpactSwitch / LatteSwitch 一类节点，INPUT_TYPES 里**只**声明
    input1，input2/input3… 全靠前端「连一个就多一个」动态长出来。更关键的是它在
    INPUT_TYPES 内部用 inspect.stack() 探测调用方：

        if stack[2].function == 'get_input_info':
            class AllContainer:          # 接受任意输入名
                def __contains__(self, item): return True
                def __getitem__(self, key): return any_typ, {"lazy": True}
            dyn_inputs = AllContainer()

    也就是说 /object_info 里看不到 input2+，但 ComfyUI 的校验器和执行器都会放行。
    我们的离线校验必须同样放行，否则会把合法工作流误判成 BLOCKED。
    """
    spec = object_info.get(class_type)
    if not spec:
        return None
    inp = spec.get("input") or {}
    for group in ("optional", "required"):
        for name, v in (inp.get(group) or {}).items():
            m = _SLOT_RE.match(name)
            if not m:
                continue
            opts = v[1] if isinstance(v, list) and len(v) > 1 and isinstance(v[1], dict) else {}
            if opts.get("lazy") is True:
                return m.group(1)
    return None


def _is_dynamic_slot(name, prefix):
    """name 是否属于 prefix 这一族自动增长槽位（input2、input3…）。"""
    if not prefix:
        return False
    m = _SLOT_RE.match(name)
    return bool(m) and m.group(1) == prefix


# 动态子输入的「裸名别名」：本应是 model.aspect_ratio，却被写成 aspect_ratio。
#
# 为什么这必须当成**错误**而不是警告（这是实测踩出来的坑）：
#   1. rename_to_dynamic_names 会把裸名改写成点号全名，所以最终 prompt 里
#      还残留裸名 ⇒ 控件名映射错了（比如 ROLE_SPECS 写的是 widget="aspect_ratio"）。
#   2. ComfyUI 不会因此报错 —— validate_inputs 只遍历**声明过的**输入名，
#      从不反向检查 prompt；execution.get_input_data 也只在 input_category
#      非 None 时才把值放进 input_data_all。
#   3. 结果：值被静默丢弃。用户在前端把「比例」从 9:16 改成 16:9，点了运行，
#      工作流里却还是 9:16 —— 界面看起来完全正常，改动毫无效果。
# 这种「静默无效」比直接报错危险得多，所以给 error 级。
DYNAMIC_ALIAS_KIND = "dynamic_alias_bare"


def bare_alias_map(class_type, object_info):
    """{裸名: 点号全名} —— 该节点动态子输入的别名表。

    只收「动态展开出来的」子输入（名字里带点），因为只有它们的裸名是错的。

    注意不能复用 finalized_schema：它是按**当前选中的档位**展开的，档位对不上
    就一个子输入都不展开。这里要的是「这个节点可能出现哪些子输入」，所以把
    动态下拉的**所有**档位并起来看。
    """
    spec = object_info.get(class_type) or {}
    out = {}

    def walk(d, prefix):
        for sec in ("required", "optional"):
            for name, s in (d.get(sec) or {}).items():
                if not isinstance(s, (list, tuple)) or not s:
                    continue
                t = s[0]
                opts = s[1] if len(s) > 1 and isinstance(s[1], dict) else {}
                full = (prefix + "." + name) if prefix else name
                if prefix:
                    out.setdefault(name, full)
                if t == DYNAMIC_COMBO:
                    for o in (opts.get("options") or []):
                        if isinstance(o, dict):
                            walk(o.get("inputs") or {}, full)
                elif t == DYNAMIC_AUTOGROW:
                    tpl = opts.get("template") or {}
                    names = tpl.get("names")
                    if names is None and tpl.get("prefix") is not None:
                        names = ["%s%d" % (tpl["prefix"], i)
                                 for i in range(int(tpl.get("max") or 0))]
                    for nm in (names or []):
                        out.setdefault(nm, full + "." + nm)

    walk(spec.get("input") or {}, "")
    return out


# read_widget 找不到时的哨兵（区别于合法的 None / 0 / ""）
MISSING = object()


def read_widget(node, widget, object_info=None):
    """按控件名从 widgets_values 里取值。控件名可以是点号全名。

    工作流的 `inputs[].widget.name` 存的是**裸名**（aspect_ratio），而 API 名是
    点号全名（model.aspect_ratio）。角色表里写的是 API 名，所以查值时要两边都试，
    否则界面一打开就显示不出工作流里的真实设置。
    """
    names, _src = widget_names(node, object_info or {})
    wv = _normalise_widgets_values(node.get("widgets_values"))
    cands = [widget]
    if "." in str(widget):
        cands.append(str(widget).rsplit(".", 1)[1])
    for c in cands:
        if c in names:
            i = names.index(c)
            if i < len(wv):
                return wv[i]
    return MISSING


def blocking(errors):
    """从校验结果里挑出真正会挡住执行的项。"""
    return [e for e in errors if e.get("severity", "error") == "error"]


def _type_compatible(received, expected):
    """镜像 comfy_execution.validation.validate_node_input 的宽松判断。"""
    if received is None or expected is None:
        return True
    if isinstance(expected, list):
        return received in expected
    if not isinstance(expected, str):
        return True
    if received == expected:
        return True
    # 通配 / MatchType / 动态类型：一律放行
    for token in (received, expected):
        if not isinstance(token, str):
            continue
        if token == "*" or "MATCHTYPE" in token or token.endswith("_V3"):
            return True
    return received in [p.strip() for p in expected.split(",")]


def validate_prompt(prompt, object_info, allowed_inputs=None):
    """离线校验 API prompt。返回错误列表（空 = 通过）。

    检查项（对齐 ComfyUI execution.validate_inputs）：
      未知节点类型 / 必填缺失 / 控件值类型 / 数值域 / 下拉取值 /
      连线目标存在 / 槽位越界 / 连线两端类型兼容 / 存在输出节点。
    `allowed_inputs` = {node_id: [前端动态生成的输入名]}，用于放行
    不在 /object_info 里、但确实由前端生成的输入（如 Gemini 的 image_1）。
    """
    errors = []
    allowed_inputs = allowed_inputs or {}

    def err(node_id, ntype, kind, detail):
        errors.append({"node": node_id, "class_type": ntype, "kind": kind,
                       "detail": detail,
                       "severity": "warn" if kind in WARN_KINDS else "error"})

    # 输出槽位类型表：{node_id: [return_type, ...]}
    out_types = {}
    for nid_s, node in prompt.items():
        spec = object_info.get(node["class_type"])
        if spec:
            out_types[nid_s] = list(spec.get("output") or [])

    # 只校验「输出节点及其上游」——与 ComfyUI 一致。
    # 工作流里常有备用分支（连了但没接到输出节点），ComfyUI 根本不校验它们，
    # 我们也别报错，否则会把用户吓到。
    outputs = [nid for nid, node in prompt.items()
               if (object_info.get(node["class_type"]) or {}).get("output_node")]
    live = set()
    if outputs:
        stack = list(outputs)
        while stack:
            nid = stack.pop()
            if nid in live:
                continue
            live.add(nid)
            # ⚠️ 必须走 active_inputs：switch 未选中的分支不会执行，
            #    也就不该被校验。实测全流程 check 会因为没选中的本地
            #    Wan 分支缺模型而报 3 条阻塞错误，而实际跑 i2v 时
            #    走的是云端 Kling，那三个模型根本用不到。
            for src in active_inputs(prompt[nid]):
                if src in prompt:
                    stack.append(src)

    for nid_s, node in prompt.items():
        if outputs and nid_s not in live:
            continue
        ct = node["class_type"]
        spec = object_info.get(ct)
        if spec is None:
            err(nid_s, ct, "unknown_type", "节点类型未注册")
            continue
        inp = spec.get("input") or {}
        dreq, dopt = finalized_schema(ct, node["inputs"], object_info)
        declared = {}
        for name, (t, opts) in dreq.items():
            declared[name] = ("required", t, opts)
        for name, (t, opts) in dopt.items():
            declared.setdefault(name, ("optional", t, opts))

        got = node["inputs"]
        allowed = set(allowed_inputs.get(nid_s) or ())

        # 未声明的输入名 → 控件名映射错了（前端动态输入 / 自动增长槽位除外）
        dyn_prefix = dynamic_slot_prefix(ct, object_info)
        alias = bare_alias_map(ct, object_info)
        for name in got:
            if name in declared or name in allowed:
                continue
            if _is_dynamic_slot(name, dyn_prefix):
                # 节点自己支持的「连一个多一个」槽位，ComfyUI 也放行
                continue
            if "." not in name and name in alias:
                # 裸名别名：写成了 aspect_ratio，应该是 model.aspect_ratio。
                # ComfyUI 不报错、直接丢值 → 控件静默失效。必须挡住。
                err(nid_s, ct, DYNAMIC_ALIAS_KIND,
                    "输入「%s」应是「%s」—— 写成裸名会被 ComfyUI 静默丢弃，"
                    "这个控件不会生效" % (name, alias[name]))
                continue
            err(nid_s, ct, "unknown_input",
                "输入「%s」不在节点声明里（控件名映射可能有误）" % name)

        _active_src = set(active_inputs(node))
        for name, (sec, t, opts) in declared.items():
            if name not in got:
                if sec == "required":
                    err(nid_s, ct, "required_missing", "缺少必填输入「%s」" % name)
                continue
            v = got[name]
            if _link_type_ok(v):
                # switch 未选中的那一路不会执行，跳过校验（同 live 的理由）。
                if str(v[0]) not in _active_src:
                    continue
                src, slot = v[0], v[1]
                if src not in prompt:
                    err(nid_s, ct, "dangling_link", "「%s」指向不存在的节点 %s" % (name, src))
                    continue
                types = out_types.get(src) or []
                if not isinstance(slot, int) or slot >= len(types):
                    err(nid_s, ct, "bad_slot",
                        "「%s」连线槽位越界：节点 %s 只有 %d 个输出" % (name, src, len(types)))
                    continue
                if not _type_compatible(types[slot], t):
                    err(nid_s, ct, "link_type_mismatch",
                        "「%s」需要 %s，但上游节点 %s 的输出是 %s"
                        % (name, t if not isinstance(t, list) else "COMBO", src, types[slot]))
                continue
            # 值检查
            if isinstance(t, list):
                if v not in t:
                    # remote i2v 刚上传的首帧：object_info 偶发未刷新，文件已在 input/
                    if not (ct == "LoadImage" and name == "image"
                            and isinstance(v, str) and v.startswith("_drama_i2v_")):
                        err(nid_s, ct, "bad_combo",
                            "「%s」取值 %r 不在下拉选项里" % (name, v))
            elif t == "INT":
                if isinstance(v, bool) or not isinstance(v, int):
                    if not (isinstance(v, float) and v == int(v)):
                        err(nid_s, ct, "bad_type",
                            "「%s」应为整数，实际 %r" % (name, v))
                else:
                    lo, hi = opts.get("min"), opts.get("max")
                    if lo is not None and v < lo:
                        err(nid_s, ct, "out_of_range", "「%s」=%s 小于最小值 %s" % (name, v, lo))
                    if hi is not None and v > hi:
                        err(nid_s, ct, "out_of_range", "「%s」=%s 大于最大值 %s" % (name, v, hi))
            elif t == "FLOAT":
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    err(nid_s, ct, "bad_type", "「%s」应为小数，实际 %r" % (name, v))
                else:
                    lo, hi = opts.get("min"), opts.get("max")
                    if lo is not None and v < lo:
                        err(nid_s, ct, "out_of_range", "「%s」=%s 小于最小值 %s" % (name, v, lo))
                    if hi is not None and v > hi:
                        err(nid_s, ct, "out_of_range", "「%s」=%s 大于最大值 %s" % (name, v, hi))
            elif t == "BOOLEAN":
                if not isinstance(v, bool):
                    err(nid_s, ct, "bad_type", "「%s」应为布尔值，实际 %r" % (name, v))
            elif t == "STRING":
                if not isinstance(v, str):
                    err(nid_s, ct, "bad_type", "「%s」应为文本，实际 %r" % (name, v))
            elif t == "COMBO":
                # 字符串形式的动态下拉：选项由节点自己决定，这里不校验
                pass

    # 至少要有输出节点
    if not any((object_info.get(n["class_type"]) or {}).get("output_node")
               for n in prompt.values()):
        errors.append({"node": "-", "class_type": "-", "kind": "no_output",
                       "severity": "error",
                       "detail": "工作流里没有输出节点（OUTPUT_NODE），ComfyUI 会拒绝执行"})
    return errors


# ══════════════════════════════════════════════════════════════════════
# 角色（给桌面端用的「友好参数」→ 节点+控件）
# ══════════════════════════════════════════════════════════════════════

# 每项：key → {label, match:{type,title_contains,nth}, widget, kind, hint}
# title_contains 用的是生成器写死的标题片段，比节点 id 稳定得多。
ROLE_SPECS = [
    # ── 区一：剧本 → 分镜 ──────────────────────────────────────────
    dict(key="script", label="剧本 / 小说原文", group="input",
         match=dict(type="DramaScriptToStoryboard"), widget="script",
         kind="text", hint="直接粘贴或上传 txt 小说；越具体，分镜越准"),
    dict(key="drama_name", label="剧名", group="input",
         match=dict(type="DramaScriptToStoryboard"), widget="drama_name",
         # ⚠️ 必须同时写「★ 剧名」那个原始字符串节点：
         #    工作流里所有输出路径 = 根目录 + 节点1，只写区一节点的话
         #    路径仍然用工作流里写死的「我的漫剧」，配音/字幕/成片全落错目录。
         also=[dict(type="PrimitiveStringMultiline",
                    title_any=["★ 剧名", "剧名"], widget="value")],
         kind="text", hint="决定输出目录名，所有路径自动跟随"),
    dict(key="genre", label="题材", group="input",
         match=dict(type="DramaScriptToStoryboard"), widget="genre",
         kind="combo", hint="影响台词风格与画面气质"),
    dict(key="custom_genre", label="自定义题材", group="input",
         match=dict(type="DramaScriptToStoryboard"), widget="custom_genre",
         kind="text", hint="题材选「自定义」时填这里"),
    dict(key="shots", label="目标分镜数", group="input",
         match=dict(type="DramaScriptToStoryboard"), widget="shots",
         kind="int", hint="建议 16~32；越多成片越长"),
    dict(key="platform", label="发布平台", group="input",
         match=dict(type="DramaScriptToStoryboard"), widget="platform",
         kind="combo", hint="决定节奏与钩子写法"),
    dict(key="characters", label="角色设定（可留空）", group="input",
         match=dict(type="DramaScriptToStoryboard"), widget="characters",
         kind="text", hint="如「苏晚：30岁女性，清冷；陆时衍：32岁男性，腹黑」"),

    # ── 画面风格 ──────────────────────────────────────────────────
    dict(key="style_preset", label="画面风格（画风预设）", group="style",
         match=dict(type="DramaScriptToStoryboard"), widget="style_preset",
         kind="combo", hint="43 种画风预设；选中后自动改写下方「画风串」",
         # ⭐⭐ 出图节点（取镜）必须吃**同一个**预设。
         #    ── 为什么（实测踩到「图完全不按提示词生成」）──────────────
         #    上面 match 只命中 `DramaScriptToStoryboard`（拆镜），
         #    它只影响**文字**分镜里的画风描述。
         #    而真正把画风串送进 CLIP 的是 `DramaStoryboardLoad`（节点 30 取镜），
         #    它的 style_preset / style 都是**工作流里写死的**「国漫厚涂」。
         #    于是界面选「电影质感」，出图却永远用国漫厚涂；
         #    更糟的是「电影质感」是写实向，配 SDXL 动漫模型
         #    `animagine-xl-3.1` ⇒ 模型两头不靠，退化成抽象几何图
         #    （实测出图是一根塔，和「雨夜花轿」毫无关系）。
         #    界面显示 A、实际跑 B —— 这类割裂最难自查，必须同源。
         also=[dict(type="DramaStoryboardLoad", widget="style_preset")]),
    dict(key="style", label="画风串（进阶，可手改）", group="style",
         # 2026-11-06：文档区 orphan「★ 画风串」Primitive 已按约定 prune。
         # 真正进 CLIP / 取镜的是 DramaStoryboardLoad.style（无连线 widget）。
         # 主匹配必须指到它，否则 missing_roles 误报横幅，且 apply_overrides
         # 写不进取镜节点（界面改了画风串也不生效）。
         match=dict(type="DramaStoryboardLoad"),
         widget="style", kind="text", hint="实际送进提示词的风格串",
         # 若 INCLUDE_DOC_ZONE=1 重建出文档 Primitive，顺带同步（缺失不算错）。
         also=[dict(type="PrimitiveStringMultiline",
                    title_any=["画风串", "风格串", "STYLE 串", "★ 画风"],
                    widget="value")]),
    dict(key="pos_en", label="提示词英文版", group="internal",
         match=dict(type="DramaStoryboardLoad"), widget="pos_en",
         kind="text", hidden=True,
         hint="后端自动翻译填入；本地 SD 只认英文，留空则用分镜表原文"),
    dict(key="cache_bust", label="缓存令牌", group="internal",
         match=dict(type="DramaStoryboardLoad"), widget="cache_bust",
         kind="text", hidden=True,
         hint="本镜内容指纹，强制重算"),

    # ── 文本解析模型 ──────────────────────────────────────────────
    dict(key="llm_base_url", label="文本模型 · 接口地址", group="llm",
         match=dict(type="DramaScriptToStoryboard"), widget="base_url",
         kind="text", hint="如 https://api.deepseek.com/v1"),
    dict(key="llm_model", label="文本模型 · 名称", group="llm",
         match=dict(type="DramaScriptToStoryboard"), widget="model",
         kind="text", hint="如 deepseek-chat / gpt-4o-mini"),
    dict(key="llm_api_key", label="文本模型 · API Key", group="llm",
         match=dict(type="DramaScriptToStoryboard"), widget="api_key",
         kind="password", hint="只存在本机 data/settings.json"),
    dict(key="llm_temperature", label="文本模型 · 温度", group="llm",
         match=dict(type="DramaScriptToStoryboard"), widget="temperature",
         kind="float", hint="0.7~1.2 之间比较稳"),
    dict(key="storyboard_mode", label="分镜模式", group="llm",
         match=dict(type="DramaScriptToStoryboard"), widget="storyboard_mode",
         kind="combo", hint="标准分镜 / Next Scene 链式分镜"),
    dict(key="mock", label="空跑（不调模型，出假分镜）", group="llm",
         match=dict(type="DramaScriptToStoryboard"), widget="mock",
         kind="bool", hint="调试用：先验证流程通不通"),

    # ── 生图 / 生视频接口 ─────────────────────────────────────────
    # 注意：另一个 agent 会给所有标题加「STEPx-y」前缀（实测 `接口① ★ 出图…`
    # 变成 `STEP4-7 出图接口开关（…）`）。前缀会变，语义尾巴不会 ——
    # 所以优先匹配尾巴，并把老前缀留作兜底。
    # 这两个开关直接决定「花不花钱」：丢了它，用户以为选了本地、实际跑了云端。
    dict(key="image_local", label="接口① 出图：True=本地 / False=云端 API", group="model",
         match=dict(type="ComfySwitchNode",
                    title_any=["出图接口开关", "接口①"]), widget="switch",
         kind="bool", hint="默认云端（Gemini Nano Banana 2）"),
    dict(key="video_local", label="接口② 静转动：True=本地 LTX / False=云端 Kling", group="model",
         match=dict(type="ComfySwitchNode",
                    title_any=["静转动接口开关", "接口②"]), widget="switch",
         kind="bool", hint="默认本地 LTX"),

    # ⚠ 下面 4 条是**兜底**：正常情况下界面上用的是按接线生成的 img_v1_*
    #   （见 vendor_roles）。留着它们是为了「工作流里那个 ImpactSwitch 被人删了」
    #   时不至于连 Gemini 的参数都调不了。
    # 这几项必须写**点号全名**（model.aspect_ratio 而不是 aspect_ratio）。
    # 写成裸名不会报错，ComfyUI 会静默丢值 —— 界面上改了却毫无效果（实测过）。
    # 校验器里的 dynamic_alias_bare 就是专门挡这个的。
    dict(key="img_model", label="生图模型（云端）", group="model",
         match=dict(type="GeminiNanoBanana2V2"), widget="model",
         kind="combo", hint="Nano Banana 2 / Gemini 系列"),
    dict(key="img_aspect", label="生图比例", group="model",
         match=dict(type="GeminiNanoBanana2V2"), widget="model.aspect_ratio",
         kind="combo", hint=""),
    dict(key="img_resolution", label="生图分辨率档", group="model",
         match=dict(type="GeminiNanoBanana2V2"), widget="model.resolution",
         kind="combo", hint="1K / 2K / 4K"),
    dict(key="img_thinking", label="生图思考档", group="model",
         match=dict(type="GeminiNanoBanana2V2"), widget="model.thinking_level",
         kind="combo", hint="MINIMAL 最快"),

    dict(key="ckpt", label="生图模型（本地）", group="model",
         match=dict(type="CheckpointLoaderSimple"), widget="ckpt_name",
         kind="combo", hint="接口① 选「本地」时生效"),

    # ── ⭐ 生视频模型三件套：**可配置**，不写死在工作流里 ────────────────
    #    ⭐⭐ 为什么必须有（2026-11-30 实测）：
    #       工作流里 UNETLoader/CLIPLoader/VAELoader 的取值是硬编码的
    #       wan2.2_ti2v_5B_fp16 / umt5_xxl_fp8_e4m3fn_scaled / wan2.2_vae。
    #       只要换一台机器（本机没这套 Wan 模型），i2v 整条链路就报
    #       `bad_combo`，而界面上**没有任何地方能改这三个值** ——
    #       用户只能去手改工作流 JSON。
    #       现在它们和 ckpt 一样是「角色」，取值由设置决定；
    #       留空时保持工作流原值（不写死 = 也不强改）。
    dict(key="vid_unet", label="生视频模型 · UNet", group="model",
         match=dict(type="UNETLoader"), widget="unet_name",
         kind="combo", hint="Wan 静转动主模型（留空＝用工作流里的值）"),
    dict(key="vid_clip", label="生视频模型 · 文本编码器", group="model",
         match=dict(type="CLIPLoader"), widget="clip_name",
         kind="combo", hint="Wan 系列配 umt5-xxl（留空＝用工作流里的值）"),
    dict(key="vid_vae", label="生视频模型 · VAE", group="model",
         match=dict(type="VAELoader"), widget="vae_name",
         kind="combo", hint="留空＝用工作流里的值"),

    # ── ⭐ 本地静转动用哪条链路：Wan 还是 LTX ──────────────────────────
    #    ⭐⭐ 为什么必须暴露（真实踩到）：
    #       工作流里有**两条**本地静转动分支 ——
    #         · Wan2.2-5B（节点 69/71/72/76）需要 wan2.2_ti2v_5B + umt5_xxl + wan2.2_vae；
    #         · LTX 草稿（节点 56/57/65）只要 LTX checkpoint + t5xxl。
    #       到底走哪条由节点 78「★ 本地静转动引擎」的 select 决定，
    #       而它原来是写死的 `1`（Wan）。没有 Wan 模型的机器上，
    #       用户在界面上**没有任何开关**能切到 LTX，只能手改工作流 JSON。
    dict(key="vid_local_engine", label="本地静转动引擎", group="model",
         match=dict(type="ImpactSwitch", title_contains="静转动"),
         widget="select", kind="int",
         hint="1 = Wan2.2-5B（需要 Wan 三件套）／2 = LTX 草稿（只需 LTX 模型）"),

    # ── ⭐ 本地出图（CPU 采样）的两个提速杠杆 ───────────────────────────
    #    ⭐⭐ 为什么必须有（2026-10-10 实测，本机 AMD Renoir / 无 GPU /
    #       15.4G 内存空闲仅 3.5G，模型 fp32 占 3.28G）：
    #         ResolutionSelector.megapixels = 2.0 → 约 1056×1872
    #         KSampler.steps                = 25
    #       ⇒ 实测约 **418 秒/步**，一镜 ≈ 3.6 小时，24 镜 ≈ 86 小时。
    #       而同机器降到 0.49MP 只要约 36 秒/步（**19 倍**，超线性 ——
    #       像素一大就超出可用内存、开始换页）。
    #       这两个值**原来一个都没暴露**，用户在界面上完全无从下手，
    #       只能眼睁睁看着进度条爬。降它们几乎不影响「云端出图」那条路
    #       （ResolutionSelector 只喂本地 EmptyLatentImage / ImageScale /
    #        本地 LTX i2v，不喂任何 partner/* 云端节点）。
    dict(key="img_megapixels", label="本地出图 · 像素量（越小越快）", group="model",
         match=dict(type="ResolutionSelector"), widget="megapixels",
         kind="float",
         # ⭐ SDXL 的硬约束：按 1024×1024 训练，低于 ~0.9MP 画质会明显崩
         #    （肢体错乱 / 糊）。所以 SDXL 下推荐 1.0~2.0，别再用 SD1.5 时代的 0.5。
         hint="SDXL 请用 1.0（752×1328）~ 2.0（1088×1928）；"
              "低于 0.9 画质会明显崩（SDXL 按 1024² 训练）。"
              "若换回 SD1.5 模型，0.5 也可用且快得多"),
    dict(key="img_steps", label="本地出图 · 采样步数", group="model",
         match=dict(type="KSampler"), widget="steps",
         kind="int",
         hint="Liblib 截图默认 30；dpmpp_2m 约 20~25 步收敛；12 步可出草图"),
    dict(key="img_seed", label="出图种子", group="model",
         match=dict(type="KSampler"), widget="seed",
         kind="int",
         hint="固定整数可复现；-1=随机（界面侧解析）"),
    dict(key="img_cfg", label="CFG / 引导系数", group="model",
         match=dict(type="KSampler"), widget="cfg",
         kind="float",
         hint="Liblib 截图默认 3.5（Flux-like）；SD 系可调到 ~7"),
    dict(key="img_sampler", label="采样器", group="model",
         match=dict(type="KSampler"), widget="sampler_name",
         kind="combo",
         hint="Liblib 默认 Euler；Comfy 侧多为 euler / dpmpp_2m"),
    dict(key="i2i_denoise", label="图生图降噪", group="model",
         match=dict(type="KSampler"), widget="denoise",
         kind="float",
         hint="i2i 默认 0.75；越低越贴参考"),
    # Phase-2：旁路注入（apply_consistency_params 扫描节点）。
    # optional+inject：无 ControlNetApply 时不算「缺控件」吓人横幅，
    # 而记入 settings_driven（由一致性参数注入）。
    dict(key="cn_enabled", label="ControlNet 开关", group="model",
         match=dict(type="ControlNetApply"), widget="strength",
         kind="bool", optional=True, inject="consistency",
         hint="由一致性参数注入；开启后向 CN/easy controlnet 节点写权重；无节点则 skip"),
    dict(key="cn_weight", label="ControlNet 权重", group="model",
         match=dict(type="ControlNetApply"), widget="strength",
         kind="float", optional=True, inject="consistency",
         hint="由一致性参数注入；按 type：Canny0.7 SoftEdge0.65 Depth0.65 OpenPose0.85"),
    dict(key="vid_fps", label="视频帧率", group="video",
         match=dict(type="VHS_VideoCombine"), widget="frame_rate",
         kind="int",
         hint="默认 24；尽力写入 Wan/VHS"),
    # ⚠️ 原来这里只写 `type="KSampler"`，与上面的 `img_cfg` 命中**同一个节点**，
    #    而 apply_overrides 按顺序逐条写，后写的 motion_strength 会把用户设的
    #    CFG 覆盖成 0.5（实测最终进 ComfyUI 的 cfg 恒为 0.5）。
    #    改为按标题定位到 i2v 采样器（Wan），并标 optional：工作流没有
    #    视频采样器时静默跳过，而不是报「缺控件」。
    dict(key="motion_strength", label="运动强度", group="video",
         match=dict(type="KSampler", title_any=["Wan"]), widget="cfg",
         kind="float", optional=True,
         hint="默认 0.5；写入 i2v 采样器（Wan），不碰出图 KSampler"),

    dict(key="vid_model", label="生视频模型（云端 Kling）", group="model",
         match=dict(type="KlingImage2VideoNode"), widget="model_name",
         kind="combo", hint=""),
    dict(key="vid_mode", label="生视频档位", group="model",
         match=dict(type="KlingImage2VideoNode"), widget="mode",
         kind="combo", hint="std / pro"),
    dict(key="vid_duration", label="单镜时长（秒）", group="model",
         match=dict(type="KlingImage2VideoNode"), widget="duration",
         kind="combo", hint="5 / 10"),

    # ── 输出 ──────────────────────────────────────────────────────
    dict(key="root", label="输出根目录", group="output",
         match=dict(type="PrimitiveStringMultiline", title_contains="输出根目录"),
         widget="value", kind="text", hint="所有产物落在这里的 <剧名>/ 下"),
    dict(key="size", label="成片尺寸", group="output",
         match=dict(type="DramaComposeEpisode"), widget="size",
         kind="combo", hint="竖屏 1080x1920 等"),
    dict(key="voice_backend", label="配音后端", group="output",
         match=dict(type="DramaVoiceAll"), widget="backend",
         kind="combo", hint="edge-tts 联网 / 系统 SAPI 离线"),
    dict(key="voice", label="音色", group="output",
         match=dict(type="DramaVoiceAll"), widget="voice",
         kind="combo", hint=""),

    # ── 逐镜循环用（界面不直接暴露，由「分步/全流程」自动驱动）──────────
    dict(key="shot_index", label="镜头序号", group="internal",
         match=dict(type="DramaStoryboardLoad"), widget="index",
         kind="int", hint="区二 是「一次一镜」，桌面端会按这个序号循环"),
    # ⭐ cache_bust：单镜重生成的关键。它是个**字面量输入**（非连线），
    #    写进 API prompt 后会参与 ComfyUI 的缓存签名 ⇒ 值一变，
    #    该镜及其下游子树全部重跑；其余镜没变 ⇒ 保持缓存、不重跑不花钱。
    #    ⚠️ 不能用 IS_CHANGED 读 csv_path 实现：实测 ComfyUI 0.30.2 调用
    #    IS_CHANGED 时 execution_list=None，连线输入是 None（读不到路径）。
    dict(key="cache_bust", label="缓存令牌", group="internal",
         match=dict(type="DramaStoryboardLoad"), widget="cache_bust",
         kind="text", hint="单镜重跑时写入该镜指纹，强制这一镜重算"),
    # ⭐ ref_pick：逐镜**定妆照**（角色一致性的关键）。
    #    格式 "3=镜003_ref.png;5=xxx.png"，由桌面端按 shots_meta.json 组装。
    #    留空 = 用工作流里 LoadImage 的全局定妆照（原行为）。
    dict(key="ref_pick", label="逐镜定妆照", group="internal",
         match=dict(type="DramaStoryboardLoad"), widget="ref_pick",
         kind="text", hint="按镜号指定定妆照，留空用全局图"),
    # ⭐ ref_pick_scene：逐镜**场景图**（场景一致性）。
    #    与 ref_pick 同构，但走另一路输出 → 下游第二图槽（Gemini image_2）。
    #    留空 = 用工作流里 LoadImage 的全局场景图（原行为）。
    dict(key="ref_pick_scene", label="逐镜场景图", group="internal",
         match=dict(type="DramaStoryboardLoad"), widget="ref_pick_scene",
         kind="text", hint="按镜号指定场景图，留空用全局图"),
    # ⭐ ref_pick_video：逐镜**参考视频**（参考生视频 D 组用）。
    #    格式 "3=打斗.mp4;5=已生成片段.mp4"，由桌面端按 shots_meta.json 组装。
    #    留空 = 不用参考视频（那 D 组就会因缺参考素材而报错，属预期）。
    dict(key="ref_pick_video", label="逐镜参考视频", group="internal",
         match=dict(type="DramaStoryboardLoad"), widget="ref_pick_video",
         kind="text", hint="按镜号指定参考视频（本地上传 / 复用已生成片段）"),
    # ⭐ only_shots：配音只重配指定镜号（"3" / "3,5,7" / "1-4"）。
    #    它是 DramaVoiceAll 的 required 输入，但工作流的 widgets_values 里没写
    #    （生成器只写了前 9 个控件），所以必须显式声明角色才能被覆写写进去。
    #    ⚠️ 漏了这条的后果：界面点了「只重配第 3 镜」，实际整集重配 —— 静默失效。
    dict(key="only_shots", label="只重配镜号", group="internal",
         match=dict(type="DramaVoiceAll"), widget="only_shots",
         kind="text", hint="只重配这几镜，如 3 或 3,5,7 或 1-4；空=整集"),

    # ── ⭐ 配音云端接口（预留）──────────────────────────────────────
    #    这四个是 DramaVoiceAll 的 required 输入，但工作流的 widgets_values
    #    里没写（生成器只写了前 9 个控件），所以必须显式声明角色才能被覆写。
    #    留空时不注入 → 节点用自己的默认值 → 完全走 edge-tts / SAPI，行为不变。
    dict(key="tts_base_url", label="配音接口地址", group="internal",
         match=dict(type="DramaVoiceAll"), widget="tts_base_url",
         kind="text", hint="OpenAI 兼容端点，如 https://api.openai.com/v1；留空=不启用"),
    dict(key="tts_api_key", label="配音接口 Key", group="internal",
         match=dict(type="DramaVoiceAll"), widget="tts_api_key",
         kind="text", hint=""),
    dict(key="tts_model", label="配音模型", group="internal",
         match=dict(type="DramaVoiceAll"), widget="tts_model",
         kind="text", hint="如 tts-1"),
    dict(key="tts_voice", label="配音云端音色", group="internal",
         match=dict(type="DramaVoiceAll"), widget="tts_voice",
         kind="text", hint="服务商文档里的音色名，如 alloy"),
    # ⭐ voice_token：配音内容指纹。同样不在 widgets_values 里，必须声明角色。
    #    漏了它的后果：改了台词 / 删了产物后，配音节点缓存命中、根本不执行
    #    （实测踩到：日志「命中缓存 9 个节点」，输出却报「跳过(已有)」）。
    dict(key="voice_token", label="配音内容指纹", group="internal",
         match=dict(type="DramaVoiceAll"), widget="voice_token",
         kind="text", hint="桌面端自动填；变了就强制重配"),
]


# ══════════════════════════════════════════════════════════════════════
# 出图厂商切换（ImpactSwitch）→ 按接线动态生成角色
# ══════════════════════════════════════════════════════════════════════
#
# 工作流把 N 家出图厂商接到 ImpactSwitch 的 input1..inputN，`select` 决定用哪家。
# 厂商名单会变（实测从 1 家长到 6 家），所以这里一律从**接线**里读，不写死。
#
# 实测确认过的两件事（都是零成本探针验的，见 memory 里的记录）：
#   1. select=1..6 各自只执行对应那一家，不会 6 家一起跑烧钱。
#      机制：ImpactSwitch 把 input1..N 声明成 lazy，check_lazy_status 只请求
#      input{select} 那一个；而 validate_inputs 只递归 input1（唯一被声明的槽位）。
#   2. 子参数必须写成点号全名（model.aspect_ratio）。写裸名 ComfyUI 不报错、
#      直接丢值 —— 界面正常、参数无效。所以下面生成的 widget 一定是全名。
#
# 另外：Flux2ImageNode 与 OpenAIGPTImageNodeV2 需要登录 Comfy 账号才能用，
# 未登录时会在执行时报 "Unauthorized: Please login first"（在参数校验之前）。
# 界面据此把它们标出来，免得用户选了才发现。

VENDOR_SWITCH_TYPES = ("ImpactSwitch",)

# 不暴露给界面的输入：连线用的、工作流自己喂的、以及成倍放大花费的批量参数
VENDOR_HIDE = frozenset({
    "prompt", "seed", "control_after_generate",
    "images", "files", "mask",
    "moodboard_id", "moodboard_strength", "style_reference",
    "max_images", "fail_on_partial", "number_of_images", "n",
    "system_prompt", "temperature", "top_p", "response_modalities",
})

# 需要登录 Comfy 账号才能用的厂商节点（实测报 Unauthorized）
VENDOR_NEEDS_LOGIN = frozenset({"Flux2ImageNode", "OpenAIGPTImageNodeV2"})

VENDOR_FIELD_LABELS = {
    "model": "模型",
    "aspect_ratio": "比例",
    "resolution": "分辨率档",
    "thinking_level": "思考档",
    "size_preset": "尺寸预设",
    "width": "宽",
    "height": "高",
    "creativity": "创意度",
    "quality": "画质",
    "background": "背景",
    "size": "尺寸",
    "custom_width": "自定义宽",
    "custom_height": "自定义高",
    "watermark": "加平台水印",
    "thinking": "深度思考",
}

VENDOR_FIELD_HINTS = {
    "width": "像素；与「尺寸预设」冲突时以预设为准",
    "height": "像素；与「尺寸预设」冲突时以预设为准",
    "size_preset": "选 Custom 之外的预设会覆盖宽高",
    "custom_width": "仅当「尺寸」选 Custom 时生效",
    "custom_height": "仅当「尺寸」选 Custom 时生效",
}

# ── 生视频 / 图像编辑的字段名补充 ──────────────────────────────────
VIDEO_FIELD_LABELS = dict(VENDOR_FIELD_LABELS)
VIDEO_FIELD_LABELS.update({
    "model_name": "模型档",
    "mode": "档位",
    "duration": "时长（秒）",
    "duration_seconds": "时长（秒）",
    "resolution": "分辨率档",
    "generate_audio": "生成音频",
    "camera_fixed": "固定镜头",
    "safety_tolerance": "安全阈值",
    "prompt_extend": "自动扩写提示词",
    "negative_prompt": "负向提示词",
    "start_frame": "首帧图",
    "image": "输入图",
    "first_frame": "首帧图",
    "last_frame": "尾帧图",
    "input_image": "参考图",
    "num_frames": "帧数",
    "fps": "帧率",
    # 参考生视频（D 组）新增字段
    "ratio": "画面比例",
    "keep_original_sound": "保留原声",
    "shot_type": "镜头类型",
})

VIDEO_FIELD_HINTS = {
    "duration": "单位秒；与镜数无关，是单镜时长",
    "aspect_ratio": "竖屏漫剧请选 9:16",
    "ratio": "竖屏漫剧请选 9:16（adaptive = 跟随参考视频）",
    "resolution": "云端按时长×分辨率计费，越高越贵",
    "generate_audio": "会额外计费；需要配音时开着",
    "prompt_extend": "由平台自动扩写，可能改变画面意图",
    "input_image": "来自「角色参考图」LoadImage，保证一致性",
    "keep_original_sound": "保留参考视频的原声；漫剧一般关掉，后期统一配音",
}

# 视频类要隐藏的输入（连线用的、或由工作流喂的）
VIDEO_HIDE = frozenset({
    "prompt", "negative_prompt", "seed", "control_after_generate",
    "audio", "last_frame", "mask", "files", "system_prompt",
    "start_frame", "first_frame", "image", "images", "input_image",
    "watermark", "unload_models", "free_memory",
    # 参考生视频（D 组）：参考素材都是连线槽，不该让用户在面板里填
    "reference_video", "reference_images", "reference_image",
    "video", "video_1", "video_2", "video_3",
    "image_1", "image_2", "image_3",
    "auto_downscale", "auto_upscale",
    # Seedance 2.0 的 Autogrow 槽名（reference_videos/audios/assets）
    "reference_videos", "reference_audios", "reference_assets",
})

# ⭐ 引擎选择器分组定义。桌面端**不写死任何厂商名单** ——
#   每组的成员都靠「接线拓扑 + 上游输出类型」在运行时发现，
#   所以生成器加/删一家引擎，面板自动跟着变。
ENGINE_GROUPS = [
    {
        "prefix": "img",
        "out_type": "IMAGE",
        "min_up": 2,
        "group": "image",
        "group_label": "出图引擎",
        "labels": VENDOR_FIELD_LABELS,
        "hints": VENDOR_FIELD_HINTS,
        "hide": VENDOR_HIDE,
    },
    {
        "prefix": "t2v",
        "out_type": "VIDEO",
        "min_up": 2,
        "group": "t2v",
        "group_label": "文生视频引擎",
        "labels": VIDEO_FIELD_LABELS,
        "hints": VIDEO_FIELD_HINTS,
        "hide": VIDEO_HIDE,
    },
    {
        "prefix": "i2v",
        "out_type": "VIDEO",
        "min_up": 2,
        "group": "i2v",
        "group_label": "图生视频引擎",
        "labels": VIDEO_FIELD_LABELS,
        "hints": VIDEO_FIELD_HINTS,
        "hide": VIDEO_HIDE,
    },
    {
        "prefix": "edit",
        "out_type": "IMAGE",
        "min_up": 3,
        "group": "edit",
        "group_label": "图像编辑引擎",
        "labels": VENDOR_FIELD_LABELS,
        "hints": VENDOR_FIELD_HINTS,
        "hide": VENDOR_HIDE,
    },
    # ⭐ D 组：参考生视频（2026-10-04 新增）。
    #    吃「参考视频」+「多张定妆照」，产出 VIDEO。
    #    ⚠ 必须排在 t2v / i2v 之后：三组的 out_type 都是 VIDEO，
    #    `engine_roles` 靠 `claimed` 集合保证「一个 ImpactSwitch 只被一组认领」，
    #    顺序决定谁拿哪个开关。t2v 拿上游最多的那个，i2v 拿次之，r2v 拿剩下的。
    {
        "prefix": "r2v",
        "out_type": "VIDEO",
        "min_up": 2,
        "group": "r2v",
        "group_label": "参考生视频引擎",
        "labels": VIDEO_FIELD_LABELS,
        "hints": VIDEO_FIELD_HINTS,
        "hide": VIDEO_HIDE,
    },
]


def _declared_flat(class_type, object_info):
    """{名字: (type, opts)} —— 该节点**顶层**声明的输入（不展开动态子项）。"""
    spec = object_info.get(class_type) or {}
    out = {}
    for sec in ("required", "optional"):
        for nm, sv in ((spec.get("input") or {}).get(sec) or {}).items():
            if isinstance(sv, (list, tuple)) and sv:
                opts = sv[1] if len(sv) > 1 and isinstance(sv[1], dict) else {}
                out[nm] = (sv[0], opts)
    return out


def _dynamic_option_inputs(class_type, object_info, parent="model"):
    """{档位key: {子输入名: (type, opts)}} —— 动态下拉每个档位自己的子输入。

    每个档位的子输入**不一样**（Gemini 的 Lite 只支持 1K；Seedream 的 lite 多出
    max_images）。所以选项列表要按档位分开给，界面才能跟着换。
    """
    decl = _declared_flat(class_type, object_info)
    mt, mo = decl.get(parent, (None, {}))
    out = {}
    for o in (mo.get("options") or []):
        if not isinstance(o, dict) or not o.get("key"):
            continue
        subs = {}
        for sec in ("required", "optional"):
            for nm, sv in ((o.get("inputs") or {}).get(sec) or {}).items():
                if isinstance(sv, (list, tuple)) and sv:
                    opts = sv[1] if len(sv) > 1 and isinstance(sv[1], dict) else {}
                    subs[nm] = (sv[0], opts)
        out[o["key"]] = subs
    return out


def _kind_of(t, opts):
    """控件类型 → 界面控件种类。"""
    if isinstance(t, list) or t == "COMBO":
        return "combo"
    if t == "INT":
        return "int"
    if t == "FLOAT":
        return "float"
    if t == "BOOLEAN":
        return "bool"
    if t in (DYNAMIC_COMBO, DYNAMIC_AUTOGROW):
        return "combo"
    return "text"


def _options_of(t, opts):
    if isinstance(t, list):
        return list(t)
    o = opts.get("options")
    if isinstance(o, list) and o and isinstance(o[0], dict):
        return [x.get("key") for x in o if isinstance(x, dict) and x.get("key")]
    if isinstance(o, list):
        return list(o)
    return []


def find_switch_with_upstreams(doc, object_info=None, want_output="IMAGE",
                               min_upstreams=2):
    """找到「按接线拓扑判定」的引擎选择器 ImpactSwitch。

    判据：一个 ImpactSwitch，input1..inputN 接上来的**上游节点输出里含 `want_output`**，
    且数量 ≥ `min_upstreams`。

    - `want_output="IMAGE"` → 出图厂商选择器
    - `want_output="VIDEO"` → 文生视频 / 图生视频引擎选择器（可命中多个）

    ⭐ 为什么用**输出类型**而不是标题：另一个 agent 会不停改标题
    （实测 `接口①` → `STEP4-7 …`，最近又变成 `STEP x`）。
    输出类型是 `/object_info` 里的事实，改标题动不了它。

    `want_output` 传 `None` 时不做类型过滤（兼容旧行为）。
    """
    out = []
    for n in doc.nodes:
        if n.get("type") not in VENDOR_SWITCH_TYPES:
            continue
        pairs = []
        for e in (n.get("inputs") or []):
            m = re.fullmatch(r"input(\d+)", str(e.get("name") or ""))
            if not m or not e.get("link"):
                continue
            L = doc.links_by_id.get(e["link"])
            if not L:
                continue
            pairs.append((int(m.group(1)), L[1]))
        if len(pairs) < min_upstreams:
            continue
        if object_info is not None and want_output is not None:
            # 只认「输出里有 want_output」的上游 —— 排除别的用途的 ImpactSwitch
            n_ok = 0
            for _idx, nid in pairs:
                up = doc.by_id.get(nid)
                spec = object_info.get((up or {}).get("type")) or {}
                if want_output in (spec.get("output") or []):
                    n_ok += 1
            if n_ok < min_upstreams:
                continue
        pairs.sort()
        out.append((n, pairs))
    # 上游多的优先（更可能是「引擎选择器」而不是别的用途）
    out.sort(key=lambda t: -len(t[1]))
    return out


def find_vendor_switch(doc, object_info=None):
    """出图厂商选择器（保持旧签名，内部走通用实现）。

    ⚠️ 只认输出含 IMAGE 的上游 ⇒ **不会**误命中新增的文生视频/图生视频
    ImpactSwitch（那些上游输出是 VIDEO）。这是有意为之。
    """
    found = find_switch_with_upstreams(doc, object_info, "IMAGE", 2)
    return found[0] if found else None


def vendor_roles(doc, object_info=None, report=None):
    """生成出图厂商相关角色：一个「厂商」选择器 + 每家的参数。

    返回 (roles, schema)。schema 是给界面用的纯数据（哪家有哪几个参数、
    各档位下的选项分别是什么），不含任何 node_id 之外的工作流细节。
    """
    return engine_group_roles(doc, object_info, report, ENGINE_GROUPS[0])


def engine_group_roles(doc, object_info=None, report=None, spec=None,
                       exclude=None):
    """通用「引擎选择器 → 角色集」生成器。

    一个 `spec` 描述一组引擎（见 `ENGINE_GROUPS`）：
      - `prefix`    角色 key 前缀（`img` / `t2v` / `i2v` / `edit`）
      - `out_type`  上游输出类型（`IMAGE` / `VIDEO`），用来定位对应选择器
      - `min_up`    该组的最小上游数
    `exclude` 是**已被别组认领**的选择器节点 id 集合（防止两组抢同一个开关）。

    产出：
      - `<prefix>_vendor`：选择器本身（`select` 控件）
      - `<prefix>_v<n>_<field>`：第 n 家引擎的每个参数
    并返回 schema（含 `vendors` 数组）供界面渲染联动面板。
    """
    if not object_info:
        return {}, None
    spec = spec or ENGINE_GROUPS[0]
    prefix = spec["prefix"]
    sw_key = "%s_vendor" % prefix
    label_map = spec.get("labels") or VENDOR_FIELD_LABELS
    hint_map = spec.get("hints") or VENDOR_FIELD_HINTS
    hide = spec.get("hide") if spec.get("hide") is not None else VENDOR_HIDE

    all_found = find_switch_with_upstreams(
        doc, object_info, spec.get("out_type", "IMAGE"), spec.get("min_up", 2))
    exclude = exclude or set()
    found = [t for t in all_found if t[0].get("id") not in exclude] or all_found
    if not found:
        return {}, None
    sw, pairs = found[0]

    roles = {
        sw_key: {
            "node_id": sw.get("id"),
            "node_type": sw.get("type"),
            "title": sw.get("title") or "",
            "widget": "select",
        }
    }
    schema = []
    for idx, nid in pairs:
        node = doc.by_id.get(nid)
        if not node:
            continue
        ct = node.get("type")
        spec_oi = object_info.get(ct) or {}
        label = spec_oi.get("display_name") or ct
        decl = _declared_flat(ct, object_info)
        by_model = _dynamic_option_inputs(ct, object_info)

        models = [k for k in by_model]
        fields = []
        # 已被第 (0) 步当作「档位」暴露过的名字：第 (2) 步不要再当普通控件重复加
        seen_pre = set()

        def add_field(name, widget, t, opts, options_by_model=None, options=None,
                      models_with=None):
            key = "%s_v%d_%s" % (prefix, idx, name)
            roles[key] = {"node_id": nid, "node_type": ct,
                          "title": node.get("title") or "", "widget": widget}
            fields.append({
                "key": key, "name": name, "widget": widget,
                "label": label_map.get(name, name),
                "hint": hint_map.get(name, ""),
                "kind": _kind_of(t, opts),
                "options": options or [],
                "options_by_model": options_by_model or {},
                # 哪些档位**声明了**这个参数。界面靠它决定显不显示 ——
                # 不能用 options_by_model 里有没有 key 来判断：数值型参数的
                # 选项列表本来就是空的（Flux 的 width/height），会被误判成
                # 「这一档没有该参数」而整段藏起来。
                "models_with": models_with or [],
                # 数值控件的范围（界面上限制输入，也用来提示越界）
                "min": opts.get("min"), "max": opts.get("max"),
                "step": opts.get("step"),
                "default": opts.get("default"),
            })

        # (0) 模型/档位本身
        #  - 动态下拉（Gemini/Seedream/Flux/Krea/GPT）：options 是档位列表，
        #    每个档位带自己的一套子参数 → 界面换档位时要重画下面的字段。
        #  - 普通下拉（Grok / Kling / Seedance）：就是一个普通选项列表。
        #  - ⚠️ 有些节点**根本没有 model 输入**（Kling 只有 model_name；
        #    Flux3 文生视频连 model 都没有）⇒ 不要凭空造 `model` 角色，
        #    否则会出现指向不存在控件的 `i2v_v1_model`（改了没反应）。
        mt, mo = decl.get("model", (None, {}))
        if mt is not None:
            if models:
                add_field("model", "model", mt, mo, options=models)
            else:
                add_field("model", "model", mt, mo,
                          options=_options_of(mt, mo))
        else:
            # 没有 `model` 的节点：找它的「档位类」下拉（Kling 叫 model_name）
            for alt in ("model_name", "version", "mode_name"):
                amt, amo = decl.get(alt, (None, {}))
                if amt is not None and _options_of(amt, amo):
                    add_field(alt, alt, amt, amo, options=_options_of(amt, amo))
                    seen_pre.add(alt)
                    break

        # (1) 档位下的子输入 —— 名字必须写成 model.xxx
        seen = set()
        for mk, subs in by_model.items():
            for nm, (t, opts) in subs.items():
                if nm in hide or nm in seen:
                    continue
                seen.add(nm)
                obm, mw = {}, []
                for mk2, subs2 in by_model.items():
                    if nm in subs2:
                        mw.append(mk2)
                        obm[mk2] = _options_of(subs2[nm][0], subs2[nm][1])
                add_field(nm, "model." + nm, t, opts,
                          options_by_model=obm, models_with=mw)

        # (2) 顶层输入（Grok 的比例/分辨率、Kling 的 duration 就是顶层的）
        for nm, (t, opts) in decl.items():
            if nm in hide or nm in seen or nm in seen_pre or nm in ("model", "model_name"):
                continue
            if t in (DYNAMIC_COMBO, DYNAMIC_AUTOGROW):
                continue
            # 只暴露「真正是控件」的输入：
            #  - STRING 顶层多半是 prompt/negative_prompt（已 hide，双保险）
            #  - IMAGE / VIDEO / AUDIO / MASK / 各种 FILE 是**连线槽**，
            #    由工作流喂（参考图、首帧、音频…），不该让用户在面板里填。
            #    实测踩过：Kling 的 model_name 与 model 同时出现、
            #    Kontext 的 input_image / Wan 的 image 被当控件暴露。
            if t in ("STRING", "IMAGE", "VIDEO", "AUDIO", "MASK", "LATENT",
                     "CLIP", "MODEL", "VAE", "CONDITIONING",
                     "GEMINI_INPUT_FILES", "VHS_FILENAMES"):
                continue
            if isinstance(t, str) and (t.endswith("_FILES") or t.startswith("FILE")):
                continue
            if isinstance(t, str) and t == "COMBO" and not _options_of(t, opts):
                # 空选项的普通 COMBO：多半是运行时才填的（模型列表），跳过更稳
                continue
            add_field(nm, nm, t, opts, options=_options_of(t, opts))

        # 有「尺寸预设」的厂商（Seedream）：节点的逻辑是
        #   for label, w, h in presets:  if label == size_preset: 用预设的宽高; break
        #   匹配不上才回落到 width/height。
        # 所以预设一旦能匹配上，宽/高就是摆设 —— 提示写清楚，免得用户改了没反应。
        _names = {f["name"] for f in fields}
        if "size_preset" in _names:
            for f in fields:
                if f["name"] in ("width", "height"):
                    f["hint"] = "仅当「尺寸预设」选 Custom 时生效（否则以预设为准）"

        schema.append({
            "n": idx,
            "node_id": nid,
            "class_type": ct,
            "label": label,
            "needs_login": ct in VENDOR_NEEDS_LOGIN,
            "models": models,
            "model_key": "%s_v%d_model" % (prefix, idx),
            "fields": fields,
        })

    if not schema:
        return {}, None
    return roles, {
        "switch_node_id": sw.get("id"),
        "switch_key": sw_key,
        "prefix": prefix,
        "title": sw.get("title") or "",
        "group": spec.get("group") or "image",
        "group_label": spec.get("group_label") or "",
        "vendors": schema,
    }


def engine_roles(doc, object_info=None, report=None):
    """所有「引擎选择器」组：出图 / 文生视频 / 图生视频 / 图像编辑。

    返回 (roles, groups)。`groups` 是列表，界面据此渲染多个联动面板。
    ⭐ 关键：**按输出类型自动发现**，所以生成器加/删一家引擎，面板自动跟着变 ——
    不需要在桌面端里写死任何厂商名单。

    ⚠️ 同类型（IMAGE / VIDEO）有多组时，会命中**同一个** ImpactSwitch。
    用「已认领集合」保证**一个选择器只被一组占用**：
    按 ENGINE_GROUPS 的顺序取，后面的组跳过已被认领的选择器。
    这样出图（img）认领 IMAGE 那个主力选择器后，
    图像编辑（edit）会拿到**另一个** IMAGE 选择器（本次新增的那个）。
    """
    if not object_info:
        return {}, []
    roles, groups = {}, []
    claimed = set()
    for spec in ENGINE_GROUPS:
        try:
            r, g = engine_group_roles(doc, object_info, report, spec,
                                      exclude=claimed)
        except Exception:
            r, g = {}, None
        if r and g:
            claimed.add(g.get("switch_node_id"))
            roles.update(r)
            groups.append(g)
    return roles, groups


def resolve_roles(doc, object_info, report=None):
    """把 ROLE_SPECS 解析成 {key: {node_id, widget, node_type, title}}。

    缺节点/缺控件时跳过（工作流可能被裁剪过或正在被别人改）。传 `report` 进去
    会收到 {"missing": [(key, label, match), ...]} —— 界面必须把这个显示出来：
    静默丢掉「本地/云端」开关会让用户以为选了本地、实际跑了云端（真花钱）。

    `object_info` 是**必填**的：出图厂商那批角色要按接线动态生成，少了它就会
    静默少掉一整批角色，界面看着正常、参数却根本写不进去。这种「静默降级」
    在这个项目里已经咬过好几次了，所以宁可让它当场 TypeError。
    """
    out = {}
    for spec in ROLE_SPECS:
        m = spec.get("match") or {}
        try:
            node = doc.find(ntype=m.get("type"),
                            title_contains=m.get("title_contains"),
                            title_any=m.get("title_any"),
                            nth=m.get("nth", 0), required=True)
        except WorkflowError:
            if report is not None:
                # optional / inject：参数由 settings 旁路注入，不算缺控件危急项
                if spec.get("optional") or spec.get("inject"):
                    report.setdefault("settings_driven", []).append(
                        (spec["key"], spec.get("label") or "", dict(m),
                         spec.get("inject") or "settings"))
                else:
                    report.setdefault("missing", []).append(
                        (spec["key"], spec.get("label") or "", dict(m)))
            continue
        out[spec["key"]] = {
            "node_id": node.get("id"),
            "node_type": node.get("type"),
            "title": node.get("title") or "",
            "widget": spec["widget"],
        }
        # ⭐ 附加目标：同一个参数要同时写进**多个节点**时用。
        #    实测事故：`drama_name` 只映射到区一拆镜节点(21)，
        #    但**所有输出路径**走的是「★ 剧名」PrimitiveStringMultiline(1)
        #    —— 结果配音/字幕/成片全落到工作流里写死的「我的漫剧」目录，
        #    用户换剧名后产物找不到（而且会命中上一部剧的旧文件）。
        #    ⚠️ 附加目标**缺失不算错**（老工作流可能没有这个节点），
        #       但存在就必须写，否则又变成静默失效。
        for extra in (spec.get("also") or ()):
            try:
                n2 = doc.find(ntype=extra.get("type"),
                              title_any=extra.get("title_any"),
                              title_contains=extra.get("title_contains"),
                              nth=extra.get("nth", 0), required=True)
            except WorkflowError:
                continue
            out.setdefault("_extra", {}).setdefault(spec["key"], []).append({
                "node_id": n2.get("id"),
                "node_type": n2.get("type"),
                "title": n2.get("title") or "",
                "widget": extra.get("widget") or spec["widget"],
            })
    # 引擎选择器那几片是**按接线生成**的，不能写死在 ROLE_SPECS 里：
    # 引擎名单会变（实测出图从 1 家长到 6 家；2026-09-27 又新增了
    # 文生视频/图生视频/图像编辑三组），写死就意味着下次工作流一变，
    # 界面上又会出现「改了不生效」的静默失效。
    # ⭐ 现在按**上游输出类型**自动发现（IMAGE → 出图/图像编辑；VIDEO → 生视频），
    #   所以生成器加一家引擎，面板自动跟着变。
    eroles, _groups = engine_roles(doc, object_info, report=report)
    out.update(eroles)
    return out

# ═══════════════════════════════════════════════════════════════
# 成本护栏（P0-1）
# ---------------------------------------------------------------
# 背景：工作流里有 14 个 `partner/*` 云端节点会**真实扣费**。而
#   · `ImpactSwitch` 未选中的分支**不被 ComfyUI 校验** ⇒ 非法参数会直接进 API；
#   · 界面上「选个引擎、点一下」就花钱，**跑之前没有任何提示**。
# 这里提供两件事（都是纯函数，桌面端与自研节点包可共用）：
#   1) `billing_nodes()`  —— 从 object_info 的 category 判定哪些节点要钱
#   2) `cost_report()`    —— 提交前算出「会跑哪些计费节点 + 花费放大项」
# ═══════════════════════════════════════════════════════════════

#: 判据：`object_info[type]["category"]` 以这些前缀开头 ⇒ 走云端、要钱
BILLING_CATEGORY_PREFIXES = ("partner/",)

#: 面板/节点上「直接影响花费」的参数名 → 人话说明（会放大消耗的）
COST_DRIVERS = {
    "resolution": "分辨率档（越高越贵）",
    "size": "尺寸（越大越贵）",
    "size_preset": "尺寸预设",
    "duration": "视频时长（按秒线性计费）",
    "duration_seconds": "视频时长（按秒线性计费）",
    "n": "生成张数",
    "number_of_images": "生成张数",
    "quality": "画质档",
    "generate_audio": "额外生成音频（可能另计费）",
    "thinking_level": "思考档（更贵）",
    "thinking": "深度思考（更贵）",
    "steps": "采样步数",
}


def billing_nodes(object_info):
    """{class_type: display_name} —— 需要花钱（云端 partner/*）的节点类型。"""
    out = {}
    for ct, spec in (object_info or {}).items():
        cat = str((spec or {}).get("category") or "")
        if cat.startswith(BILLING_CATEGORY_PREFIXES):
            out[ct] = (spec or {}).get("display_name") or ct
    return out


def _field_value(node, object_info, widget):
    """从工作流节点的 widgets_values 里取某控件的当前值（尽力而为）。

    只用于「给用户看的成本摘要」，取不到就返回 None，**不追求精确** ——
    避免为了展示而引入新的定位复杂度。
    """
    wv = node.get("widgets_values")
    if not isinstance(wv, list):
        return None
    inputs = node.get("inputs") or []
    names = [i.get("name") for i in inputs if isinstance(i.get("widget"), dict)]
    if not names:
        spec = (object_info or {}).get(node.get("type")) or {}
        decl = {}
        for sec in ("required", "optional"):
            decl.update((spec.get("input") or {}).get(sec) or {})
        names = list(decl.keys())
    if widget in names:
        idx = names.index(widget)
        if idx < len(wv):
            return wv[idx]
    return None


def _link_id(val):
    """输入值若是 [node_id, slot] 连线则返回 node_id，否则 None。"""
    if isinstance(val, (list, tuple)) and len(val) == 2 \
            and isinstance(val[0], (str, int)):
        return str(val[0])
    return None


def active_inputs(node):
    """节点**真正会执行**的上游连线 id 列表（按 switch 的 lazy 语义）。

    ⭐ 这是成本护栏准确性的关键。ComfyUI 里 `ImpactSwitch` / `ComfySwitchNode`
    都是 lazy 的：只有被选中的那一路会求值，其余分支整棵子树都不执行。
    遍历上游时若对所有输入一视同仁，就会把没选中的厂商全部当成「会执行」
    —— 实测虚报 6 倍（7 家 × 9 镜）。

    两种开关的输入命名不同，必须分别处理：
      · `ImpactSwitch`：`input1..N` + `select`（1-based）
      · `ComfySwitchNode`：`on_true` / `on_false` + `switch`（bool）
    """
    ins = (node or {}).get("inputs") or {}
    ct = str((node or {}).get("class_type") or "")
    if "ImpactSwitch" in ct:
        try:
            sel = int(ins.get("select") or 1)
        except (TypeError, ValueError):
            sel = 1
        return [i for i in [_link_id(ins.get("input%d" % sel))] if i]
    if "ComfySwitchNode" in ct:
        key = "on_true" if ins.get("switch") else "on_false"
        return [i for i in [_link_id(ins.get(key))] if i]
    return [i for i in (_link_id(v) for v in ins.values()) if i]


def _switch_selected_nodes(prompt, object_info):
    """返回「被 ImpactSwitch 选中、因而**不会执行**」的节点 id 集合。

    ⭐ 这一步是成本护栏准确性的关键：工作流把 6 家出图 / 3 家文生视频等
    挂在 `ImpactSwitch` 后面，**同一时刻只有一家真正执行**（lazy 求值）。
    若不加这一步，就会对用户谎报「会执行 14 个计费节点」。

    判定方式（与 ComfyUI 的 lazy 语义一致）：
      · 找 `ImpactSwitch` 节点；
      · 它的 `select` 值（1-based）决定 `input{select}` 这一路会被执行；
      · 其余 `input{k}` 挂着的上游节点 ⇒ 标记为「不会执行」。
      · `ComfySwitchNode` 同理：`switch` 为真走 `on_true`，否则走 `on_false`。

    ⚠️ 必须**递归到整棵子树**，不能只标一跳（旧实现只做一跳，实测漏报）：
       未被选中的厂商节点本身往往不吃图，但它上游还挂着
       `KSampler / VAEDecode / LoadImage` 之类 —— 只标一跳的话，
       这些上游仍被当成「会执行」，于是把别家的计费节点也算进去。
       i2v 阶段尤其明显：未选中的 Flux/Kling 变体挂在 `ImpactSwitch` 上，
       各自还带一条自己的子链，一跳标记会漏掉一大片。

    做法：先收集所有「未被选中」的直接上游，再从这些起点沿
    `[节点id, 槽位]` 反向遍历整张图（只走 prompt 里存在的节点）。
    """
    dead = set()
    try:
        # 反向邻接表：node_id -> 它**会执行**的上游 node_id。
        # ⚠️ 必须用 active_inputs：遇到开关节点时只走被选中的那一路，
        #    否则「活」集合会顺着开关的另一路爬上去，把没选中的厂商
        #    连同它整条子链一起救活 —— 这正是虚报 6 倍的根因。
        up: dict[str, set[str]] = {}
        for nid, node in (prompt or {}).items():
            up[str(nid)] = set(active_inputs(node))

        def _selected(node):
            ins = node.get("inputs") or {}
            ct = str(node.get("class_type") or "")
            if "ImpactSwitch" in ct:
                try:
                    sel = int(ins.get("select") or 1)
                except (TypeError, ValueError):
                    return []
                return [i for i in [_link_id(ins.get("input%d" % sel))] if i]
            if "ComfySwitchNode" in ct:
                return [i for i in
                        [_link_id(ins.get("on_true" if ins.get("switch")
                                  else "on_false"))] if i]
            return []

        def _unselected(node):
            ins = node.get("inputs") or {}
            ct = str(node.get("class_type") or "")
            if "ImpactSwitch" in ct:
                try:
                    sel = int(ins.get("select") or 1)
                except (TypeError, ValueError):
                    return []
                out = []
                for k, v in ins.items():
                    m = re.fullmatch(r"input(\d+)", str(k))
                    if m and int(m.group(1)) != sel:
                        out.append(_link_id(v))
                return [i for i in out if i]
            if "ComfySwitchNode" in ct:
                return [i for i in
                        [_link_id(ins.get("on_false" if ins.get("switch")
                                  else "on_true"))] if i]
            return []

        def _walk(seeds, seen):
            stack = [s for s in seeds if s]
            while stack:
                cur = stack.pop()
                if cur in seen:
                    continue
                seen.add(cur)
                stack.extend(up.get(cur, ()))
            return seen

        dead = _walk([i for n in (prompt or {}).values()
                      for i in _unselected(n)], set())

        # ⚠️ 关键修正：**共享上游不能算 dead**。
        #    实测场景：出图厂商分支和 Kling 分支都依赖同一个
        #    `DramaStoryboardLoad / 取镜`，若它恰好挂在某条未选中的分支上，
        #    递归就会把它连同整条主干一起标死，导致「真正会跑的节点」被漏算
        #    （护栏少报比多报更危险）。
        #    做法：从**被选中**的那一路出发，算出「活」的可达集，
        #    最后只保留「不在活集里」的才算是 dead。
        live = _walk([i for n in (prompt or {}).values()
                      for i in _selected(n)], set())
        dead -= live
    except Exception:
        return set()
    return dead


def cost_report(prompt, object_info, shot_count=0, stage=None):
    """提交前的成本摘要。返回 dict，**永不抛异常**（护栏不能自己成为故障点）。

    字段：
      ok        是否成功算出
      billing   [{class_type, display_name, node_id, drivers:[...]}] 会执行的计费节点
      count     计费节点数（**只算实际会执行的**，已剔除未选中的 ImpactSwitch 分支）
      times     预计触发次数（出图/生视频按镜数放大）
      level     none / low / high  —— 给界面决定要不要强提示
      warnings  [str] 人话警告
    """
    try:
        bill = billing_nodes(object_info)
        dead = _switch_selected_nodes(prompt, object_info)
        hits = []
        for nid, node in (prompt or {}).items():
            ct = node.get("class_type")
            if ct not in bill:
                continue
            if str(nid) in dead:
                continue                       # 未被选中的引擎：不会执行，不算钱
            drivers = []
            for k, why in COST_DRIVERS.items():
                v = (node.get("inputs") or {}).get(k)
                if v is None:
                    continue
                if isinstance(v, bool):
                    if v:
                        drivers.append("%s=开" % why)
                else:
                    drivers.append("%s=%s" % (why, v))
            hits.append({"class_type": ct, "display_name": bill[ct],
                         "node_id": nid, "drivers": drivers})

        n = len(hits)
        times = max(0, int(shot_count or 0))
        # 「按镜循环」的判定：不猜类名后缀（太脆），直接用调用方给的 stage ——
        # 只有 zone2（逐镜出图）与 i2v（逐镜静转动）是按镜放大次数的。
        # compose 纯本地 ffmpeg，**不花钱** ⇒ 即使图里有计费节点也不报警
        # （那些节点在 compose 这一步根本不会被执行）。
        if stage == "compose":
            n = 0
            hits = []
        times = max(0, int(shot_count or 0))
        if stage in ("zone2", "i2v") and times:
            eff = times
            looped = True
        elif stage == "compose":
            eff = 0
            looped = False
        else:
            eff = 1
            looped = False
        level = "none"
        if n:
            has_dur = any("时长" in d for h in hits for d in h["drivers"])
            level = "high" if (looped and eff > 1) or has_dur else "low"
        warns = []
        if n:
            if stage in ("zone2", "i2v"):
                warns.append("本阶段会执行 %d 个**云端计费**节点。" % n)
            else:
                warns.append("本次涉及 %d 个**云端计费**节点（按实际跑到的阶段生效）。" % n)
        if eff > 1:
            warns.append("出图/生视频**按镜循环**，预计触发 %d 次，花费按次累计。" % eff)
        if any("生成音频" in d for h in hits for d in h["drivers"]):
            warns.append("有节点开启了「生成音频」，可能额外计费。")
        return {"ok": True, "billing": hits, "count": n, "times": eff,
                "level": level, "warnings": warns}
    except Exception as e:                     # 护栏自己绝不能成为故障点
        return {"ok": False, "billing": [], "count": 0, "times": 0,
                "level": "unknown", "warnings": ["成本估算失败（不阻断执行）：%s" % e]}


def apply_overrides(doc, prompt, roles, values, object_info=None):
    """把 {key: value} 写进 API prompt。

    返回 (applied, skipped, conflicts)。skipped 说明没写进去的原因；
    conflicts 是「两个角色写同一个节点同一个控件」的列表 —— 那种情况
    后写的会静默覆盖先写的，是实测踩过的坑（运动强度把 CFG 吞成 0.5）。

    安全阀：若控件是「下拉框 / 动态下拉框」，只接受该节点真正承认的取值。
    这能挡住两类真实事故：
      · 空字符串把工作流里的合法值冲掉（如 model="" 会让 Gemini 节点整条失效）；
      · 界面下拉项与节点选项不一致（版本不同步）。
    """
    applied, skipped, conflicts = {}, {}, []
    _targets = {}
    for key, val in (values or {}).items():
        r = roles.get(key)
        if not r:
            skipped[key] = "工作流里没有对应节点"
            continue
        nid_s = str(r["node_id"])
        node = prompt.get(nid_s)
        if node is None:
            skipped[key] = "节点被静音/绕过"
            continue
        wname = r["widget"]

        if object_info is not None:
            spec = object_info.get(node["class_type"]) or {}
            decl = {}
            for sec in ("required", "optional"):
                decl.update((spec.get("input") or {}).get(sec) or {})
            d = decl.get(wname)
            # ⚠️ 节点声明有两种形状：`[choices, opts]` 和 `[choices]`。
            #    只认前者会让「裸列表」下拉完全跳过校验 —— 实测音色
            #    `免费女频` 就是这样被写进 DramaVoiceAll、再在
            #    check_workflow 里报 bad_combo 的（写进去时没校验，
            #    检查时才发现，用户看到的是「工作流有错」而不是「音色过期」）。
            if isinstance(d, (list, tuple)) and d:
                opts = d[1] if len(d) > 1 and isinstance(d[1], dict) else {}
                choices = d[0] if isinstance(d[0], (list, tuple)) \
                    else opts.get("options")
                # 动态下拉：options 是 [{key, inputs}, ...]
                if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                    choices = [c.get("key") for c in choices]
                if isinstance(choices, list) and choices and val not in choices:
                    skipped[key] = ("取值 %r 不在该节点的选项里（可选 %d 项，如 %r）"
                                    % (val, len(choices), choices[0]))
                    continue
                if isinstance(choices, list) and choices and val == "":
                    skipped[key] = "空值会冲掉工作流里的合法取值，已忽略"
                    continue
                # 数值域：界面上给了滑块/输入框，但用户仍可能手打越界值。
                # 越界值 ComfyUI 不一定拦得住（节点自带 validate_inputs 时会跳过
                # min/max 检查），所以在这里挡掉，并把范围写进提示。
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    lo, hi = opts.get("min"), opts.get("max")
                    if lo is not None and val < lo:
                        skipped[key] = ("取值 %r 小于最小值 %r" % (val, lo))
                        continue
                    if hi is not None and val > hi:
                        skipped[key] = ("取值 %r 大于最大值 %r" % (val, hi))
                        continue

        # ⚠️ 同一个 (节点, 控件) 被两个角色写 → 后写的静默覆盖先写的。
        #    实测事故：「运动强度」和「CFG」都只按 type=KSampler 定位，
        #    写进了同一个 cfg，用户设的 7.0 被 0.5 覆盖。
        _slot = (nid_s, wname)
        _prev = _targets.get(_slot)
        if _prev is not None and _prev != key:
            conflicts.append({"node_id": r["node_id"], "widget": wname,
                              "keys": [_prev, key]})
        _targets[_slot] = key
        node["inputs"][wname] = val
        applied[key] = {"node_id": r["node_id"], "widget": wname, "value": val}

        # ⭐ 附加目标：同一个参数同时写进其它节点（见 resolve_roles 的 `also`）。
        #    ⚠️ 附加目标不参与「选项合法性」校验：它们通常是纯字符串节点
        #       （PrimitiveStringMultiline），值原样写进去即可。
        for ex in (roles.get("_extra") or {}).get(key) or ():
            ex_node = prompt.get(str(ex["node_id"]))
            if not isinstance(ex_node, dict):
                continue
            ex_node.setdefault("inputs", {})[ex["widget"]] = val
            applied.setdefault("_also", {}).setdefault(key, []).append(
                {"node_id": ex["node_id"], "widget": ex["widget"], "value": val})
    return applied, skipped, conflicts
