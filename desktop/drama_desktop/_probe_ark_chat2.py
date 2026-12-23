# -*- coding: utf-8 -*-
import json, urllib.request, urllib.error, re
from pathlib import Path

def scrub(s):
    return re.sub(r"ark-[A-Za-z0-9_\-]{8,}", "ark-***", str(s or ""))
def mask(k):
    k=str(k or "")
    return (k[:4]+"…"+k[-4:]) if len(k)>8 else ("***" if k else "")

s = json.loads(Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\data\settings.json").read_text(encoding="utf-8"))
key = s["doubao_api_key"]
base = s.get("doubao_base_url").rstrip("/")
url = base + "/chat/completions"

candidates = [
  "doubao-seed-evolving",
  "doubao-seed-1-6-lite-251015",
  "doubao-seed-1-6-flash-250828",
  "doubao-seed-1-6-251015",
  "doubao-1-5-lite-32k-250115",
]

results = []
for model in candidates:
    body = {
      "model": model,
      "messages": [{"role":"user","content":"只回复一个字：通"}],
      "temperature": 0,
      "max_tokens": 16,
      "thinking": {"type": "disabled"},
    }
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers={
      "Authorization": "Bearer " + key,
      "Content-Type": "application/json",
      "Accept": "application/json",
    }, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            raw = r.read().decode("utf-8","replace")
            data = json.loads(raw)
            content = ""
            try:
                content = data["choices"][0]["message"]["content"]
            except Exception:
                content = scrub(raw)[:200]
            print("PASS", model, "reply=", scrub(content)[:80])
            results.append({"model": model, "ok": True, "reply": scrub(content)[:120]})
            break
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8","replace")
        print("FAIL", model, e.code, scrub(raw)[:350])
        results.append({"model": model, "ok": False, "code": e.code, "body": scrub(raw)[:500]})
    except Exception as e:
        print("EXC", model, scrub(e)[:200])
        results.append({"model": model, "ok": False, "error": scrub(e)[:300]})

# also try responses API lightly? skip if chat works
Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\_doubao_chat_retry.json").write_text(
  json.dumps({"key_masked": mask(key), "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
print("DONE any_pass=", any(r.get("ok") for r in results))
