# -*- coding: utf-8 -*-
p = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\app.py"
t = open(p, encoding="utf-8").read()
old_get = (
    '            if p == "/api/refs/autobind":\n'
    '                body = self._read_json() if self.command == "POST" else {}\n'
    "                return self._json(self.app.handle_refs_autobind(body or {}))"
)
new_get = (
    '            if p == "/api/refs/autobind":\n'
    "                # GET 也可绑（无 body）\n"
    "                return self._json(self.app.handle_refs_autobind({}))"
)
if old_get not in t:
    raise SystemExit("old GET block missing")
t = t.replace(old_get, new_get, 1)
print("GET fixed")
old = (
    '            if p == "/api/ref/pick_clip":\n'
    "                return self._json(self.app.handle_ref_pick_clip(body))\n"
    '            if p == "/api/run":'
)
new = (
    '            if p == "/api/ref/pick_clip":\n'
    "                return self._json(self.app.handle_ref_pick_clip(body))\n"
    '            if p == "/api/refs/autobind":\n'
    "                return self._json(self.app.handle_refs_autobind(body))\n"
    '            if p == "/api/run":'
)
post = t[t.find("def do_POST"): t.find("def do_POST") + 3000]
if "/api/refs/autobind" in post:
    print("POST already")
else:
    if old not in t:
        raise SystemExit("POST insert missing")
    t = t.replace(old, new, 1)
    print("POST added")
open(p, "w", encoding="utf-8").write(t)
print("done")
