"""仙宫云（Xiangongyun）GPU 实例 API 客户端。

⭐ 为什么单独一个模块：这部分是**纯 HTTP 客户端**，与漫剧工作流无关，
   塞进 app.py 会让本来就 3000 行的文件更难读。桌面端只通过 App 上的几个
   薄封装方法调用它。

── 接口事实（来自官方 API Playground，2026-10 实测）──────────────
* Base：`https://api.xiangongyun.com`
  ⚠️ 注意**不是** `api-playground.xiangongyun.com` —— 后者只是文档站，
     打接口会返回 SPA 的 HTML。
* 鉴权：`Authorization: Bearer <访问令牌>`
  实测三种写法的返回完全不同，可以用来判断有没有带对：
    · 完全不带        → {"code":1000,"msg":"访问令牌为空"}
    · Bearer 假令牌   → {"code":1000,"msg":"未找到访问令牌"}   ← 说明走的就是 Bearer
    · token 自定义头  → 仍是「访问令牌为空」（被忽略）
* 业务错误**一律 HTTP 200**，靠 body 里的 `code` / `success` 判断。
  所以不能只看状态码，必须解析 JSON。

── 端点（官方 Playground 侧边栏全量）──────────────────────────
  GET  /open/whoami                     用户信息（nickname/phone/uuid）
  GET  /open/balance                    账户余额（balance）
  GET  /open/instances                  实例列表（list[]）
  GET  /open/instance/{id}              单个实例
  POST /open/instance/boot              开机      body: {id, gpu_model?, gpu_count?}
  POST /open/instance/shutdown          关机保留 GPU
  POST /open/instance/shutdown_release_gpu  关机释放 GPU（省钱）
  POST /open/instance/shutdown_destroy  关机并销毁
  POST /open/instance/deploy            部署新实例
  POST /open/instance/destroy           销毁实例
  GET  /open/images                     镜像列表
"""
import json
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.xiangongyun.com"

#: 实例状态 → 中文（官方 status 字段是英文枚举，直接显示用户看不懂）
STATUS_CN = {
    "running": "运行中",
    "booting": "开机中",
    "shutdown": "已关机",
    "shutting_down": "关机中",
    "destroying": "销毁中",
    "destroyed": "已销毁",
    "deploying": "部署中",
    "pending": "排队中",
    "error": "异常",
}


class XgcError(Exception):
    """带「用户能照着做」的提示的异常。

    ⭐ 不直接抛 HTTPError/URLError：那些报错对用户毫无意义
       （`HTTPError: 401` 看不出该改哪一格）。
    """


def _request(token, path, body=None, timeout=25):
    """发一次请求并解析仙宫云的统一响应。

    返回 `data` 字段（成功时）；失败抛 XgcError。
    """
    tok = str(token or "").strip()
    if not tok:
        raise XgcError("还没填仙宫云的访问令牌。到仙宫云控制台 → 账号 → "
                       "API 访问令牌，复制后粘到上面的输入框。")
    url = BASE + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET",
                                 headers={
                                     "Authorization": "Bearer " + tok,
                                     "Content-Type": "application/json",
                                     "Accept": "application/json",
                                     # ⚠️ 站点前面挂着 Cloudflare，空 UA 会被
                                     #    指纹拦截（返回 HTML 或 1010），必须带。
                                     "User-Agent": "drama-desktop/1.0",
                                 })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:200]
        except Exception:
            pass
        if e.code in (401, 403):
            raise XgcError("仙宫云鉴权失败（HTTP %d）—— 令牌不对或已失效。%s"
                           % (e.code, detail))
        raise XgcError("仙宫云返回 HTTP %d：%s" % (e.code, detail))
    except urllib.error.URLError as e:
        raise XgcError("连不上仙宫云（%s）。检查网络 / 代理。" % (e.reason,))
    except Exception as e:
        raise XgcError("请求仙宫云失败：%s" % e)

    try:
        j = json.loads(raw)
    except Exception:
        # 拿到 HTML 通常意味着 base 写成了文档站
        raise XgcError("仙宫云返回的不是 JSON（可能打到了文档站）。原文前 120 字：%s"
                       % raw[:120].replace("\n", " "))

    # ⚠️ 业务错误也是 HTTP 200，只能看 body
    if isinstance(j, dict) and (j.get("success") is False or
                                (j.get("code") not in (None, 0, 200))):
        msg = j.get("msg") or j.get("message") or "未知错误"
        code = j.get("code")
        if "令牌" in str(msg):
            raise XgcError("仙宫云令牌无效：%s。到仙宫云控制台重新复制 API 访问令牌。"
                           % msg)
        raise XgcError("仙宫云返回错误（code=%s）：%s" % (code, msg))
    # 有的接口把结果放在 data，有的直接平铺
    if isinstance(j, dict) and "data" in j and j["data"] is not None:
        return j["data"]
    return j


def whoami(token):
    d = _request(token, "/open/whoami")
    return {
        "nickname": (d or {}).get("nickname") or "",
        "phone": (d or {}).get("phone") or "",
        "uuid": (d or {}).get("uuid") or "",
    }


def balance(token):
    d = _request(token, "/open/balance")
    if isinstance(d, dict):
        v = d.get("balance")
    else:
        v = d
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def instances(token):
    """实例列表，已整理成界面直接能用的结构。

    ⭐ 关键字段是 `web_url` —— 那才是 ComfyUI 的地址。
       用户「打开云服务器」= 在浏览器里打开 web_url，或把它写进 comfy_url
       让整个工作流直接跑在云 GPU 上。
    """
    d = _request(token, "/open/instances")
    lst = []
    if isinstance(d, dict):
        lst = d.get("list") or d.get("instances") or []
    elif isinstance(d, list):
        lst = d
    out = []
    for it in lst or []:
        if not isinstance(it, dict):
            continue
        st = str(it.get("status") or "").strip()
        out.append({
            "id": it.get("id") or "",
            "name": it.get("name") or "",
            "status": st,
            "status_cn": STATUS_CN.get(st.lower(), st or "未知"),
            "gpu_model": it.get("gpu_model") or "",
            "gpu_used": it.get("gpu_used"),
            "cpu_model": it.get("cpu_model") or "",
            "cpu_core_count": it.get("cpu_core_count"),
            "memory_gb": _gb(it.get("memory_size")),
            "data_center": it.get("data_center_name") or "",
            "price_per_hour": it.get("price_per_hour"),
            "web_url": it.get("web_url") or "",
            "jupyter_url": it.get("jupyter_url") or "",
            "ssh_domain": it.get("ssh_domain") or "",
            "ssh_port": it.get("ssh_port") or "",
            "ssh_user": it.get("ssh_user") or "",
            "progress": it.get("progress"),
            "image": it.get("public_image") or "",
        })
    return out


def _gb(v):
    try:
        return round(float(v) / (1024 ** 3), 1)
    except (TypeError, ValueError):
        return None


def boot(token, inst_id, gpu_model=None, gpu_count=None):
    body = {"id": str(inst_id)}
    if gpu_model:
        body["gpu_model"] = str(gpu_model)
    if gpu_count not in (None, ""):
        body["gpu_count"] = str(gpu_count)
    return _request(token, "/open/instance/boot", body)


def shutdown(token, inst_id, release_gpu=False):
    """关机。release_gpu=True 用「关机释放 GPU」（不再计 GPU 费）。"""
    path = "/open/instance/shutdown_release_gpu" if release_gpu \
        else "/open/instance/shutdown"
    return _request(token, path, {"id": str(inst_id)})


def instance(token, inst_id):
    return _request(token, "/open/instance/" + urllib.parse.quote(str(inst_id)))


def images(token):
    d = _request(token, "/open/images")
    if isinstance(d, dict):
        return d.get("list") or d.get("images") or []
    return d or []
