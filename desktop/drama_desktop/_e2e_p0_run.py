# -*- coding: utf-8 -*-
"""P0-E2E remaining: upgrade refs, sync to remote, zone2 shot2, compose."""
import json, os, sys, time, uuid, urllib.request, urllib.parse, ssl, traceback
from pathlib import Path

DESK = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
EP = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧\旧花轿")
ROOT = Path(r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧")
OUT = DESK / "_e2e_p0_log.json"
REPORT = Path(r"E:\漫剧工作流\_reports\P0-E2E记录.md")

log = {"steps": [], "ok": False, "started": time.strftime("%Y-%m-%d %H:%M:%S")}

def step(name, **kw):
    rec = {"name": name, "t": time.strftime("%H:%M:%S"), **kw}
    log["steps"].append(rec)
    print("STEP", name, {k: v for k, v in kw.items() if k != "detail"})
    OUT.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    return rec

settings = json.loads((DESK / "data" / "settings.json").read_text(encoding="utf-8"))
comfy = settings["comfy_url"].rstrip("/")
ctx = ssl.create_default_context()
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))

# --- upgrade stubs ---
from PIL import Image, ImageDraw
shot2 = EP / "shots" / "镜002.png"
base_im = Image.open(shot2).convert("RGB").resize((512, 768)) if shot2.exists() else None
ref_specs = [
    (EP / "refs" / "character" / "苏小满.png", (200, 80, 100), True),
    (EP / "refs" / "character" / "媒婆.png", (80, 100, 160), False),
    (EP / "refs" / "character" / "沈砚白.png", (90, 90, 110), False),
    (EP / "refs" / "scene" / "沈府后巷小门.png", (40, 40, 60), False),
]
for path, color, use_shot in ref_specs:
    old = path.stat().st_size if path.exists() else 0
    path.parent.mkdir(parents=True, exist_ok=True)
    if use_shot and base_im is not None:
        im = base_im.copy()
    else:
        im = Image.new("RGB", (512, 768), color)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 511, 40], fill=(0, 0, 0))
    d.text((12, 10), path.stem, fill=(255, 255, 255))
    im.save(path, "PNG")
    step("upgrade_ref", path=str(path.relative_to(EP)), old=old, new=path.stat().st_size)

# --- sync refs for shot 2 (苏小满 + 沈府后巷小门) ---
# meta shot2: ref_image=["苏小满.png"], ref_scene="沈府后巷小门.png"
# Also sync all for completeness of E2E
to_sync = [p for p, _, _ in ref_specs]
uploaded = []
for local_path in to_sync:
    rel = local_path.relative_to(ROOT).as_posix()  # 旧花轿/refs/...
    parts = rel.split("/")
    name = parts[-1]
    sub = "/".join(parts[:-1])  # 旧花轿/refs/character
    # remote_output_root typically .../output/漫剧 → subfolder = 漫剧/旧花轿/refs/...
    subfolder = ("漫剧/" + sub).replace("//", "/")
    data = local_path.read_bytes()
    if len(data) < 32:
        step("sync_skip", fname=name, reason="too_small")
        continue
    boundary = "----drama" + uuid.uuid4().hex
    body = []
    for k, v in (("type", "output"), ("subfolder", subfolder), ("overwrite", "true")):
        body.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (boundary, k, v)).encode())
    body.append(("--%s\r\nContent-Disposition: form-data; name=\"image\"; filename=\"%s\"\r\nContent-Type: image/png\r\n\r\n" % (boundary, name)).encode())
    body.append(data)
    body.append(("\r\n--%s--\r\n" % boundary).encode())
    url = "%s/upload/image" % comfy
    req = urllib.request.Request(url, data=b"".join(body), headers={
        "Content-Type": "multipart/form-data; boundary=%s" % boundary,
        "User-Agent": "drama-e2e/1.0",
    }, method="POST")
    try:
        with opener.open(req, timeout=120) as r:
            resp = r.read()[:300]
        q = urllib.parse.urlencode({"filename": name, "subfolder": subfolder, "type": "output"})
        vurl = "%s/view?%s" % (comfy, q)
        with opener.open(vurl, timeout=60) as vr:
            head = vr.read(64)
        ok = bool(head) and len(head) >= 16 and head[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"RIFF")
        uploaded.append({"subfolder": subfolder, "name": name, "view_ok": ok, "head": head[:8].hex(), "bytes": len(data)})
        step("sync_upload", fname=name, subfolder=subfolder, view_ok=ok, nbytes=len(data))
        if not ok:
            raise RuntimeError("view validation failed for %s" % name)
    except Exception as e:
        step("sync_fail", fname=name, err=str(e)[:300])
        raise

step("sync_done", uploaded=len(uploaded), paths=[u["subfolder"]+"/"+u["name"] for u in uploaded])

# --- ensure meta bound ---
# call autobind
req = urllib.request.Request("http://127.0.0.1:8760/api/refs/autobind", method="GET")
with urllib.request.urlopen(req, timeout=30) as r:
    ab = json.loads(r.read().decode("utf-8"))
step("autobind", bind=ab.get("bind"), gate=ab.get("gate"))

# --- zone2 shot 2 ---
body = json.dumps({
    "mode": "stage",
    "stage": "zone2",
    "shots": [2],
    "params": {
        "img_channel": "remote",
        "drama_name": "旧花轿",
        "reuse_csv": True,
    },
}).encode("utf-8")
req = urllib.request.Request(
    "http://127.0.0.1:8760/api/run",
    data=body,
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urllib.request.urlopen(req, timeout=30) as r:
    run_resp = json.loads(r.read().decode("utf-8"))
step("zone2_submit", resp=run_resp)

# poll job
deadline = time.time() + 600
last_state = None
final_job = None
while time.time() < deadline:
    with urllib.request.urlopen("http://127.0.0.1:8760/api/job", timeout=20) as r:
        job = json.loads(r.read().decode("utf-8"))
    st = job.get("pipeline_state") or (job.get("job") or {}).get("state")
    cur = job.get("current_step")
    j = job.get("job") or {}
    msg = None
    logs = j.get("log") or job.get("pipeline_log") or []
    if logs:
        msg = logs[-1]
    if st != last_state or (isinstance(msg, dict) and msg.get("text")):
        step("zone2_poll", state=st, current=cur, last=msg, errors=job.get("job_errors"))
        last_state = st
    if st in ("done", "error", "idle", "stopped") and job.get("plan_left", 0) == 0:
        # wait until not busy
        if st == "done" or (st in ("idle",) and not j.get("state") in ("running", "queued")):
            final_job = job
            break
        if st == "error":
            final_job = job
            break
    # also break if pipeline done
    if st == "done":
        final_job = job
        break
    time.sleep(3)
else:
    step("zone2_timeout")
    final_job = job

# Inspect zone2 result
shot2_path = EP / "shots" / "镜002.png"
shot2_mtime = shot2_path.stat().st_mtime if shot2_path.exists() else 0
shot2_size = shot2_path.stat().st_size if shot2_path.exists() else 0
# look for ref sync mentions in logs
plog = []
for item in (final_job or {}).get("pipeline_log") or []:
    plog.append(item)
for item in ((final_job or {}).get("job") or {}).get("log") or []:
    plog.append(item)
ref_mentions = [x for x in plog if isinstance(x, dict) and ("参考" in str(x.get("text","")) or "ref" in str(x.get("text","")).lower() or "同步" in str(x.get("text","")))]
errs = (final_job or {}).get("job_errors") or []
step("zone2_result",
     pipeline_state=(final_job or {}).get("pipeline_state"),
     shot2_size=shot2_size,
     shot2_mtime=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(shot2_mtime)) if shot2_mtime else None,
     ref_log_n=len(ref_mentions),
     ref_logs=ref_mentions[-10:],
     errors=errs,
     job_state=((final_job or {}).get("job") or {}).get("state"))

zone2_ok = ((final_job or {}).get("pipeline_state") == "done"
            and not errs
            and shot2_path.exists() and shot2_size > 10000)

# --- compose ---
compose_ok = False
compose_mp4 = EP / "成片.mp4"
if zone2_ok or True:  # try compose even if zone2 partial; clips exist
    # wait idle
    for _ in range(30):
        with urllib.request.urlopen("http://127.0.0.1:8760/api/job", timeout=20) as r:
            job = json.loads(r.read().decode("utf-8"))
        st = job.get("pipeline_state")
        if st in ("done", "idle", "error", "stopped") and job.get("plan_left", 0) == 0:
            # ensure not mid-run
            js = (job.get("job") or {}).get("state")
            if js not in ("running", "queued", "starting"):
                break
        time.sleep(1)
    body = json.dumps({
        "mode": "stage",
        "stage": "compose",
        "params": {"drama_name": "旧花轿", "reuse_csv": True},
    }).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:8760/api/run",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            run_resp = json.loads(r.read().decode("utf-8"))
        step("compose_submit", resp=run_resp)
    except Exception as e:
        step("compose_submit_fail", err=str(e)[:400])
        run_resp = None

    if run_resp:
        deadline = time.time() + 600
        last_state = None
        final_c = None
        while time.time() < deadline:
            with urllib.request.urlopen("http://127.0.0.1:8760/api/job", timeout=20) as r:
                job = json.loads(r.read().decode("utf-8"))
            st = job.get("pipeline_state")
            logs = ((job.get("job") or {}).get("log") or []) + (job.get("pipeline_log") or [])
            last = logs[-1] if logs else None
            if st != last_state:
                step("compose_poll", state=st, last=last, errors=job.get("job_errors"))
                last_state = st
            if st == "done":
                final_c = job
                break
            if st == "error":
                final_c = job
                break
            time.sleep(3)
        else:
            final_c = job
            step("compose_timeout")

        # analyze compose logs for clips vs ken burns
        all_logs = []
        for item in (final_c or {}).get("pipeline_log") or []:
            all_logs.append(item)
        for item in ((final_c or {}).get("job") or {}).get("log") or []:
            all_logs.append(item)
        # also texts in outputs
        outs = ((final_c or {}).get("job") or {}).get("outputs") or []
        texts = []
        for o in outs:
            for t in o.get("texts") or []:
                texts.append(t)
        blob = "\n".join([str(x.get("text","")) if isinstance(x, dict) else str(x) for x in all_logs] + texts)
        used_clips = ("clips" in blob.lower() or "真视频" in blob or "clip" in blob.lower()) and ("ken" not in blob.lower() or "优先" in blob or "clips/" in blob)
        # stronger: look for plan lines
        clip_hits = [ln for ln in blob.splitlines() if "clip" in ln.lower() or "真" in ln or "Ken" in ln or "ken burns" in ln.lower() or "合成" in ln]
        compose_mp4_exists = compose_mp4.exists()
        compose_size = compose_mp4.stat().st_size if compose_mp4_exists else 0
        compose_mtime = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(compose_mp4.stat().st_mtime)) if compose_mp4_exists else None
        step("compose_result",
             pipeline_state=(final_c or {}).get("pipeline_state"),
             errors=(final_c or {}).get("job_errors"),
             mp4_exists=compose_mp4_exists,
             mp4_size=compose_size,
             mp4_mtime=compose_mtime,
             clip_hint_lines=clip_hits[:40],
             texts_head=[t[:300] for t in texts[:5]])
        compose_ok = ((final_c or {}).get("pipeline_state") == "done"
                      and compose_mp4_exists and compose_size > 10000
                      and not (final_c or {}).get("job_errors"))

log["ok"] = bool(zone2_ok and compose_ok and uploaded)
log["zone2_ok"] = zone2_ok
log["compose_ok"] = compose_ok
log["sync_ok"] = len(uploaded) == 4
log["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
OUT.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
print("FINAL", json.dumps({k: log[k] for k in ("ok","zone2_ok","compose_ok","sync_ok","finished")}, ensure_ascii=False))
