import subprocess

def sh(cmd, t=60):
    r = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=t)
    return r.stdout + r.stderr

dst_dir = "/root/ComfyUI/models/checkpoints"
sh("pkill -f 'curl.*animagine' 2>/dev/null; pkill -f 'dl_model' 2>/dev/null")
sh("rm -f %s/animagine-xl-3.1.safetensors*" % dst_dir)

print("=== huggingface_hub 是否可用 ===")
print(sh("source /root/miniconda3/etc/profile.d/conda.sh && conda activate comfyui && "
         "python -c 'import huggingface_hub; print(huggingface_hub.__version__)'"))

script = "/tmp/dl_hf.sh"
open(script, "w").write("""#!/bin/bash
source /root/miniconda3/etc/profile.d/conda.sh
conda activate comfyui
cd /root/ComfyUI
python - <<'PY' > /tmp/dl_model.log 2>&1
from huggingface_hub import hf_hub_download
import shutil, os
p = hf_hub_download(
    repo_id="cagliostrolab/animagine-xl-3.1",
    filename="animagine-xl-3.1.safetensors",
    local_dir="/root/ComfyUI/models/checkpoints",
)
print("DOWNLOADED", p)
print("SIZE", os.path.getsize(p))
PY
echo "EXIT=$?" >> /tmp/dl_model.log
""")
sh("chmod +x %s" % script)
sh("setsid nohup %s </dev/null >/dev/null 2>&1 &" % script)
sh("sleep 20")
print("=== 日志 ===")
print(sh("tail -5 /tmp/dl_model.log"))
print("=== 大小 ===")
print(sh("du -h %s/animagine-xl-3.1.safetensors* 2>/dev/null || echo 0" % dst_dir))
