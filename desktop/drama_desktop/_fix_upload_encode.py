import sys, shutil, time
sys.stdout.reconfigure(encoding="utf-8")
p = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\app.py"
ts = time.strftime("%Y%m%d-%H%M%S")
shutil.copy2(p, p + f".bak-before-uploadfix-{ts}")
txt = open(p, encoding="utf-8").read()
old = (
    '        body_b.append(crlf.encode())\n'
    '        body_b.append(("--%s" + crlf).encode() % bound)\n'
    '        body_b.append(("Content-Disposition: form-data; name=\\"overwrite\\"" + crlf + crlf + "true" + crlf).encode())\n'
    '        body_b.append(("--%s--" + crlf).encode() % bound)\n'
)
new = (
    '        body_b.append(crlf.encode())\n'
    '        # 必须先 %-format 再 encode：bytes % str 会报 %b requires bytes-like（i2v 首帧上传失败）\n'
    '        body_b.append(("--%s" % bound + crlf).encode())\n'
    '        body_b.append(("Content-Disposition: form-data; name=\\"overwrite\\"" + crlf + crlf + "true" + crlf).encode())\n'
    '        body_b.append(("--%s--" % bound + crlf).encode())\n'
)
if old not in txt:
    print("upload needle missing")
    sys.exit(1)
txt = txt.replace(old, new, 1)
old2 = "                with self.lock:\n                    self.job_plan.pop(0)\n"
new2 = "                with self.lock:\n                    if self.job_plan:\n                        self.job_plan.pop(0)\n"
if old2 in txt:
    txt = txt.replace(old2, new2, 1)
    print("pop harden ok")
else:
    print("pop harden skip")
open(p, "w", encoding="utf-8").write(txt)
print("upload fix ok", ts)
