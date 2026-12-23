import subprocess

def sh(cmd, t=60):
    r = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=t)
    return r.stdout + r.stderr

sh("pkill -f dl_hf 2>/dev/null; pkill -f hf_hub_download 2>/dev/null")
dst = "/root/ComfyUI/models/checkpoints/animagine-xl-3.1.safetensors"

print("=== modelscope 实际文件探测 ===")
# 先用 HEAD 确认能不能拿到大文件
r = sh("curl -sSL -I --max-time 25 "
       "'https://www.modelscope.cn/models/cagliostrolab/animagine-xl-3.1/resolve/master/animagine-xl-3.1.safetensors' "
       "2>&1 | grep -iE 'HTTP/|content-length|content-type' | head -8", 45)
print(r.strip() or "(无)")
print()
print("=== 小范围实测下载（前 20MB，10 秒）===")
r = sh("timeout 20 curl -sS -L --max-time 15 -r 0-20000000 -o /tmp/probe.bin "
       "'https://www.modelscope.cn/models/cagliostrolab/animagine-xl-3.1/resolve/master/animagine-xl-3.1.safetensors' "
       "2>&1; ls -la /tmp/probe.bin 2>/dev/null", 40)
print(r.strip() or "(失败)")
