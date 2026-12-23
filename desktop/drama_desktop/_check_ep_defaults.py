from pathlib import Path
t = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\doubao.py").read_text(encoding="utf-8")
for line in t.splitlines():
    if "DEFAULT_" in line and "MODEL" in line:
        print("doubao:", line.strip())
t2 = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\app.py").read_text(encoding="utf-8")
# only DEFAULTS block around doubao_* near line 221
lines = t2.splitlines()
for i, line in enumerate(lines):
    if "doubao_llm_model" in line or "doubao_img_model" in line or "doubao_vid_model" in line:
        if 200 <= i <= 240 or "ep-" in line or "doubao-seed" in line:
            print(f"app:{i+1}:", line.strip())
