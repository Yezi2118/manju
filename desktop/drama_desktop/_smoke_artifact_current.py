import sys, os, tempfile, shutil
from pathlib import Path
sys.path.insert(0, r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
import storyboard

td = Path(tempfile.mkdtemp(prefix="artver_"))
shots = td / "shots"
shots.mkdir()
(shots / "镜006.png").write_bytes(b"CUR")
(shots / "镜006_v1.png").write_bytes(b"OLD")
(shots / "镜001.png").write_bytes(b"A")
rows = [{"_sid": "1"}, {"_sid": "2"}, {"_sid": "3"}, {"_sid": "4"}, {"_sid": "5"}, {"_sid": "6"}]
art = storyboard.scan_artifacts(str(td), rows)
img6 = art["6"]["image"]
assert img6 and img6.endswith("镜006.png"), img6
assert art["6"]["has_image"] is True
assert art["1"]["image"].endswith("镜001.png")
print("OK current is unsuffixed", img6)
shutil.rmtree(td, ignore_errors=True)
print("ALL_PASS")
