# -*- coding: utf-8 -*-
import json, urllib.request, urllib.error, re
from pathlib import Path
from datetime import datetime

def mask(k):
    k = str(k or "")
    return (k[:4] + "…" + k[-4:]) if len(k) > 8 else ("***" if k else "")

def scrub(s):
    s = str(s or "")
    s = re.sub(r"ark-[A-Za-z0-9_\-]{8,}", "ark-***", s)
    return s

root = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
s = json.loads((root / "data" / "settings.json").read_text(encoding="utf-8"))
key = s["doubao_api_key"]
base = (s.get("doubao_base_url") or "https://ark.cn-beijing.volces.com/api/v3").rstrip("/")
model = s.get("doubao_llm_model") or "ep-20261101120953-2l55z"
url = base + "/chat/completions"
payload = {
    "model": model,
    "messages": [{"role": "user", "content": "只回复一个字：通"}],
    "temperature": 0,
    "max_tokens": 8,
}
print("key", mask(key))
print("base", base)
print("model", model)
print("url", url)
data = json.dumps(payload).encode("utf-8")
req = urllib.request.Request(url, data=data, headers={
    "Authorization": "Bearer " + key,
    "Content-Type": "application/json",
    "Accept": "application/json",
}, method="POST")
result = {
    "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "（Asia/Shanghai）",
    "model": model,
    "img_model": s.get("doubao_img_model"),
    "vid_model": s.get("doubao_vid_model"),
    "key_masked": mask(key),
    "base": base,
}
try:
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read().decode("utf-8", "replace")
        print("CHAT_HTTP", r.status)
        print(scrub(body)[:800])
        result["http"] = r.status
        result["body"] = scrub(body)[:2000]
        result["pass"] = True
        # parse content
        try:
            j = json.loads(body)
            content = (((j.get("choices") or [{}])[0].get("message") or {}).get("content"))
            result["content"] = content
            result["model_not_open"] = False
        except Exception as e:
            result["parse_err"] = str(e)
except urllib.error.HTTPError as e:
    body = e.read().decode("utf-8", "replace")
    print("CHAT_HTTP", e.code)
    print(scrub(body)[:800])
    result["http"] = e.code
    result["body"] = scrub(body)[:2000]
    result["pass"] = False
    result["model_not_open"] = ("ModelNotOpen" in body)
except Exception as e:
    print("CHAT_ERR", type(e).__name__, e)
    result["http"] = None
    result["body"] = str(e)
    result["pass"] = False
    result["model_not_open"] = False

(root / "_doubao_chat_ep_ping.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print("WROTE _doubao_chat_ep_ping.json PASS=", result.get("pass"), "ModelNotOpen=", result.get("model_not_open"))
