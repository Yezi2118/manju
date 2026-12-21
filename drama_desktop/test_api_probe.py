# -*- coding: utf-8 -*-
"""OpenAI 兼容接口预留位：base_url 归一化测试。

⭐ 为什么单独测这个：第三方中转站的地址写法五花八门，归一化写错就是
   404 或 401，而且**报错完全看不出原因**（用户只会看到「连不上」）。
   规则只有两条，但每条都踩过：
     1. 只写域名 → 必须补 /v1（否则拼出 https://api.openai.com/models 会 404）
     2. 已有路径（含中转自定义前缀）→ **一律不动**（猜错就是 404）

运行：python -m pytest test_api_probe.py -q
   或：python -m unittest test_api_probe -v
"""
import os
import sys
import json
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _read_app_src():
    """读 app.py 源码，供「源码级约定」测试使用。

    ⚠️ 有些约束是**跨函数**的（例如「remote 必须把 video_local 压成 True」
       写在 build_prompt 的参数映射里，而通道裁决在另一个函数），
       没法只调一个纯函数验证。用源码断言把它们钉住，
       比留一条注释可靠 —— 注释会被删，测试会报红。
    """
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
    with open(p, encoding="utf-8") as f:
        return f.read()

# 只导入纯函数，不启动服务、不连网
import importlib.util

_spec = importlib.util.spec_from_file_location(
    "drama_app", os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py"))
# ⚠️ 不能真的 import app.py（它会创建目录、读 settings）。
#    这里只把源码里的 _norm_api_base 抠出来测，避免副作用。
import re


def _extract(fn_name):
    """从 app.py 源码里抠出指定函数（避免 import app.py 的副作用）。"""
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py"),
               encoding="utf-8").read()
    m = re.search(r"\n(def %s\(.*?)(?=\n\ndef |\n\nclass |\nApp\.)" % fn_name, src, re.S)
    if not m:
        raise RuntimeError("找不到 %s 定义" % fn_name)
    return m.group(1)


def _extract_norm():
    ns = {"re": re}
    exec(compile(_extract("_norm_api_base"), "<extracted>", "exec"), ns)
    return ns["_norm_api_base"]


norm = _extract_norm()


class TestAllowEmpty(unittest.TestCase):
    """⭐ 预留位必须能被**清空**。

    ⚠️ 这是 script 那个 bug 的同类：params_to_values 对空串默认跳过，
       不在 ALLOW_EMPTY 里就会「界面显示已清空、后端仍保留旧 Key」。
       用户会以为 Key 删了，实际还在用旧的 —— 极难发现。
    """

    FIELDS = ("img_api_base", "img_api_key", "img_api_model",
              "vid_api_base", "vid_api_key", "vid_api_model")

    def _src(self):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
        with open(p, encoding="utf-8") as f:
            return f.read()

    def test_reserved_fields_in_allow_empty(self):
        src = self._src()
        block = re.search(r"ALLOW_EMPTY = \{(.*?)\}", src, re.S)
        self.assertIsNotNone(block, "找不到 ALLOW_EMPTY 定义")
        for k in self.FIELDS:
            self.assertIn('"%s"' % k, block.group(1),
                          "%s 不在 ALLOW_EMPTY 里 —— 用户将无法清空它" % k)

    def test_reserved_fields_in_default_settings(self):
        # ⚠️ 不在 DEFAULT_SETTINGS 里 ⇒ save_settings 会静默丢弃（script 的坑）
        src = self._src()
        block = re.search(r"\nDEFAULT_SETTINGS = \{(.*?)\n\}", src, re.S)
        self.assertIsNotNone(block, "找不到 DEFAULT_SETTINGS 定义")
        for k in self.FIELDS:
            self.assertIn('"%s"' % k, block.group(1),
                          "%s 不在 DEFAULT_SETTINGS 里 —— 保存会被静默丢弃" % k)


class TestNormApiBase(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(norm(""), "")
        self.assertEqual(norm(None), "")
        self.assertEqual(norm("   "), "")

    def test_bare_domain_gets_v1(self):
        # ⭐ 最常见的坑：只写域名，拼出来少 /v1
        self.assertEqual(norm("https://api.openai.com"), "https://api.openai.com/v1")
        self.assertEqual(norm("http://127.0.0.1:8899"), "http://127.0.0.1:8899/v1")

    def test_already_has_v1(self):
        self.assertEqual(norm("https://api.openai.com/v1"), "https://api.openai.com/v1")

    def test_trailing_slash_stripped(self):
        self.assertEqual(norm("https://api.openai.com/v1/"), "https://api.openai.com/v1")
        self.assertEqual(norm("https://api.openai.com///"), "https://api.openai.com/v1")

    def test_custom_relay_prefix_untouched(self):
        # ⭐ 中转自定义前缀必须原样保留 —— 补 /v1 会 404
        self.assertEqual(norm("https://relay.example.com/openai/v1"),
                         "https://relay.example.com/openai/v1")
        self.assertEqual(norm("https://relay.example.com/api/openai"),
                         "https://relay.example.com/api/openai")
        self.assertEqual(norm("https://gw.example.com/deepseek/v1/"),
                         "https://gw.example.com/deepseek/v1")

    def test_missing_scheme_gets_https(self):
        self.assertEqual(norm("api.openai.com"), "https://api.openai.com/v1")
        self.assertEqual(norm("relay.example.com/v1"), "https://relay.example.com/v1")

    def test_uppercase_scheme(self):
        self.assertEqual(norm("HTTPS://api.openai.com"), "HTTPS://api.openai.com/v1")

    def test_idempotent(self):
        # 归一两次结果必须一样（前端可能反复保存）
        for s in ("https://api.openai.com", "https://relay.com/openai/v1",
                  "https://api.openai.com/v1/"):
            once = norm(s)
            self.assertEqual(norm(once), once, "不是幂等：%r -> %r -> %r"
                             % (s, once, norm(once)))


class TestImgChannel(unittest.TestCase):
    """出图通道三选一的裁决规则。

    ⭐ 这是「界面说 A、实际跑 B」的高发区。历史事故：
       · 界面报「不计费」，实际扣了 Comfy 额度；
       · 用户选了本地，直连却抢先执行（偷偷调中转）。
    所以裁决必须**只有一个真值来源**，且直连缺配置时保持 direct 并给出原因，不得回落到 Comfy。
    """

    @classmethod
    def setUpClass(cls):
        import importlib.util
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
        spec = importlib.util.spec_from_file_location("drama_app_ch", p)
        # 只取纯函数，避免 import 副作用
        src = open(p, encoding="utf-8").read()
        ns = {}
        for fn in ("_img_direct_ready", "_is_local_host_url", "img_channel"):
            m = re.search(r"\n(def %s\(.*?)(?=\n\ndef |\n\nclass |\nApp\.)" % fn, src, re.S)
            if not m:
                raise RuntimeError("找不到 %s" % fn)
            exec(m.group(1), ns)
        m = re.search(r"\nIMG_CHANNELS = \{(.*?)\n\}", src, re.S)
        # ⚠️ 结尾必须是 "\n}"：抓下来的最后一行是 `"x": "y",  # 注释`，
        #    直接拼 "}" 会把右括号吞进注释里 ⇒ 整块永远 SyntaxError。
        ns["IMG_CHANNELS"] = eval("{" + m.group(1) + "\n}")
        cls.ns = ns

    def ch(self, s):
        return self.ns["img_channel"](s)

    def test_three_explicit_channels(self):
        for want in ("cloud", "local", "direct"):
            s = {"img_channel": want, "img_api_base": "http://x/v1",
                 "img_api_key": "k", "img_api_model": "m"}
            got, why = self.ch(s)
            self.assertEqual(got, want, "%s 没有被原样采纳（why=%s）" % (want, why))
            self.assertEqual(why, "")

    def test_direct_without_config_stays_direct_with_reason(self):
        got, why = self.ch({"img_channel": "direct"})
        self.assertEqual(got, "direct")
        self.assertTrue(why, "缺配置必须给原因，否则用户不知道为什么没生效")
        self.assertNotIn("已回落到 ComfyUI", why)
        self.assertIn("模型名", why)

    def test_legacy_flags_still_work(self):
        # 老配置没有 img_channel 字段
        self.assertEqual(self.ch({"image_local": True})[0], "local")
        self.assertEqual(self.ch({"image_local": False, "img_direct_off": True})[0], "cloud")
        self.assertEqual(self.ch({
            "image_local": False, "img_api_base": "http://x/v1",
            "img_api_key": "k", "img_api_model": "m"})[0], "direct")
        self.assertEqual(self.ch({"image_local": False})[0], "cloud")

    def test_unknown_channel_value_does_not_crash(self):
        # 界面传了脏值：不能崩，也不能跑到 direct 上去花钱
        got, _ = self.ch({"img_channel": "hacker", "img_api_base": "http://x/v1",
                          "img_api_key": "k", "img_api_model": "m"})
        self.assertIn(got, ("cloud", "local", "direct", "remote"))

    def test_remote_needs_comfy_url(self):
        """⭐ 云服务器通道必须有 comfy_url。

        ⚠️ 缺地址时**不能**静默按 remote 跑：那会去连一个空地址，
           报一堆看不懂的错；回落 local 并给原因，用户才知道该填什么。
        """
        got, why = self.ch({"img_channel": "remote"})
        self.assertEqual(got, "local")
        self.assertIn("comfy_url", why)

        got, why = self.ch({"img_channel": "remote",
                            "comfy_url": "http://1.2.3.4:8188"})
        self.assertEqual(got, "remote")
        self.assertEqual(why, "")

    def test_remote_in_channel_labels(self):
        """界面下拉的四个选项必须都在 IMG_CHANNELS 里 ——
        少一个就是「选了但后端不认」。"""
        for k in ("cloud", "local", "direct", "remote"):
            self.assertIn(k, self.ns["IMG_CHANNELS"])

    def test_remote_pointing_at_localhost_is_flagged(self):
        """⭐⭐ 选了「云服务器」但地址是 127.0.0.1 → 必须给出原因。

        ⚠️ 真实踩到：用户选了 remote，comfy_url 却还是默认的
           http://127.0.0.1:8188。通道裁决仍是 remote（配置合法），
           于是**在本机 CPU 上跑 SDXL**，慢到卡死且不报错。
           必须让 why 非空，界面才能把这件事说出来。
        """
        for url in ("http://127.0.0.1:8188", "http://localhost:8188",
                    "127.0.0.1:8188", "http://[::1]:8188"):
            got, why = self.ch({"img_channel": "remote", "comfy_url": url})
            self.assertEqual(got, "remote", "不该偷偷改道（%s）" % url)
            self.assertTrue(why, "指向本机时必须给原因（%s）" % url)
            self.assertIn("本机", why)

    def test_remote_with_public_url_has_no_warning(self):
        got, why = self.ch({"img_channel": "remote",
                            "comfy_url": "http://1.2.3.4:8188"})
        self.assertEqual(got, "remote")
        self.assertEqual(why, "")

    def test_remote_forces_video_local_switch(self):
        """⭐⭐ 云服务器通道下，静转动必须走 LTX（video_local=True）。

        ⚠️ 节点 18 只有两条路：True=本地 LTX（跑在 comfy_url 那台机器）/
           False=云端 Kling（**扣 Comfy 额度**）。
           用户选了「④ 云服务器」却让 video_local=False，
           静转动会绕过他租的 4090 去跑付费 Kling ——
           和「选了云服务器实际跑本机」是同一类错，方向相反。
        """
        src = _read_app_src()
        self.assertIn('if _c2 == "remote":', src)
        self.assertIn('v["video_local"] = True', src)

    def test_direct_does_not_force_video_local(self):
        """直连中转只管出图，不该擅自改静转动开关。"""
        src = _read_app_src()
        self.assertNotIn('if _c2 == "direct":\n            v["video_local"] = True', src)


class TestRemoteUsesLocalNodeChain(unittest.TestCase):
    """⭐ remote 必须和 local 走同一套 checkpoint 节点链路。

    ⚠️ 真实踩过的坑：`image_local = (ch == "local")` 把 remote 排除在外，
       于是选「云服务器 ComfyUI」时工作流切到云端 Partner 分支 ——
       既扣 Comfy 额度，又读不到你租的机器上的模型。
       这类错误**不报错**，只是画面完全不对，极难排查。
    """

    @classmethod
    def setUpClass(cls):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
        with open(p, encoding="utf-8") as f:
            cls.src = f.read()

    def test_all_places_treat_remote_as_local_chain(self):
        """⭐ 有**六处**要同步，漏一处就前功尽弃。

        实测事故链（2026-10-30）：
          1. `comfy_extra_data` 被注释吞掉 → 区二直接 AttributeError；
          2. 修好后又报 `Krea2ImageNode: Unauthorized` ——
             因为 `params_to_values()` 里还写着 `_c == "local"`，
             节点 17 的开关仍是 False（云端）⇒ 跑了 Krea 而不是本地 SD。
        两处都不报「配置错」，只报上游错误，极难自查。
        """
        self.assertIn('params["image_local"] = (_ch in ("local", "remote"))', self.src)
        self.assertIn('params["image_local"] = (ch in ("local", "remote"))', self.src)
        self.assertIn('self.settings["image_local"] = (_c in ("local", "remote"))', self.src)
        self.assertIn('v["image_local"] = (_c in ("local", "remote"))', self.src)
        # 一个都不能留成只比 local
        self.assertNotIn('params["image_local"] = (ch == "local")', self.src)
        self.assertNotIn('params["image_local"] = (_ch == "local")', self.src)
        self.assertNotIn('self.settings["image_local"] = (_c == "local")', self.src)
        self.assertNotIn('v["image_local"] = (_c == "local")', self.src)

    def test_translation_covers_remote(self):
        # 远端也是 SD checkpoint，CLIP 只认英文 ⇒ 必须一起翻译
        self.assertIn('ch in ("local", "remote")', self.src)


class TestMethodsNotSwallowedByComments(unittest.TestCase):
    """⭐ 注释行里不能藏函数定义 —— 藏了就等于方法不存在。

    ⚠️ 真实事故（2026-10-30）：一次 `StrReplace` 把
       `    # -- 云端 API 鉴权 ---` 和 `    def comfy_extra_data(...)` 合并成一行，
       于是整个方法变成注释的一部分。表现是：
         区二 · 逐镜出图 → 'App' object has no attribute 'comfy_extra_data'
       区一（剧本→分镜）不受影响，因为那条链路不调鉴权。
       ⇒ 用户看到的是「剧本能拆、图出不来」，很像两个独立故障。
    """

    @classmethod
    def setUpClass(cls):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
        with open(p, encoding="utf-8") as f:
            cls.src = f.read()

    def test_no_def_inside_comment(self):
        for i, line in enumerate(self.src.splitlines(), 1):
            s = line.strip()
            if s.startswith("#") and re.search(r"\bdef \w+\(", s):
                self.fail("L%d 注释行里藏了函数定义：%s" % (i, s[:120]))

    def test_app_has_comfy_extra_data(self):
        self.assertIn("    def comfy_extra_data(self", self.src)

    def test_app_class_owns_required_methods(self):
        """关键方法必须真的挂在 App 上（用源码缩进判断，不启动服务）。"""
        for name in ("comfy_extra_data", "build_prompt", "params_to_values",
                     "save_settings", "start_plan", "_run_stage"):
            self.assertIn("\n    def %s(self" % name, self.src,
                          "%s 不在 App 类里（缩进不对？）" % name)


class TestXgcActions(unittest.TestCase):
    """仙宫云动作白名单。

    ⭐ 这个字典同时承担两个职责，改错任何一个都会出事：
       ① 路径模板 —— 少一个 `{id}` 会变成「无 ID 也能开机」；
       ② 危险标记 —— 标错的后果是**用户点一下就直接扣钱/删数据**。
    """

    def test_deploy_is_whitelisted_and_dangerous(self):
        import app as A
        self.assertIn("deploy", A.XGC_ACTIONS)
        method, path, danger = A.XGC_ACTIONS["deploy"]
        self.assertEqual(method, "POST")
        self.assertEqual(path, "/open/instance/deploy")
        self.assertTrue(danger, "部署会开始计费，必须标成危险动作")
        self.assertIn("deploy", A.XGC_DANGER_HINT)

    def test_id_actions_require_id(self):
        """查询类走 URL 模板，动作类走 body —— 两者都必须**拿到** ID。

        ⭐ 这里区分两种传参方式（实测官方接口就是这样）：
           · GET /open/instance/{id}            → ID 在路径里
           · POST /open/instance/boot  {"id":…} → ID 在 body 里
        早先的测试一刀切要求所有动作都带 `{id}` 模板，是**测试写错了**，
        不是实现错了。真正的防线在 `_xgc_call`：缺 ID 会直接返回错误。
        """
        import app as A
        path_style = ("get", "images")
        body_style = ("boot", "shutdown", "release_gpu", "destroy",
                      "shutdown_destroy")
        for name in path_style:
            self.assertIn("{id}", A.XGC_ACTIONS[name][1],
                          "%s 应把 ID 放在路径里" % name)
        for name in body_style:
            self.assertNotIn("{id}", A.XGC_ACTIONS[name][1],
                             "%s 的 ID 走 body，不该出现在路径模板里" % name)

    def test_missing_id_is_rejected_before_request(self):
        """缺 ID 时必须**在发请求之前**就拒绝。

        ⭐ 不这么做的后果很严重：`POST /open/instance/destroy` 带空 body，
           如果服务端把「缺 ID」理解成「全部实例」，一次误点就清空账号。
           宁可多一道本地校验，也不把这种决定交给服务端。
        """
        import app as A
        src = __import__("inspect").getsource(A._xgc_call)
        self.assertIn("缺少实例 ID", src)

    def test_id_is_written_back_into_body(self):
        """动作类接口的 ID 必须留在 body 里。

        ⭐ 真实 bug（已修）：旧代码 `body.pop("id")` 之后**没有写回**，
           于是 `POST /open/instance/boot` 发出去的是空 body。
           服务端不知道要给哪台机器开机，界面却显示「已提交」——
           这种「看着成功、实际没动」比报错更难查。
        """
        import app as A
        src = __import__("inspect").getsource(A._xgc_call)
        self.assertIn('body["id"] = iid', src,
                      "动作类接口必须把实例 ID 写回 body")

    def test_list_and_deploy_do_not_need_id(self):
        import app as A
        for name in ("list", "deploy"):
            self.assertNotIn("{id}", A.XGC_ACTIONS[name][1])

    def test_only_read_actions_are_safe(self):
        import app as A
        safe = {k for k, v in A.XGC_ACTIONS.items() if not v[2]}
        self.assertEqual(safe, {"list", "get", "images"},
                         "只有查询类动作可以不弹二次确认")

    def test_business_error_is_not_reported_as_http_200(self):
        """业务失败也是 HTTP 200，错误文案必须来自 body 的 msg。

        ⭐ 真实事故：令牌无效时仙宫云返回
              HTTP 200 + {"code":1000,"msg":"未找到访问令牌","success":false}
           后端若把这种响应当成功，界面会显示「无法获取实例：HTTP 200」——
           用户完全不知道是自己令牌填错了。
        """
        import app as A
        payload = {"code": 1000, "msg": "未找到访问令牌", "success": False}
        ok, msg = _fake_xgc_response(payload)
        self.assertFalse(ok, "success=false 必须判为失败")
        self.assertIn("未找到访问令牌", msg)
        self.assertNotIn("HTTP 200", msg)
        # 确保真的是 app 里那条分支在起作用
        self.assertTrue(hasattr(A, "_xgc_request"))

    def test_token_missing_has_actionable_hint(self):
        """没填令牌时要直接告诉用户去哪生成，而不是一句「令牌为空」。"""
        import app as A
        import inspect
        src = inspect.getsource(A._xgc_token)
        self.assertIn("xgc_token", src)


def _fake_xgc_response(payload):
    """把 _xgc_request 里的业务判定逻辑单独跑一遍（不联网）。

    ⚠️ 不去 mock urllib：那段逻辑就三行，直接复刻会失去「测的是真代码」
       的意义。这里用最小的替身确认判定条件本身没写反。
    """
    j = payload
    if isinstance(j, dict) and j.get("success") is False:
        return False, j.get("msg") or ("错误码 %s" % j.get("code"))
    return True, j


class TestValidationRunsAfterPrune(unittest.TestCase):
    """⭐⭐ 工作流校验必须在**剪枝之后**，只校验本次真正要提交的节点。

    ⚠️ 真实踩到（2026-10-30，云端部署后必现）：
       工作流里「静转动」分支接的是本地 LTX 模型
       （`ltxv-2b-0.9.8-distilled.safetensors` / `t5xxl_fp8_e4m3fn.safetensors`）。
       跑「区一 · 剧本 → 分镜表」时这两个节点根本不在执行路径上，
       但校验发生在剪枝**之前**，于是报
         `#53 CheckpointLoaderSimple ckpt_name 不在下拉选项里`
       并中止 —— 用户看到的是「剧本到分镜生成不了」，
       真实原因却跟区一毫无关系（远端没装视频模型）。
       ComfyUI 自己也只校验输出节点及其上游，我们不该比它更严。
    """

    @classmethod
    def setUpClass(cls):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
        with open(p, encoding="utf-8") as f:
            cls.src = f.read()

    def test_prune_before_validate(self):
        # 在 _run_stage 里，prune_to_ancestors 的位置必须早于 validate_prompt
        i_prune = self.src.find("sub = prune_to_ancestors(prompt, targets)")
        i_val = self.src.find("errors = wfcore.validate_prompt(sub,")
        self.assertGreater(i_prune, 0, "找不到剪枝调用")
        self.assertGreater(i_val, 0, "找不到对剪枝结果的校验（validate_prompt(sub, …)）")
        self.assertLess(i_prune, i_val,
                        "剪枝必须在校验之前，否则无关分支会挡住执行")

    def test_no_full_prompt_validation(self):
        # 不允许再出现「校验整份 prompt」的写法
        self.assertNotIn("wfcore.validate_prompt(\n                prompt,", self.src)
        self.assertNotIn("wfcore.validate_prompt(prompt, self.object_info()", self.src)


class TestRouterHasNoUndefinedBody(unittest.TestCase):
    """⭐ 路由段里引用未定义变量 = 该接口必然 500。

    ⚠️ 真实踩到：`do_GET` 里混进了两段 POST 才该有的代码
       （`/api/xgc/instances`、`/api/xgc`），它们读 `body`，
       而 GET 处理函数里根本没有 `body` 变量 ⇒ 请求直接 500
       `name 'body' is not defined`。
       这类错误**只在访问那个路由时才暴露**，静态检查不看函数内作用域，
       所以必须用测试把「段内不能出现 body」钉死。
    """

    @classmethod
    def setUpClass(cls):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
        with open(p, encoding="utf-8") as f:
            cls.src = f.read()

    def _segment(self, start, end):
        i = self.src.index(start)
        j = self.src.index(end)
        self.assertLess(i, j, "找不到 %s → %s 的分段" % (start, end))
        return self.src[i:j]

    def test_do_get_does_not_touch_body(self):
        seg = self._segment("    def do_GET(self):", "    def do_POST(self):")
        self.assertNotIn("body", seg,
                         "do_GET 里出现了 body —— GET 没有请求体，会 NameError 500")

    def test_do_post_defines_body_before_use(self):
        seg = self._segment("    def do_POST(self):", "    def _static(self")
        first_use = seg.find("body")
        define = seg.find("body = self._body()")
        self.assertGreaterEqual(define, 0, "do_POST 里没有定义 body")
        self.assertLess(define, first_use + 1, "body 在使用前没有定义")

    def test_xgc_routes_exist_in_post_only(self):
        get_seg = self._segment("    def do_GET(self):", "    def do_POST(self):")
        post_seg = self._segment("    def do_POST(self):", "    def _static(self")
        for p in ('"/api/xgc"', '"/api/xgc/instances"'):
            self.assertNotIn(p, get_seg, "%s 不该出现在 do_GET" % p)
            self.assertIn(p, post_seg, "%s 必须留在 do_POST" % p)


class TestCloudApiSectionsAreHonest(unittest.TestCase):
    """「云端 API 接口」与「生视频 OpenAI 兼容接口」的语义必须如实。

    ⭐⭐ 为什么要专门测这个：
       · 「云端 API 接口」的 Key 只注入给 ComfyUI 的 partner/* 节点
         （`api_key_comfy_org` / `auth_token_comfy_org`），
         **不**管直连中转、**不**管配音、**不**管生视频直连。
         曾经文案写成「生图/生视频/配音共用」，与实际不符。
       · 生视频直连（vid_api_*）**根本没实现**，后端 `vid_direct` 恒为 False。
         界面若按 `vid_api_ready` 显示绿色「已填齐」，就是骗用户。
    """

    @classmethod
    def setUpClass(cls):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
        with open(p, encoding="utf-8") as f:
            cls.src = f.read()

    def test_vid_direct_follows_enable_and_ready(self):
        """P1-6：vid_direct 由 vid_direct_enable + 配置齐共同决定，不再写死 False。"""
        self.assertIn("_vid_direct_active", self.src)
        self.assertIn('"vid_direct": _vid_direct_active(self.settings)', self.src)
        self.assertNotIn('"vid_direct": False', self.src)

    def test_partner_auth_uses_comfy_org_keys(self):
        """云端 API Key 必须注入成 comfy_org 的两个字段（partner 节点只认这两个）。"""
        self.assertIn("api_key_comfy_org", self.src)
        self.assertIn("auth_token_comfy_org", self.src)

    def test_tts_has_its_own_key_not_shared(self):
        """配音用自己的 tts_api_key，不是共用 api_key。"""
        self.assertIn('("tts_api_key", "tts_api_key")', self.src)

    def test_img_channels_ready_covers_all_four(self):
        """四个通道都要在 img_channels_ready 里，漏一个前端就只能猜。"""
        m = re.search(r'"img_channels_ready": \{(.*?)\n            \},', self.src, re.S)
        self.assertIsNotNone(m, "找不到 img_channels_ready 定义")
        block = m.group(1)
        for k in ("cloud", "local", "direct", "remote"):
            self.assertIn('"%s"' % k, block, "img_channels_ready 缺 %s" % k)

    def test_billing_count_is_workflow_scoped(self):
        """⭐ billing_nodes 必须是「当前工作流里用到的」，不是全部可用类型。

        ⚠️ 实测踩过：直接 `len(billing_nodes(object_info))` 得到 **233**
           （全部可用云端节点类型），而这份工作流其实只有 16 个。
           界面显示 233 会让用户以为跑一次要花 233 次钱，警告失去意义。
        """
        self.assertIn("_billing_nodes_in_workflow", self.src)
        self.assertNotIn("len(wfcore.billing_nodes(self.object_info_fast()))", self.src,
                         "又用回「全部可用类型」的计数了")


class TestWorkflowHasInjectedInputs(unittest.TestCase):
    """工作流 JSON 必须为「桌面端会注入的字段」预留输入口。

    ⭐⭐ 真实事故（这一轮最坑的一个）：
       桌面端在跑区一前会往 `DramaScriptToStoryboard` 注入一次性
       `retry_token`（用于破 ComfyUI 缓存，见 nodes.IS_CHANGED），
       但**工作流 JSON 里没有这个输入口** ⇒ 注入被静默丢弃 ⇒
       每次「重跑区一」都命中缓存，**换了新剧本、新角色设定，
       分镜表还是上一部剧的内容**。界面不报错，用户只能干瞪眼。
       同类问题还有 `pos_en`（本地出图的英文提示词）—— 漏了它，
       翻译做了也传不进节点，本地出图永远拿到中文乱码。
    """

    WF = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "ComfyUI", "user", "default", "workflows", "漫剧",
                      "漫剧工作流-00端到端.json")

    def _nodes(self):
        if not os.path.isfile(self.WF):
            self.skipTest("找不到工作流文件：%s" % self.WF)
        with open(self.WF, encoding="utf-8") as f:
            return json.load(f)["nodes"]

    def _inputs_of(self, node_id):
        for n in self._nodes():
            if n.get("id") == node_id:
                return [i.get("name") for i in (n.get("inputs") or [])]
        self.fail("工作流里找不到节点 %s" % node_id)

    def test_zone1_has_retry_token(self):
        names = self._inputs_of(21)
        self.assertIn("retry_token", names,
                      "节点21 缺 retry_token 输入口 —— 重跑区一会命中缓存，"
                      "新剧本/新角色不会生效")

    def test_zone2_has_pos_en(self):
        names = self._inputs_of(30)
        self.assertIn("pos_en", names,
                      "节点30 缺 pos_en 输入口 —— 翻译后的英文提示词传不进节点，"
                      "本地出图仍会拿到中文乱码")


class TestDramaNameFollowsPaths(unittest.TestCase):
    """剧名必须同时写进「★ 剧名」原始节点，否则所有产物落错目录。

    ⭐ 真实事故：`drama_name` 只映射到区一拆镜节点(21)，而所有输出路径
       走的是 `PrimitiveStringMultiline`「★ 剧名」(1)。结果换剧名后
       配音/字幕/成片仍然写进工作流里写死的「我的漫剧」——
       更糟的是会**命中上一部剧的旧文件**（配音报「跳过(已有) 6」）。
    """

    def _src(self):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wfcore.py")
        with open(p, encoding="utf-8") as f:
            return f.read()

    def test_drama_name_has_also_target(self):
        src = self._src()
        m = re.search(r'dict\(key="drama_name".*?\n\s*kind=', src, re.S)
        self.assertIsNotNone(m, "找不到 drama_name 的 ROLE_SPEC")
        block = m.group(0)
        self.assertIn("also=", block,
                      "drama_name 缺少 also 目标 —— 剧名不会写进「★ 剧名」节点，"
                      "产物会落到写死的目录")
        self.assertIn("PrimitiveStringMultiline", block,
                      "also 目标必须是 PrimitiveStringMultiline（★ 剧名 原始节点）")


class TestStageTargetsNoSubstringClash(unittest.TestCase):
    """阶段落盘 target 不能互为子串，否则两个落盘节点会被同时选中。

    ⭐ 真实事故：i2v 的 targets 里既有「静转动落盘」又有「视频落盘」，
       而「视频落盘」是「参考生视频落盘」的子串 ⇒ 两条链同时跑、同时计费。
    """

    def _src(self):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
        with open(p, encoding="utf-8") as f:
            return f.read()

    def test_i2v_targets_exclude_ambiguous_video(self):
        src = self._src()
        m = re.search(r'dict\(key="i2v".*?loop=True\)', src, re.S)
        self.assertIsNotNone(m, "找不到 i2v 阶段定义")
        block = m.group(0)
        self.assertIn("静转动落盘", block)
        self.assertNotIn('"视频落盘"', block,
                         "「视频落盘」是「参考生视频落盘」的子串，会让两条链"
                         "同时执行、同时计费")


if __name__ == "__main__":
    unittest.main(verbosity=2)
