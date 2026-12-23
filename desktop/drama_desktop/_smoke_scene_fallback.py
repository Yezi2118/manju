# unit test for _shot_scenes single-file fallback
import sys, os, tempfile, shutil
from pathlib import Path

sys.path.insert(0, r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
import refbind

# indoor prompt without full scene name and without 门/街
row = {"画面提示词": "中景，平视，夯土木屋内榆木方桌摆在中前景，铜油灯暖光把两人影子投在身后夯土墙上，左侧里屋布帘微动"}
files = ["沈府后院三间屋.png"]
got = refbind._shot_scenes(row, {}, ["沈府后院三间屋"], files, ep=None)
assert got == "沈府后院三间屋.png", got
print("OK indoor no-full-name", got)

# already bound kept
got2 = refbind._shot_scenes(row, {"ref_scene": "沈府后院三间屋.png"}, ["沈府后院三间屋"], files)
assert got2 == "沈府后院三间屋.png"
print("OK keep existing")

# close-up desktop still binds when only one scene
row4 = {"画面提示词": "特写，俯拍，掉漆榆木桌面纹理粗糙，铜油灯灯芯跳着暖黄火星"}
got4 = refbind._shot_scenes(row4, {}, ["沈府后院三间屋"], files)
assert got4 == "沈府后院三间屋.png", got4
print("OK close-up fallback", got4)

# two scenes: do not blindly bind
got_two = refbind._shot_scenes(row4, {}, ["沈府后院三间屋", "后巷"], ["沈府后院三间屋.png", "后巷.png"])
assert got_two == "", repr(got_two)
print("OK two scenes no false bind", got_two)

print("ALL_PASS")
