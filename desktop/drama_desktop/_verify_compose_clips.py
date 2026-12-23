# -*- coding: utf-8 -*-
import sys, os, json
from pathlib import Path
sys.path.insert(0, r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\custom_nodes\comfyui_drama_pipeline")
import nodes
ep = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧\旧花轿")
csv_path = str(ep / "分镜表.csv")
shots_dir = str(ep / "shots")
voices_dir = str(ep / "voices")
srt = str(ep / "字幕.srt")
out = str(ep / "成片.mp4")
work = ep / "_compose"
ff = nodes.find_ffmpeg("")
print("ffmpeg", ff)
rows = nodes.read_storyboard(csv_path)
print("rows", len(rows))
plan, total, missing, n_parallel = nodes.DramaComposeEpisode._build_plan(
    rows, ff, shots_dir, voices_dir, srt, out, work, 1080, 1920, 30,
    "交替", "烧录字幕", "", 0.15, 0.3)
clip_shots, ken_shots, black_shots = [], [], []
for i, row in enumerate(rows, 1):
    # video cmd is even indices in pairs: 0,2,4... for video; 1,3,5 for audio
    cmd = plan[(i-1)*2]
    joined = " ".join(cmd)
    if "-loop" in cmd:
        ken_shots.append(i)
        kind = "kenburns"
    elif any(c.endswith((".mp4",".webm",".mov",".mkv")) and "clips" in c.replace("\\","/") for c in cmd):
        clip_shots.append(i)
        kind = "clip"
    elif "color=c=black" in joined or "lavfi" in cmd:
        black_shots.append(i)
        kind = "black"
    else:
        kind = "other"
        print("OTHER", i, cmd[:12])
print(json.dumps({
    "total_sec": total,
    "missing": missing,
    "clip_shots": clip_shots,
    "ken_shots": ken_shots,
    "black_shots": black_shots,
    "n_plan": len(plan),
}, ensure_ascii=False, indent=2))
# sample cmd for shot 2
print("SHOT2_CMD", plan[2])
# meta shot2
meta = json.loads((ep/"shots_meta.json").read_text(encoding="utf-8"))
print("META2", json.dumps(meta.get("2"), ensure_ascii=False))
# compose mp4
mp4 = ep/"成片.mp4"
print("MP4", mp4.exists(), mp4.stat().st_size if mp4.exists() else 0, 
      __import__("time").strftime("%Y-%m-%d %H:%M:%S", __import__("time").localtime(mp4.stat().st_mtime)))
