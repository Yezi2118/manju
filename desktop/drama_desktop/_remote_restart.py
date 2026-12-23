import subprocess
import time

def sh(cmd, t=120):
    r = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=t)
    return r.stdout + r.stderr

print("=== 重启 ComfyUI ===")
# screen 会话名是 sd
print(sh("screen -S sd -X quit 2>&1 || true"))
time.sleep(3)
print(sh("screen -ls"))
print()
print("=== 重新拉起（与原命令一致）===")
start = ("screen -d -m -D -L -Logfile /tmp/sd.log -S sd bash -l -c "
         "'source /root/miniconda3/etc/profile.d/conda.sh && cd /root/ComfyUI/ && "
         "conda activate comfyui; python main.py --enable-cors-header --enable-manager "
         "--listen 0.0.0.0 --mmap-torch-files --disable-pinned-memory'")
print(sh(start))
time.sleep(20)
print("=== 启动日志（找 drama）===")
print(sh("grep -iE 'drama|IMPORT FAILED|Starting server' /tmp/sd.log | tail -25"))
