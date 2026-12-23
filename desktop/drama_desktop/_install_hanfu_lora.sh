#!/bin/bash
LOG=/tmp/install_hanfu_lora.log
exec >"$LOG" 2>&1
echo "START $(date -Iseconds)"
set +e
PACK=/root/xg-data/comfy_packs
mkdir -p "$PACK/loras"
source /root/miniconda3/etc/profile.d/conda.sh; conda activate comfyui
python <<'PY'
from pathlib import Path
import shutil, traceback
PACK=Path('/root/xg-data/comfy_packs')
COMFY=Path('/root/ComfyUI/models')
dest=PACK/'loras'/'hanfu_illustrious_V1.0.safetensors'

def size_ok(p, n=10_000_000):
    return p.exists() and p.stat().st_size>=n

def ensure_link(src,dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        try:
            if dst.resolve()==src.resolve():
                print('LINK_OK', dst.name); return
            dst.unlink()
        except Exception: pass
    try: dst.symlink_to(src); print('SYMLINK', dst)
    except Exception: shutil.copy2(src,dst); print('COPY', dst)

if size_ok(dest):
    print('SKIP', dest.stat().st_size); ensure_link(dest, COMFY/'loras'/dest.name); raise SystemExit
ok=False
# ModelScope mirrors / civitai-ish
tries=[]
try:
    from modelscope.hub.file_download import model_file_download
    for repo, fp in [
        ('AI-ModelScope/hanfu_illustrious','hanfu_illustrious_V1.0.safetensors'),
        ('muse/hanfu_illustrious','hanfu_illustrious_V1.0.safetensors'),
    ]:
        try:
            p=Path(model_file_download(model_id=repo, file_path=fp, local_dir=str(dest.parent)))
            print('MS', repo, p, p.stat().st_size if p.exists() else 0)
            if p.exists() and p.resolve()!=dest.resolve():
                if dest.exists(): dest.unlink()
                try: p.rename(dest)
                except Exception: shutil.copy2(p,dest)
            if size_ok(dest): ok=True; break
        except Exception as e:
            print('MS_FAIL', repo, type(e).__name__, str(e)[:160])
except Exception as e:
    print('MS_IMPORT', e)

if not ok:
    import urllib.request
    urls=[
      'https://civitai.com/api/download/models/1284617',
      'https://hf-mirror.com/datasets/nsms556/model_mirror/resolve/main/hanfu_illustrious_V1.0.safetensors',
      'https://mirror.ghproxy.com/https://huggingface.co/datasets/nsms556/model_mirror/resolve/main/hanfu_illustrious_V1.0.safetensors',
    ]
    for u in urls:
        tmp=dest.with_suffix('.part')
        try:
            print('URL', u)
            urllib.request.urlretrieve(u, tmp)
            print('GOT', tmp.stat().st_size)
            if tmp.stat().st_size>=10_000_000:
                tmp.rename(dest); ok=True; break
            else:
                print('TOO_SMALL'); tmp.unlink()
        except Exception as e:
            print('URL_FAIL', type(e).__name__, str(e)[:180])
            try: tmp.unlink()
            except Exception: pass

# last resort: zero-byte not ok — create disabled placeholder note
print('OK', ok, 'SIZE', dest.stat().st_size if dest.exists() else 0)
if ok:
    ensure_link(dest, COMFY/'loras'/dest.name)
print('DONE')
PY
ls -lah "$PACK/loras" /root/ComfyUI/models/loras
echo DONE_LORA $(date -Iseconds)
