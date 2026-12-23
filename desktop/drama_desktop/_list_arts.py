# -*- coding: utf-8 -*-
from pathlib import Path
ep = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧\旧花轿")
for p in sorted(ep.rglob("*")):
    if p.is_file() and p.suffix.lower() in (".png",".jpg",".jpeg",".webp",".mp4"):
        head = p.read_bytes()[:16]
        print(f"{p.relative_to(ep)} size={p.stat().st_size} head={head!r}")
print("--- csv rows ---")
import csv
cp = ep / "分镜表.csv"
with cp.open(encoding="utf-8-sig", newline="") as f:
    rows = list(csv.reader(f))
print("header", rows[0] if rows else None)
print("nrows", len(rows)-1)
for r in rows[1:3]:
    print(r)
