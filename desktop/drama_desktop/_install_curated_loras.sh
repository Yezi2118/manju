#!/bin/bash
# Install curated LoRAs onto xg-data packs (NO auto cloud boot from desktop).
# Usage on cloud shell after instance is already running:
#   bash /root/xg-data/drama_desktop/_install_curated_loras.sh
#   INSTALL_LARGE=1 bash ...   # also fetch ~400MB+ files
#   INSTALL_CATALOG=1 bash ... # also fetch catalog_only (e.g. 870MB cinematic-lite)
LOG=/tmp/install_curated_loras.log
exec >"$LOG" 2>&1
echo "START $(date -Iseconds)"
set +e
PACK=/root/xg-data/comfy_packs
COMFY=/root/ComfyUI/models
mkdir -p "$PACK/loras" "$COMFY/loras"
# Prefer JSON next to this script or drama_desktop data
JSON=""
for c in \
  "$(dirname "$0")/data/curated_loras.json" \
  /root/xg-data/drama_desktop/data/curated_loras.json \
  /root/xg-data/drama_prompts/../drama_desktop/data/curated_loras.json
 do
  [ -f "$c" ] && JSON="$c" && break
done
echo "JSON=$JSON"
if [ -z "$JSON" ]; then echo "NO_JSON"; exit 2; fi
source /root/miniconda3/etc/profile.d/conda.sh 2>/dev/null
conda activate comfyui 2>/dev/null
export INSTALL_LARGE="${INSTALL_LARGE:-0}"
export INSTALL_CATALOG="${INSTALL_CATALOG:-0}"
python <<'PY'
import json, os, shutil, urllib.request
from pathlib import Path
PACK=Path('/root/xg-data/comfy_packs/loras')
COMFY=Path('/root/ComfyUI/models/loras')
PACK.mkdir(parents=True, exist_ok=True)
COMFY.mkdir(parents=True, exist_ok=True)
json_path=os.environ.get('CURATED_JSON') or ''
cands=[]
for c in [
  json_path,
  '/root/xg-data/drama_desktop/data/curated_loras.json',
  str(Path(__file__).resolve().parent/'data'/'curated_loras.json') if '__file__' in dir() else '',
]:
    pass
# re-resolve from bash-exported env via open known paths
paths=[
  '/root/xg-data/drama_desktop/data/curated_loras.json',
  '/workspace/drama_desktop/data/curated_loras.json',
]
doc=None
for p in paths:
    if Path(p).exists():
        doc=json.loads(Path(p).read_text(encoding='utf-8'))
        print('LOADED', p); break
if not doc:
    # try relative to packs
    for p in Path('/root/xg-data').rglob('curated_loras.json'):
        try:
            doc=json.loads(p.read_text(encoding='utf-8')); print('LOADED', p); break
        except Exception: continue
if not doc:
    print('FAIL no curated_loras.json'); raise SystemExit(2)

large=os.environ.get('INSTALL_LARGE','0')=='1'
catalog=os.environ.get('INSTALL_CATALOG','0')=='1'
items=doc.get('items') or []

def size_ok(p, n=5_000_000):
    return p.exists() and p.stat().st_size>=n

def ensure_link(src,dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        try:
            if dst.resolve()==src.resolve():
                print('LINK_OK', dst.name); return
            dst.unlink()
        except Exception: pass
    try: dst.symlink_to(src); print('SYMLINK', dst.name)
    except Exception: shutil.copy2(src,dst); print('COPY', dst.name)

def dl(url, dest, min_bytes):
    tmp=dest.with_suffix(dest.suffix+'.part')
    try:
        print('URL', url)
        req=urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0 (compatible; DramaDesktop/1.0)","Accept":"*/*"})
        with urllib.request.urlopen(req, timeout=600) as resp, open(tmp,"wb") as out:
            while True:
                chunk=resp.read(1024*1024)
                if not chunk: break
                out.write(chunk)
        sz=tmp.stat().st_size
        print('GOT', sz)
        if sz>=min_bytes:
            tmp.rename(dest); return True
        print('TOO_SMALL'); tmp.unlink(missing_ok=True)
    except Exception as e:
        print('URL_FAIL', type(e).__name__, str(e)[:180])
        try: tmp.unlink(missing_ok=True)
        except Exception: pass
    return False

def dl_hf(repo, file_path, dest, min_bytes):
    try:
        from huggingface_hub import hf_hub_download
        p=Path(hf_hub_download(repo_id=repo, filename=file_path, local_dir=str(dest.parent)))
        if p.exists() and p.resolve()!=dest.resolve():
            if dest.exists(): dest.unlink()
            try: p.rename(dest)
            except Exception: shutil.copy2(p, dest)
        return size_ok(dest, min_bytes)
    except Exception as e:
        print('HF_FAIL', repo, type(e).__name__, str(e)[:160]); return False

results={}
for it in items:
    if not isinstance(it, dict): continue
    pri=str(it.get('install_priority') or 'optional')
    if pri=='catalog_only' and not catalog:
        print('SKIP_CATALOG', it.get('id')); results[it.get('id')]='skipped_catalog'; continue
    if pri=='large' and not large:
        print('SKIP_LARGE', it.get('id')); results[it.get('id')]='skipped_large'; continue
    if pri not in ('core','recommended','optional','large','catalog_only'):
        print('SKIP_PRI', it.get('id'), pri); continue
    fname=str(it.get('file') or '').strip()
    if not fname: continue
    dest=PACK/fname
    min_b=max(1_000_000, int(float(it.get('size_mb') or 5)*1024*1024*0.5))
    if size_ok(dest, min_b):
        print('SKIP_EXIST', fname, dest.stat().st_size)
        ensure_link(dest, COMFY/fname)
        results[it.get('id')]='exists'; continue
    ok=False
    # HF mirror first if download_url looks like hf
    urls=[]
    for u in [it.get('download_url')] + list(it.get('alt_urls') or []):
        if u and u not in urls: urls.append(u)
    # special-case add-detail HF repo
    if fname=='add-detail-xl.safetensors' and not ok:
        ok=dl_hf('LyliaEngine/add-detail-xl','add-detail-xl.safetensors', dest, min_b)
    if not ok:
        for u in urls:
            # if source_file rename after download of civitai default name
            src_name=it.get('source_file')
            if src_name and src_name!=fname:
                tmp_named=PACK/src_name
                if dl(u, tmp_named, min_b):
                    if dest.exists(): dest.unlink()
                    tmp_named.rename(dest); ok=True; break
            else:
                if dl(u, dest, min_b):
                    ok=True; break
    print('ITEM', it.get('id'), 'OK' if ok else 'FAIL', dest.stat().st_size if dest.exists() else 0)
    if ok:
        ensure_link(dest, COMFY/fname)
        results[it.get('id')]='ok'
    else:
        results[it.get('id')]='fail'
print('RESULTS', json.dumps(results, ensure_ascii=False))
print('DONE')
PY
ls -lah "$PACK/loras" | sed -n '1,80p'
echo DONE_CURATED $(date -Iseconds)
