import subprocess, time

def sh(cmd, t=60):
    r = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=t)
    return r.stdout + r.stderr

dst_dir = "/root/ComfyUI/models/checkpoints"
for i in range(10):
    size = sh("du -sb %s/animagine-xl-3.1.safetensors 2>/dev/null | cut -f1 || echo 0" % dst_dir).strip()
    cached = sh("du -sb /root/.cache/huggingface 2>/dev/null | cut -f1 || echo 0").strip()
    log = sh("tail -1 /tmp/dl_model.log").strip()
    print("[%s] 目标=%.0fMB 缓存=%.0fMB | %s" % (
        time.strftime('%H:%M:%S'),
        int(size or 0)/1024**2, int(cached or 0)/1024**2, log[:60]))
    if "DOWNLOADED" in log or "EXIT=0" in log:
        print("✅ 完成")
        break
    time.sleep(12)
