# -*- coding: utf-8 -*-
import json, time, urllib.request, sys, os
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

def get(path):
    with urllib.request.urlopen("http://127.0.0.1:8760" + path, timeout=30) as r:
        return json.loads(r.read().decode("utf-8", "replace"))

t0 = time.time()
last = ""
while time.time() - t0 < 720:
    j = get("/api/job")
    state = j.get("pipeline_state") or (j.get("job") or {}).get("state")
    stage = j.get("current_step") or (j.get("job") or {}).get("stage")
    log = j.get("pipeline_log") or []
    tail = ""
    if log:
        tail = log[-1].get("text", "") if isinstance(log[-1], dict) else str(log[-1])
    msg = "%s | %s | %s" % (state, stage, (tail or "")[:140])
    if msg != last:
        print("%.0fs %s" % (time.time()-t0, msg), flush=True)
        last = msg
    if state in ("done", "error") and (time.time()-t0) > 3:
        break
    if state == "idle" and j.get("plan_total") and j.get("plan_left") == 0 and (time.time()-t0) > 5:
        break
    time.sleep(5)

j = get("/api/job")
print("FINAL", json.dumps({
    "pipeline_state": j.get("pipeline_state"),
    "plan_done": j.get("plan_done"),
    "plan_total": j.get("plan_total"),
    "job_errors": j.get("job_errors"),
    "pipeline_log": j.get("pipeline_log"),
    "job_state": (j.get("job") or {}).get("state"),
    "job_error": (j.get("job") or {}).get("error"),
    "job_log_tail": ((j.get("job") or {}).get("log") or [])[-10:],
}, ensure_ascii=False, indent=2)[:5000])

clips = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧\旧花轿\clips"
videos = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧\旧花轿\videos"
print("CLIPS_DIR", os.path.isdir(clips), os.listdir(clips) if os.path.isdir(clips) else None)
print("VIDEOS_DIR", os.path.isdir(videos), os.listdir(videos) if os.path.isdir(videos) else None)
try:
    ref = get("/api/ref/list")
    print("REF_CLIPS", ref.get("clips"))
except Exception as e:
    print("REF_ERR", e)
