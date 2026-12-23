# -*- coding: utf-8 -*-
"""Patch drama_desktop app.py: t2i skip edits; fresh conn + long timeout; size clamp; better errors."""
from __future__ import print_function
import os, re, shutil, time, sys

APP = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\app.py"
assert os.path.isfile(APP), "missing " + APP

raw = open(APP, "rb").read()
nl = b"\r\n" if b"\r\n" in raw else b"\n"
text = raw.decode("utf-8")
# normalize to \n for editing
text_n = text.replace("\r\n", "\n").replace("\r", "\n")
orig = text_n

ts = time.strftime("%Y%m%d-%H%M%S")
bak = APP + ".bak-before-t2iskip-edits-" + ts
shutil.copy2(APP, bak)
print("BACKUP", bak)

# --- 1) proxy fail needles: include Remote end closed ---
old_needles = '''def _proxy_fail_should_retry_direct(exc):
    """系统代理（Clash 等）对部分 HTTPS 中转会 SSL EOF / tunnel 失败；直连往往可用。"""
    msg = str(exc or "").lower()
    needles = (
        "unexpected_eof_while_reading",
        "eof occurred in violation of protocol",
        "wrong version number",
        "ssl:",
        "certificate",
        "connection reset",
        "tunnel connection failed",
        "cannot connect to proxy",
        "timed out",
        "timeout",
        "10054",
        "10060",
    )
    return any(n in msg for n in needles)'''

new_needles = '''def _proxy_fail_should_retry_direct(exc):
    """系统代理（Clash 等）对部分 HTTPS 中转会 SSL EOF / tunnel 失败；直连往往可用。"""
    msg = str(exc or "").lower()
    needles = (
        "unexpected_eof_while_reading",
        "eof occurred in violation of protocol",
        "wrong version number",
        "ssl:",
        "certificate",
        "connection reset",
        "tunnel connection failed",
        "cannot connect to proxy",
        "timed out",
        "timeout",
        "10054",
        "10060",
        "remote end closed",
        "connection aborted",
        "without response",
        "broken pipe",
        "connection refused",
    )
    return any(n in msg for n in needles)'''

if old_needles not in text_n:
    print("FAIL: _proxy_fail_should_retry_direct block not found exact")
    sys.exit(2)
text_n = text_n.replace(old_needles, new_needles, 1)
print("OK proxy needles")

# --- 2) _http_post_json: Connection: close + optional force_direct ---
old_http = '''def _http_post_json(url, payload, key, timeout=300):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer " + key,
        "User-Agent": "drama-desktop/1.0",
    })
    with _urlopen_via_proxy_fallback(req, timeout=timeout, url=url) as r:
        return json.loads(r.read().decode("utf-8", "replace"))'''

new_http = '''def _http_post_json(url, payload, key, timeout=300, force_direct=False):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer " + key,
        "User-Agent": "drama-desktop/1.0",
        "Connection": "close",
    })
    if force_direct:
        # 编辑失败后的文生图重试：强制新建 opener、绕过系统代理，避免坏连接复用
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with direct.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    with _urlopen_via_proxy_fallback(req, timeout=timeout, url=url) as r:
        return json.loads(r.read().decode("utf-8", "replace"))'''

if old_http not in text_n:
    print("FAIL: _http_post_json block not found")
    sys.exit(3)
text_n = text_n.replace(old_http, new_http, 1)
print("OK _http_post_json")

# --- 3) size clamp helper + insert before resolve_direct_size usage path ---
# Insert after _img_size_for function
old_size_for_end = '''def _img_size_for(aspect):
    """把「9:16」这类比例换成常见的出图尺寸。

    ⚠️ 不能照搬本地出图的像素量算法：多数 OpenAI 兼容端点只接受
       固定的几档尺寸，传个 464×816 会被直接拒。
    """
    a = str(aspect or "9:16")
    return {
        "9:16": "1024x1792",
        "16:9": "1792x1024",
        "1:1": "1024x1024",
        "4:3": "1536x1024",
        "3:4": "1024x1536",
        "3:2": "1536x1024",
        "2:3": "1024x1536",
    }.get(a, "1024x1792")


def resolve_direct_size(params, shot_meta=None):'''

new_size_for_end = '''def _img_size_for(aspect):
    """把「9:16」这类比例换成常见的出图尺寸。

    ⚠️ 不能照搬本地出图的像素量算法：多数 OpenAI 兼容端点只接受
       固定的几档尺寸，传个 464×816 会被直接拒。
    """
    a = str(aspect or "9:16")
    return {
        "9:16": "1024x1792",
        "16:9": "1792x1024",
        "1:1": "1024x1024",
        "4:3": "1536x1024",
        "3:4": "1024x1536",
        "3:2": "1536x1024",
        "2:3": "1024x1536",
    }.get(a, "1024x1792")


#: gpt-image* 常见允许档（含竖屏 1024x1792）；离谱像素夹到最近档，不改模型 id
_GPT_IMAGE_SIZES = (
    "1024x1024", "1024x1536", "1536x1024",
    "1024x1792", "1792x1024", "1536x1536",
)


def _clamp_direct_size_for_model(model, size):
    """对已知 gpt-image 系模型夹住离谱 size；认不出则原样返回。"""
    m = str(model or "").strip().lower()
    sz = str(size or "").strip().lower().replace("×", "x").replace("*", "x")
    sz = re.sub(r"\\s+", "", sz)
    if not sz or "x" not in sz:
        return size
    if not (m.startswith("gpt-image") or "gpt-image" in m or "dall-e" in m):
        return size
    try:
        w, h = [int(x) for x in sz.split("x", 1)]
    except Exception:
        return size
    if w < 64 or h < 64 or w > 4096 or h > 4096 or (w * h) > (2048 * 2048):
        # 离谱：夹到面积/比例最近的允许档
        best, best_d = _GPT_IMAGE_SIZES[0], None
        ar = float(w) / float(h) if h else 1.0
        for cand in _GPT_IMAGE_SIZES:
            cw, ch = [int(x) for x in cand.split("x")]
            car = float(cw) / float(ch)
            d = abs(car - ar) * 1000 + abs(cw * ch - min(w * h, 1024 * 1792)) ** 0.5
            if best_d is None or d < best_d:
                best, best_d = cand, d
        return best
    # 已是允许档则不动；否则若接近允许档则夹
    if sz in _GPT_IMAGE_SIZES:
        return sz
    best, best_d = None, None
    ar = float(w) / float(h) if h else 1.0
    for cand in _GPT_IMAGE_SIZES:
        cw, ch = [int(x) for x in cand.split("x")]
        car = float(cw) / float(ch)
        d = abs(car - ar) + abs(cw - w) / 2000.0 + abs(ch - h) / 2000.0
        if best_d is None or d < best_d:
            best, best_d = cand, d
    # 仅当偏差较大时才夹（避免无谓改用户合法自定义）
    if best and (abs(w * h - int(best.split("x")[0]) * int(best.split("x")[1])) > 200_000
                 or abs(w - int(best.split("x")[0])) > 256
                 or abs(h - int(best.split("x")[1])) > 256):
        return best
    return sz


def _direct_img_timeout(model, size=None):
    """4k / sunburst 等大图模型给更长超时；其余默认 180s。"""
    m = str(model or "").lower()
    sz = str(size or "").lower()
    if "4k" in m or "sunburst" in m or "2048" in sz or "4096" in sz:
        return 300
    return 180


def resolve_direct_size(params, shot_meta=None):'''

if old_size_for_end not in text_n:
    print("FAIL: _img_size_for / resolve_direct_size anchor not found")
    sys.exit(4)
text_n = text_n.replace(old_size_for_end, new_size_for_end, 1)
print("OK size clamp helpers")

# --- 4) _gen_one_image: timeout + force_direct + clamp size ---
old_gen = '''def _gen_one_image(s, prompt, aspect=None, neg="", size=None):
    """调一次直连接口，返回图片字节。失败抛异常（由调用方转成用户可读的错）。

    size 优先；否则按 aspect → _img_size_for。区二 / 冒烟请改走 resolve_direct_size。
    """
    base = _norm_api_base(s.get("img_api_base"))
    key = str(s.get("img_api_key") or "").strip()
    model = str(s.get("img_api_model") or "").strip()
    url = base + "/images/generations"
    if size:
        size = str(size).strip()
    else:
        size = _img_size_for(aspect)

    # ⚠️ 字段要**最小集**：中转站对未知字段的处理不一致，有的直接 400。
    #    n / size / response_format 是 OpenAI 兼容里最通用的一组。
    payload = {"model": model, "prompt": prompt, "n": 1, "size": size}
    try:
        resp = _http_post_json(url, payload, key)
    except urllib.error.HTTPError as e:
        raw = ""
        try:
            raw = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        # 有些端点不认 size（如只支持固定尺寸），去掉再试一次
        if e.code == 400 and "size" in raw.lower() and "not supported" not in raw.lower():
            payload.pop("size", None)
            resp = _http_post_json(url, payload, key)
        else:
            raise RuntimeError(_explain_img_http(e.code, raw, model))

    refs = _extract_image_refs(resp)
    if not refs:
        raise RuntimeError("出图接口没有返回图片：%s"
                           % json.dumps(resp, ensure_ascii=False)[:300])

    kind, val = refs[0]
    if kind == "b64":
        import base64
        try:
            return base64.b64decode(val)
        except Exception as e:
            raise RuntimeError("返回的 base64 解不开：%s" % e)
    return _fetch_bytes(val, key)'''

new_gen = '''def _gen_one_image(s, prompt, aspect=None, neg="", size=None, timeout=None, force_direct=False):
    """调一次直连接口，返回图片字节。失败抛异常（由调用方转成用户可读的错）。

    size 优先；否则按 aspect → _img_size_for。区二 / 冒烟请改走 resolve_direct_size。
    force_direct：编辑失败后的文生图重试用，强制新连接且绕过代理。
    """
    base = _norm_api_base(s.get("img_api_base"))
    key = str(s.get("img_api_key") or "").strip()
    model = str(s.get("img_api_model") or "").strip()
    url = base + "/images/generations"
    if size:
        size = str(size).strip()
    else:
        size = _img_size_for(aspect)
    size = _clamp_direct_size_for_model(model, size)
    to = int(timeout) if timeout else _direct_img_timeout(model, size)

    # ⚠️ 字段要**最小集**：中转站对未知字段的处理不一致，有的直接 400。
    #    n / size / response_format 是 OpenAI 兼容里最通用的一组。
    payload = {"model": model, "prompt": prompt, "n": 1, "size": size}
    try:
        resp = _http_post_json(url, payload, key, timeout=to, force_direct=force_direct)
    except urllib.error.HTTPError as e:
        raw = ""
        try:
            raw = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        # 有些端点不认 size（如只支持固定尺寸），去掉再试一次
        if e.code == 400 and "size" in raw.lower() and "not supported" not in raw.lower():
            payload.pop("size", None)
            resp = _http_post_json(url, payload, key, timeout=to, force_direct=force_direct)
        else:
            raise RuntimeError(_explain_img_http(e.code, raw, model))

    refs = _extract_image_refs(resp)
    if not refs:
        raise RuntimeError("出图接口没有返回图片：%s"
                           % json.dumps(resp, ensure_ascii=False)[:300])

    kind, val = refs[0]
    if kind == "b64":
        import base64
        try:
            return base64.b64decode(val)
        except Exception as e:
            raise RuntimeError("返回的 base64 解不开：%s" % e)
    return _fetch_bytes(val, key)'''

if old_gen not in text_n:
    print("FAIL: _gen_one_image block not found")
    sys.exit(5)
text_n = text_n.replace(old_gen, new_gen, 1)
print("OK _gen_one_image")

# --- 5) multipart: Connection close ---
old_mp_hdr = '''    req = urllib.request.Request(url, data=b"".join(body), headers={
        "Content-Type": "multipart/form-data; boundary=%s" % boundary,
        "Authorization": "Bearer " + key,
        "User-Agent": "drama-desktop/1.0",
    })
    with _urlopen_via_proxy_fallback(req, timeout=timeout, url=url) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _gen_one_image_edit(s, prompt, image_path, size=None, aspect=None):'''

new_mp_hdr = '''    req = urllib.request.Request(url, data=b"".join(body), headers={
        "Content-Type": "multipart/form-data; boundary=%s" % boundary,
        "Authorization": "Bearer " + key,
        "User-Agent": "drama-desktop/1.0",
        "Connection": "close",
    })
    with _urlopen_via_proxy_fallback(req, timeout=timeout, url=url) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _gen_one_image_edit(s, prompt, image_path, size=None, aspect=None):'''

if old_mp_hdr not in text_n:
    print("FAIL: multipart header block not found")
    sys.exit(6)
text_n = text_n.replace(old_mp_hdr, new_mp_hdr, 1)
print("OK multipart Connection:close")

# --- 6) _gen_one_image_edit: clamp size + timeout ---
old_edit_size = '''    if not size:
        size = _img_size_for(aspect)
    url = base + "/images/edits"
    fields = {"model": model, "prompt": prompt, "n": "1"}
    if size:
        fields["size"] = str(size)
    try:
        resp = _http_post_multipart(
            url, fields,
            [("image", name, ctype, raw_img)],
            key,
        )'''

new_edit_size = '''    if not size:
        size = _img_size_for(aspect)
    size = _clamp_direct_size_for_model(model, size)
    edit_to = _direct_img_timeout(model, size)
    url = base + "/images/edits"
    fields = {"model": model, "prompt": prompt, "n": "1"}
    if size:
        fields["size"] = str(size)
    try:
        resp = _http_post_multipart(
            url, fields,
            [("image", name, ctype, raw_img)],
            key,
            timeout=edit_to,
        )'''

if old_edit_size not in text_n:
    print("FAIL: edit size block not found")
    sys.exit(7)
text_n = text_n.replace(old_edit_size, new_edit_size, 1)
print("OK _gen_one_image_edit timeout/clamp")

# Also second multipart call in edit (size retry) — leave default timeout=300 which is fine

# --- 7) Rewrite _run_zone2_direct edits decision ---
old_zone = '''    with self.lock:
        self.pipeline_log.append({
            "level": "info",
            "text": "直连出图 model=%s size=%s refs=%d gen_mode=%s aspect=%s"
                    % (model or "?", size, nref, gen_mode, aspect),
        })

    use_edits = (gen_mode == "i2i") or (nref > 0 and gen_mode in ("i2i", "t2i"))
    # i2i 必须 edits；t2i 且有参考时优先 edits（失败可回落 generations）
    if gen_mode == "i2i" and nref <= 0:
        raise WorkflowError(
            "第 %s 镜是图生图(i2i)，但还没有定妆照/场景参考。\\n"
            "→ 先在分镜卡挂参考，或点自动绑定；直连不会静默改成文生图。"
            % shot)

    try:
        if gen_mode == "i2i":
            raw = _gen_one_image_edit(params, prompt, ref_paths[0], size=size, aspect=aspect)
        elif nref > 0 and use_edits:
            try:
                raw = _gen_one_image_edit(params, prompt, ref_paths[0], size=size, aspect=aspect)
            except Exception as e_edit:
                # t2i + 有参考：中转拒 edits 时回落文生，并打 warn
                with self.lock:
                    self.pipeline_log.append({
                        "level": "warn",
                        "text": "直连 edits 不可用，回落文生图（参考未注入）：%s"
                                % str(e_edit).splitlines()[0][:160],
                    })
                raw = _gen_one_image(params, prompt, aspect=aspect, size=size)
        else:
            raw = _gen_one_image(params, prompt, aspect=aspect, size=size)
    except Exception as e:
        raise WorkflowError(
            "直连出图失败（第 %s 镜）：%s\\n"
            "→ 到「生图生视频」页点「测试连通」确认接口可用；"
            "或关掉直连、改用 ComfyUI 云端引擎。" % (shot, e))'''

new_zone = '''    size = _clamp_direct_size_for_model(model, size)
    with self.lock:
        self.pipeline_log.append({
            "level": "info",
            "text": "直连出图 model=%s size=%s refs=%d gen_mode=%s aspect=%s"
                    % (model or "?", size, nref, gen_mode, aspect),
        })

    # 仅 i2i / 显式 edit 才打 /images/edits。t2i 即使绑了参考也走文生图
    # （直连 t2i 不注入参考；避免 edits 先挂掉把 generations 连接也拖死）。
    want_edits = gen_mode in ("i2i", "edit", "edits")
    edits_skipped = False
    if want_edits and nref <= 0:
        raise WorkflowError(
            "第 %s 镜是图生图(i2i)，但还没有定妆照/场景参考。\\n"
            "→ 先在分镜卡挂参考，或点自动绑定；直连不会静默改成文生图。"
            % shot)
    if (not want_edits) and nref > 0:
        edits_skipped = True
        with self.lock:
            self.pipeline_log.append({
                "level": "warn",
                "text": ("直连 t2i 不注入参考（refs=%d 已绑定但跳过 /images/edits，"
                         "仅用提示词走 /images/generations；要参考请改 gen_mode=i2i）"
                         % nref),
            })

    try:
        if want_edits:
            try:
                raw = _gen_one_image_edit(
                    params, prompt, ref_paths[0], size=size, aspect=aspect)
            except Exception as e_edit:
                # i2i 失败后仍可尝试文生图兜底（新鲜连接 + 长超时）
                with self.lock:
                    self.pipeline_log.append({
                        "level": "warn",
                        "text": "直连 edits 失败，回落文生图（参考未注入，force_direct）：%s"
                                % str(e_edit).splitlines()[0][:160],
                    })
                edits_skipped = True
                raw = _gen_one_image(
                    params, prompt, aspect=aspect, size=size,
                    timeout=_direct_img_timeout(model, size),
                    force_direct=True,
                )
        else:
            raw = _gen_one_image(
                params, prompt, aspect=aspect, size=size,
                timeout=_direct_img_timeout(model, size),
            )
    except Exception as e:
        raise WorkflowError(
            "直连出图失败（第 %s 镜）：model=%s size=%s gen_mode=%s edits_skipped=%s\\n"
            "原因：%s\\n"
            "→ 到「生图生视频」页点「测试连通」确认接口可用；"
            "或关掉直连、改用 ComfyUI 云端引擎。"
            % (shot, model or "?", size, gen_mode, edits_skipped, e))'''

if old_zone not in text_n:
    print("FAIL: _run_zone2_direct decision block not found")
    # dump nearby for debug
    idx = text_n.find("use_edits = (gen_mode == \"i2i\")")
    print("idx use_edits", idx)
    if idx >= 0:
        print(repr(text_n[idx-200:idx+800]))
    sys.exit(8)
text_n = text_n.replace(old_zone, new_zone, 1)
print("OK _run_zone2_direct")

# Also update docstring of _run_zone2_direct
old_doc = '''    Phase A/B/C：共用 resolve_direct_size；i2i / 有参考走 /images/edits；
    镜级 meta 可覆盖 aspect/size/model。'''
new_doc = '''    Phase A/B/C：共用 resolve_direct_size；仅 i2i/edit 走 /images/edits；
    t2i 即使有参考也只走 /images/generations（参考不注入）；镜级 meta 可覆盖。'''
if old_doc in text_n:
    text_n = text_n.replace(old_doc, new_doc, 1)
    print("OK docstring")
else:
    print("WARN docstring not found (non-fatal)")

if text_n == orig:
    print("FAIL: no changes applied")
    sys.exit(9)

out = text_n.replace("\n", "\r\n" if nl == b"\r\n" else "\n")
open(APP, "wb").write(out.encode("utf-8"))
print("WROTE", APP, "bytes", os.path.getsize(APP), "crlf", nl == b"\r\n")
print("DONE")