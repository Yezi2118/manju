# -*- coding: utf-8 -*-
from pathlib import Path
import re
p = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\app.py")
text = p.read_text(encoding="utf-8", errors="replace")
m = re.search(r"DEFAULT_SETTINGS\s*=\s*\{", text)
print("DEFAULT at", m.start() if m else None)
if m:
    i = text.find("{", m.start())
    depth=0
    end=i
    for j,ch in enumerate(text[i:], i):
        if ch=="{": depth+=1
        elif ch=="}":
            depth-=1
            if depth==0:
                end=j+1
                break
    block = text[m.start():end]
    for line in block.splitlines():
        if "doubao" in line.lower() or "img_channel" in line or "video_channel" in line or "llm_" in line:
            print(line)
print("--- CHANNELS ---")
for pat in (r"IMG_CHANNELS\s*=\s*.+", r"VIDEO_CHANNELS\s*=\s*.+"):
    for mm in re.finditer(pat, text):
        print(mm.group()[:240])
print("--- doubao mentions count", text.lower().count("doubao"))
# bootstrap snippet around status_blob
idx = text.find("status_blob")
print("status_blob idx", idx)
if idx>=0:
    print(text[max(0,idx-200):idx+300])
