import subprocess

def sh(cmd):
    r = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=60)
    return r.stdout + r.stderr

print("=== drama 相关日志 ===")
print(sh("grep -iE 'drama|IMPORT FAILED' /tmp/sd.log | tail -20"))
print("=== 日志尾部 ===")
print(sh("tail -15 /tmp/sd.log"))
print("=== checkpoint 目录 ===")
print(sh("ls -la /root/ComfyUI/models/checkpoints/"))
