#!/bin/bash
# Install Hanfu LoRA + Wan2.2-5B trio into writable xg-data packs; link into Comfy.
LOG=/tmp/install_hanfu_wan.log
exec >"$LOG" 2>&1
echo "START_HANFU_WAN $(date -Iseconds)"
set +e
PACK=/root/xg-data/comfy_packs
COMFY=/root/ComfyUI
mkdir -p "$PACK"/{checkpoints,loras,ipadapter,clip_vision,diffusion_models,vae,text_encoders,styles,_hf_cache,_ms_cache}
mkdir -p "$COMFY"/models/{checkpoints,loras,ipadapter,clip_vision,diffusion_models,vae,text_encoders}
ln -sfn "$PACK" /root/ComfyUI/models/_packs_xg
echo "PACK=$PACK"
df -h "$PACK" / | head -8

# Carefully remove RO incomplete wan symlinks that block resume (do not touch real files)
while IFS= read -r -d '' p; do
  if [ -L "$p" ]; then
    tgt=$(readlink "$p" || true)
    case "$tgt" in
      /.xgcos/*|/.xgcos/.links/*)
        echo "REMOVE_RO_INCOMPLETE $p -> $tgt"
        rm -f "$p"
        ;;
      *)
        echo "KEEP_INCOMPLETE_NON_XGCOS $p -> $tgt"
        ;;
    esac
  fi
done < <(find /root/ComfyUI/models /root/xg-data/comfy_packs -iname '*wan*.incomplete' -print0 2>/dev/null)

source /root/miniconda3/etc/profile.d/conda.sh 2>/dev/null
conda activate comfyui 2>/dev/null
export HF_HOME="$PACK/_hf_cache"
export MODELSCOPE_CACHE="$PACK/_ms_cache"
export HF_ENDPOINT="${HF_ENDPOINT:-https://hf-mirror.com}"
pip install -q modelscope huggingface_hub 2>&1 | tail -5
python -c "import modelscope, huggingface_hub; print('MS', modelscope.__version__, 'HF', huggingface_hub.__version__)"

python <<'PY'
import os, shutil, traceback, json, urllib.request
from pathlib import Path

PACK = Path("/root/xg-data/comfy_packs")
COMFY = Path("/root/ComfyUI/models")
results = {}

def ensure_link(src: Path, dst: Path):
    if not src.exists():
        print("MISSING_SRC", src); return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        try:
            if dst.resolve() == src.resolve():
                print("LINK_OK", dst.name); return True
            dst.unlink()
        except Exception as e:
            print("UNLINK_FAIL", dst, e)
    try:
        dst.symlink_to(src); print("SYMLINK", dst, "->", src)
    except Exception:
        shutil.copy2(src, dst); print("COPY", dst)
    return True

def size_ok(p: Path, min_bytes=1_000_000):
    try:
        return p.exists() and p.stat().st_size >= min_bytes
    except Exception:
        return False

def clear_ro_symlink(dest: Path):
    if dest.is_symlink():
        tgt = os.readlink(dest)
        print("DEST_IS_SYMLINK", dest, "->", tgt)
        if str(tgt).startswith("/.xgcos"):
            dest.unlink(); print("REMOVED_XGCOS_LINK", dest)
            return
        # also remove incomplete-style links that are not writable
        try:
            open(dest, "ab").close()
        except OSError as e:
            print("DEST_NOT_WRITABLE_UNLINK", e)
            dest.unlink()

def dl_ms(repo, file_path, dest: Path, min_bytes=1_000_000):
    if size_ok(dest, min_bytes):
        print("SKIP_MS", dest.name, dest.stat().st_size); return True
    clear_ro_symlink(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    # remove stale .incomplete next to dest if RO symlink
    inc = Path(str(dest) + ".incomplete")
    clear_ro_symlink(inc)
    # also nested split_files leftovers under dest.parent
    for p in dest.parent.rglob(dest.name + ".incomplete"):
        clear_ro_symlink(p)
    try:
        from modelscope.hub.file_download import model_file_download
        p = model_file_download(model_id=repo, file_path=file_path, local_dir=str(dest.parent), cache_dir=str(PACK/"_ms_cache"))
        p = Path(p)
        print("MS_GOT", p, p.stat().st_size if p.exists() else 0)
        if p.exists() and p.resolve() != dest.resolve():
            if dest.exists() or dest.is_symlink():
                try: dest.unlink()
                except Exception: pass
            try: p.rename(dest)
            except Exception:
                try: dest.symlink_to(p)
                except Exception: shutil.copy2(p, dest)
        print("MS_OK", dest.name, dest.stat().st_size if dest.exists() else 0)
        return size_ok(dest, min_bytes)
    except Exception as e:
        print("MS_FAIL", repo, file_path, type(e).__name__, str(e)[:300])
        traceback.print_exc()
        return False

def dl_hf(repo, file_path, dest: Path, min_bytes=1_000_000, endpoint=None):
    if size_ok(dest, min_bytes):
        print("SKIP_HF", dest.name, dest.stat().st_size); return True
    clear_ro_symlink(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        if endpoint:
            os.environ["HF_ENDPOINT"] = endpoint
        from huggingface_hub import hf_hub_download
        p = hf_hub_download(repo_id=repo, filename=file_path, local_dir=str(dest.parent))
        p = Path(p)
        print("HF_GOT", endpoint or "default", p, p.stat().st_size if p.exists() else 0)
        if p.exists() and p.resolve() != dest.resolve():
            if dest.exists() or dest.is_symlink():
                try: dest.unlink()
                except Exception: pass
            try: p.rename(dest)
            except Exception:
                try: dest.symlink_to(p)
                except Exception: shutil.copy2(p, dest)
        return size_ok(dest, min_bytes)
    except Exception as e:
        print("HF_FAIL", endpoint or "default", repo, type(e).__name__, str(e)[:240])
        return False

def dl_url(url, dest: Path, min_bytes=1_000_000):
    if size_ok(dest, min_bytes):
        print("SKIP_URL", dest.name); return True
    clear_ro_symlink(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(dest) + ".part")
    try:
        print("URL", url)
        req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=180) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        sz = tmp.stat().st_size
        print("URL_GOT", sz)
        if sz >= min_bytes:
            if dest.exists() or dest.is_symlink():
                try: dest.unlink()
                except Exception: pass
            tmp.rename(dest)
            return True
        tmp.unlink(missing_ok=True)
        return False
    except Exception as e:
        print("URL_FAIL", type(e).__name__, str(e)[:240])
        try: tmp.unlink()
        except Exception: pass
        return False

# -------- 1) Hanfu LoRA --------
lora = PACK/"loras"/"hanfu_illustrious_V1.0.safetensors"
# prefer staged upload if present
staged = Path("/tmp/hanfu_illustrious_V1.0.safetensors")
ok = False
if size_ok(staged, 10_000_000):
    print("USE_STAGED", staged.stat().st_size)
    shutil.copy2(staged, lora); ok = True
if not ok:
    # HF mirrors (community reupload)
    for ep in ["https://hf-mirror.com", "https://huggingface.co"]:
        if dl_hf("75dhsx/bolero537", "hanfu_illustrious_V1.0.safetensors", lora, 10_000_000, endpoint=ep):
            ok = True; break
if not ok:
    ok = dl_hf("bolero537/hanfu_illustrious", "hanfu_illustrious_V1.0.safetensors", lora, 10_000_000, endpoint="https://hf-mirror.com")
if not ok:
    for u in [
        "https://hf-mirror.com/75dhsx/bolero537/resolve/main/hanfu_illustrious_V1.0.safetensors",
        "https://huggingface.co/75dhsx/bolero537/resolve/main/hanfu_illustrious_V1.0.safetensors",
        "https://www.modelscope.cn/models/75dhsx/bolero537/resolve/master/hanfu_illustrious_V1.0.safetensors",
        "https://civitai.com/api/download/models/1013380",
        "https://civitai.com/api/download/models/1284617",
    ]:
        if dl_url(u, lora, 10_000_000):
            ok = True; break
results["lora_hanfu"] = bool(ok and size_ok(lora, 10_000_000))
if results["lora_hanfu"]:
    ensure_link(lora, COMFY/"loras"/lora.name)
print("HANFU_RESULT", results["lora_hanfu"], lora.stat().st_size if lora.exists() else 0)

# -------- 2) Wan2.2-5B trio via ModelScope --------
wan_files = [
    ("wan_unet", "Comfy-Org/Wan_2.2_ComfyUI_Repackaged", "split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors",
     PACK/"diffusion_models"/"wan2.2_ti2v_5B_fp16.safetensors", COMFY/"diffusion_models"/"wan2.2_ti2v_5B_fp16.safetensors", 5_000_000_000),
    ("wan_vae", "Comfy-Org/Wan_2.2_ComfyUI_Repackaged", "split_files/vae/wan2.2_vae.safetensors",
     PACK/"vae"/"wan2.2_vae.safetensors", COMFY/"vae"/"wan2.2_vae.safetensors", 100_000_000),
    ("wan_te", "Comfy-Org/Wan_2.2_ComfyUI_Repackaged", "split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
     PACK/"text_encoders"/"umt5_xxl_fp8_e4m3fn_scaled.safetensors", COMFY/"text_encoders"/"umt5_xxl_fp8_e4m3fn_scaled.safetensors", 2_000_000_000),
]
for key, repo, fp, dest, link, mn in wan_files:
    print("===", key, "BEGIN", dest)
    # avoid writing into nested split_files under packs by local_dir=parent then rename
    okw = dl_ms(repo, fp, dest, mn)
    if not okw:
        # fallback HF via mirror for same Comfy-Org paths
        okw = dl_hf("Comfy-Org/Wan_2.2_ComfyUI_Repackaged", fp, dest, mn, endpoint="https://hf-mirror.com")
    results[key] = bool(okw)
    if okw:
        ensure_link(dest, link)
    print("===", key, "END", results[key], dest.stat().st_size if dest.exists() else 0)

(PACK/"styles").mkdir(parents=True, exist_ok=True)
json.dump(results, open(PACK/"styles"/"download_results_hanfu_wan.json","w"), indent=2)
print("RESULTS", json.dumps(results))
print("DONE_PY")
PY

echo "===LS==="
ls -lah "$PACK/loras" "$PACK/diffusion_models" "$PACK/vae" "$PACK/text_encoders" 2>/dev/null
ls -lah "$COMFY/models/loras" "$COMFY/models/diffusion_models" "$COMFY/models/vae" "$COMFY/models/text_encoders" 2>/dev/null | sed -n '1,160p'
du -sh "$PACK" "$PACK"/* 2>/dev/null
echo "DONE_HANFU_WAN $(date -Iseconds)"
