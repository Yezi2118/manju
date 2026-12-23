# -*- coding: utf-8 -*-
"""P0-C dry smoke: path guards + pull false-success raises (no live Comfy)."""
from __future__ import annotations
import os, sys, tempfile, types, shutil, struct

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DESK = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop"
sys.path.insert(0, DESK)
os.chdir(DESK)

# Import app module without binding HTTP server forever
import app as drama_app

WorkflowError = drama_app.WorkflowError
App = drama_app.App

results = []

def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS" if cond else "FAIL"), name, detail)


# Minimal App instance without full boot if possible
class FakeRunner:
    def __init__(self, outs=None, pid="p-test"):
        self.outputs = outs or []
        self.prompt_id = pid
        self.thread = None
        self.client = None
    def snapshot(self):
        return {"outputs": list(self.outputs), "prompt_id": self.prompt_id, "state": "done"}


def make_app_with_tmp_root(tmp):
    a = App.__new__(App)
    a.lock = __import__("threading").RLock()
    a.pipeline_log = []
    a.settings = {
        "root": tmp,
        "drama_name": "旧花轿测试",
        "comfy_url": "http://127.0.0.1:9",  # unused when mocked
    }
    a._load_settings = lambda: dict(a.settings)
    # bind real methods
    a.episode_dir = types.MethodType(App.episode_dir, a)
    a._log = types.MethodType(App._log, a)
    a._local_artifact_name = types.MethodType(App._local_artifact_name, a)
    a._local_episode_context = types.MethodType(App._local_episode_context, a)
    a._pull_remote_artifacts = types.MethodType(App._pull_remote_artifacts, a)
    a._download_from_comfy = types.MethodType(App._download_from_comfy, a)
    return a


with tempfile.TemporaryDirectory(prefix="p0c_") as tmp:
    ep = os.path.join(tmp, "旧花轿测试")
    shots = os.path.join(ep, "shots")
    clips = os.path.join(ep, "clips")
    os.makedirs(shots)
    os.makedirs(clips)
    # seed a "high-res" local shot that must survive i2v image skip
    shot_path = os.path.join(shots, "镜002.png")
    with open(shot_path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + b"HIRESSHOT" * 200)
    before_size = os.path.getsize(shot_path)

    a = make_app_with_tmp_root(tmp)

    # 1) local episode context OK
    lp, ep2, root_n = a._local_episode_context({"drama_name": "旧花轿测试", "root": "/root/ComfyUI/output/漫剧"})
    check("local_ep_ignores_remote_params_root", os.path.normpath(ep2) == os.path.normpath(ep), ep2)
    check("local_params_root_is_tmp", os.path.normpath(lp["root"]) == os.path.normpath(tmp), lp["root"])

    # 2) reject leaked E:\root style by monkeypatching episode_dir
    real_ed = a.episode_dir
    a.episode_dir = lambda params: r"E:\root\ComfyUI\output\漫剧\旧花轿"
    raised = False
    try:
        a._local_episode_context({"drama_name": "x"})
    except WorkflowError as e:
        raised = "泄漏" in str(e) or "root" in str(e).lower()
        detail = str(e)[:120]
    else:
        detail = "no raise"
    check("reject_leaked_E_root_path", raised, detail)
    a.episode_dir = real_ed

    # 3) empty outs on i2v must raise (false-success ban)
    raised = False
    try:
        a._pull_remote_artifacts({"key": "i2v"}, {"comfy_url": "http://127.0.0.1:9", "drama_name": "旧花轿测试"}, 2, FakeRunner([]))
    except WorkflowError as e:
        raised = "假成功" in str(e) or "没有可回传" in str(e)
        detail = str(e)[:140]
    else:
        detail = "no raise"
    check("i2v_empty_outs_raises", raised, detail)

    # 4) i2v with only image outputs: skip images, raise no-clip (shots untouched)
    img_out = [{"files": [{"filename": "镜002_00001.png", "subfolder": "漫剧/旧花轿/shots", "type": "output"}]}]
    # mock download that would write a tiny png into shots if called
    called = {"n": 0}
    def boom_download(base, f, target):
        called["n"] += 1
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n" + b"SMALL")
        return True
    a._download_from_comfy = boom_download
    raised = False
    try:
        a._pull_remote_artifacts({"key": "i2v"}, {"comfy_url": "http://127.0.0.1:9", "drama_name": "旧花轿测试"}, 2, FakeRunner(img_out))
    except WorkflowError as e:
        raised = "clips" in str(e) and "假成功" in str(e)
        detail = str(e)[:160]
    else:
        detail = "no raise"
    check("i2v_image_only_raises_and_skips_download", raised and called["n"] == 0, "called=%s %s" % (called["n"], detail))
    check("shots_untouched_after_image_skip", os.path.getsize(shot_path) == before_size, str(os.path.getsize(shot_path)))

    # 5) i2v with video: lands under clips/, shots untouched, success
    def ok_download(base, f, target):
        os.makedirs(os.path.dirname(target), exist_ok=True)
        # minimal ISO BMFF-ish header containing ftyp
        data = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2000
        with open(target, "wb") as fh:
            fh.write(data)
        return True
    a._download_from_comfy = ok_download
    vid_out = [{"files": [
        {"filename": "镜002_00001.png", "subfolder": "漫剧/旧花轿/shots", "type": "output"},
        {"filename": "镜002_00001.mp4", "subfolder": "漫剧/旧花轿/clips", "type": "output"},
    ]}]
    err = None
    try:
        a._pull_remote_artifacts({"key": "i2v"}, {"comfy_url": "http://127.0.0.1:9", "drama_name": "旧花轿测试"}, 2, FakeRunner(vid_out))
    except Exception as e:
        err = e
    clip2 = os.path.join(clips, "镜002.mp4")
    check("i2v_video_pull_success", err is None and os.path.isfile(clip2) and os.path.getsize(clip2) >= 1024,
          "err=%r exists=%s size=%s" % (err, os.path.isfile(clip2), os.path.getsize(clip2) if os.path.isfile(clip2) else 0))
    check("shots_still_untouched_after_video_pull", os.path.getsize(shot_path) == before_size, str(os.path.getsize(shot_path)))

    # 6) real episode path sanity (旧花轿)
    real_root = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧"
    real_ep = os.path.join(real_root, "旧花轿")
    check("real_episode_exists", os.path.isdir(real_ep), real_ep)
    check("real_clips_dir", os.path.isdir(os.path.join(real_ep, "clips")), "")
    check("real_shots_dir", os.path.isdir(os.path.join(real_ep, "shots")), "")
    nclips = len([f for f in os.listdir(os.path.join(real_ep, "clips")) if f.lower().endswith(".mp4")])
    nshots = len([f for f in os.listdir(os.path.join(real_ep, "shots")) if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))])
    check("real_clips_nonzero", nclips >= 1, "clips=%d" % nclips)
    check("real_shots_nonzero", nshots >= 1, "shots=%d" % nshots)

failed = [r for r in results if not r[1]]
print("---")
print("TOTAL %d  FAIL %d" % (len(results), len(failed)))
for name, ok, detail in failed:
    print("FAIL:", name, detail)
sys.exit(1 if failed else 0)
