import sys, shutil, time
sys.stdout.reconfigure(encoding="utf-8")
p = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\app.py"
ts = time.strftime("%Y%m%d-%H%M%S")
shutil.copy2(p, p + f".bak-before-i2vdict-{ts}")
txt = open(p, encoding="utf-8").read()
old = '''        # 接线：Kling start_frame 以及常见 LTX/LoadImage 首帧入口
        changed = 0
        for nid, node in (prompt or {}).items():
            ct = str(node.get("class_type") or "")
            ins = node.get("inputs")
            if not isinstance(ins, dict):
                continue
            lid = "_i2v_src_%s" % nid
            if ("KlingImage2Video" in ct or "Kling" in ct) and "start_frame" in ins:
                prompt[lid] = {"class_type": "LoadImage",
                               "inputs": {"image": dst_name}}
                ins["start_frame"] = [lid, 0]
                changed += 1
                continue
            # LTX 链路常见：某个 LoadImage 已被标成 i2v 首帧，或节点名含首帧
            if ct == "LoadImage":
                # 不盲目改所有 LoadImage；只改空/example/占位
                cur = str(ins.get("image") or "")
                if (not cur) or cur.lower() in ("example.png", "example.jpg") or cur.startswith("_drama_i2v_"):
                    ins["image"] = dst_name
                    changed += 1
        return changed > 0
'''
new = '''        # 接线：Kling start_frame 以及常见 LTX/LoadImage 首帧入口
        # ⚠️ 迭代时不能往 prompt 里塞新键（会 RuntimeError: dictionary changed size）
        changed = 0
        to_add = {}
        for nid, node in list((prompt or {}).items()):
            ct = str(node.get("class_type") or "")
            ins = node.get("inputs")
            if not isinstance(ins, dict):
                continue
            lid = "_i2v_src_%s" % nid
            if ("KlingImage2Video" in ct or "Kling" in ct) and "start_frame" in ins:
                to_add[lid] = {"class_type": "LoadImage",
                               "inputs": {"image": dst_name}}
                ins["start_frame"] = [lid, 0]
                changed += 1
                continue
            # LTX 链路常见：某个 LoadImage 已被标成 i2v 首帧，或节点名含首帧
            if ct == "LoadImage":
                # 不盲目改所有 LoadImage；只改空/example/占位
                cur = str(ins.get("image") or "")
                if (not cur) or cur.lower() in ("example.png", "example.jpg") or cur.startswith("_drama_i2v_"):
                    ins["image"] = dst_name
                    changed += 1
            # LTXVImgToVideo.image ← DramaStoryboardLoad.shot_image（节点30:10）
            # 已由取镜读 shots_dir；remote 下再把首帧塞进 input 并挂到 LTX 更稳
            if "LTXVImgToVideo" in ct and "image" in ins:
                to_add[lid] = {"class_type": "LoadImage",
                               "inputs": {"image": dst_name}}
                ins["image"] = [lid, 0]
                changed += 1
        if to_add:
            prompt.update(to_add)
        # LTX 主路径：取镜 shot_image 读盘；只要 shots 有图就算成功（即使没改到 Kling）
        if changed == 0 and os.path.isfile(src):
            return True
        return changed > 0
'''
if old not in txt:
    print("needle missing")
    idx = txt.find("接线：Kling start_frame")
    print(repr(txt[idx:idx+500]))
    sys.exit(1)
open(p, "w", encoding="utf-8").write(txt.replace(old, new, 1))
print("i2v dict fix ok", ts)
