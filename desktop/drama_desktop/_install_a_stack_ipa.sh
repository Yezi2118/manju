#!/bin/bash
LOG=/tmp/install_a_stack_ipa.log
exec >"$LOG" 2>&1
echo "START_IPA $(date -Iseconds)"
set +e
PACK=/root/xg-data/comfy_packs
COMFY=/root/ComfyUI
mkdir -p "$PACK"/{checkpoints,loras,ipadapter,clip_vision,diffusion_models,vae,text_encoders,styles,_hf_cache,_ms_cache}
mkdir -p "$COMFY"/models/{checkpoints,loras,ipadapter,clip_vision,diffusion_models,vae,text_encoders}
ln -sfn "$PACK" /root/ComfyUI/models/_packs_xg
# keep legacy alias if _packs is empty-ish dirs; do not destroy WAI link
echo "PACK=$PACK"
df -h "$PACK" / | head -5
# remove broken RO incomplete wan symlink that blocks MS resume (leave HF cache alone)
INC=/root/ComfyUI/models/_packs/diffusion_models/split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors.incomplete
if [ -L "$INC" ]; then
  echo "REMOVE_RO_INCOMPLETE_LINK $INC -> $(readlink "$INC")"
  rm -f "$INC"
fi

source /root/miniconda3/etc/profile.d/conda.sh 2>/dev/null
conda activate comfyui 2>/dev/null
export HF_HOME="$PACK/_hf_cache"
export MODELSCOPE_CACHE="$PACK/_ms_cache"
pip install -q modelscope huggingface_hub 2>&1 | tail -3

python <<'PY'
import os, shutil, traceback, json
from pathlib import Path
PACK = Path("/root/xg-data/comfy_packs")
COMFY = Path("/root/ComfyUI/models")
print("PY_PACK", PACK)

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
        return p.exists() and (not p.is_symlink() or p.resolve().exists()) and p.stat().st_size >= min_bytes
    except Exception:
        return False

def dl_ms(repo, file_path, dest: Path, min_bytes=1_000_000):
    if size_ok(dest, min_bytes):
        print("SKIP", dest.name, dest.stat().st_size); return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        from modelscope.hub.file_download import model_file_download
        p = model_file_download(model_id=repo, file_path=file_path, local_dir=str(dest.parent))
        p = Path(p)
        print("MS_GOT", p, p.stat().st_size if p.exists() else 0)
        if p.resolve() != dest.resolve():
            if dest.exists() or dest.is_symlink():
                try: dest.unlink()
                except Exception: pass
            if p.exists():
                try: p.rename(dest)
                except Exception:
                    try: dest.symlink_to(p)
                    except Exception: shutil.copy2(p, dest)
        print("MS_OK", dest.name, dest.stat().st_size)
        return size_ok(dest, min_bytes)
    except Exception as e:
        print("MS_FAIL", repo, file_path, type(e).__name__, str(e)[:240])
        traceback.print_exc()
        return False

def dl_hf(repo, file_path, dest: Path, min_bytes=1_000_000):
    if size_ok(dest, min_bytes):
        print("SKIP_HF", dest.name, dest.stat().st_size); return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        from huggingface_hub import hf_hub_download
        p = hf_hub_download(repo_id=repo, filename=file_path, local_dir=str(dest.parent))
        p = Path(p)
        print("HF_GOT", p, p.stat().st_size if p.exists() else 0)
        if p.resolve() != dest.resolve():
            if dest.exists() or dest.is_symlink():
                try: dest.unlink()
                except Exception: pass
            try: p.rename(dest)
            except Exception:
                try: dest.symlink_to(p)
                except Exception: shutil.copy2(p, dest)
        print("HF_OK", dest.name, dest.stat().st_size)
        return size_ok(dest, min_bytes)
    except Exception as e:
        print("HF_FAIL", repo, file_path, type(e).__name__, str(e)[:240])
        traceback.print_exc()
        return False

def dl_url(url, dest: Path, min_bytes=1_000_000):
    if size_ok(dest, min_bytes):
        print("SKIP_URL", dest.name); return True
    import urllib.request
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        print("URL", url)
        urllib.request.urlretrieve(url, tmp)
        tmp.rename(dest)
        print("URL_OK", dest.name, dest.stat().st_size)
        return size_ok(dest, min_bytes)
    except Exception as e:
        print("URL_FAIL", type(e).__name__, str(e)[:200])
        try: tmp.unlink()
        except Exception: pass
        return False

results = {}

# 0) ensure WAI still linked from existing packs if present
wai_candidates = [
    Path("/root/ComfyUI/models/checkpoints/waiIllustriousSDXL_v160.safetensors"),
    Path("/root/ComfyUI/models/_packs/checkpoints/waiIllustriousSDXL_v160.safetensors"),
]
for c in wai_candidates:
    if c.exists():
        print("WAI_PRESENT", c, "size", c.stat().st_size)
        results["wai_ckpt"] = True
        break
else:
    results["wai_ckpt"] = False

# 1) IPA Plus SDXL
ipa = PACK/"ipadapter"/"ip-adapter-plus_sdxl_vit-h.safetensors"
ok = dl_ms("AI-ModelScope/IP-Adapter", "sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors", ipa, 100_000_000)
if not ok:
    ok = dl_hf("h94/IP-Adapter", "sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors", ipa, 100_000_000)
if not ok:
    ok = dl_url("https://huggingface.co/h94/IP-Adapter/resolve/main/sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors", ipa, 100_000_000)
results["ipa_plus"] = ok
if ok:
    ensure_link(ipa, COMFY/"ipadapter"/ipa.name)

# 2) CLIP ViT-H
cv = PACK/"clip_vision"/"CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"
tmp = PACK/"clip_vision"/"model.safetensors"
ok = False
if size_ok(cv, 1_000_000_000):
    ok = True
else:
    ok = dl_hf("h94/IP-Adapter", "models/image_encoder/model.safetensors", tmp, 1_000_000_000)
    if ok:
        if cv.exists() or cv.is_symlink():
            try: cv.unlink()
            except Exception: pass
        try: tmp.rename(cv)
        except Exception: shutil.copy2(tmp, cv)
if not ok:
    ok = dl_url("https://huggingface.co/h94/IP-Adapter/resolve/main/models/image_encoder/model.safetensors", cv, 1_000_000_000)
results["clip_vit_h"] = ok
if ok:
    ensure_link(cv, COMFY/"clip_vision"/cv.name)

# 3) hanfu LoRA
lora1 = PACK/"loras"/"hanfu_illustrious_V1.0.safetensors"
ok = dl_hf("bolero537/hanfu_illustrious", "hanfu_illustrious_V1.0.safetensors", lora1, 10_000_000)
if not ok:
    ok = dl_url("https://huggingface.co/datasets/nsms556/model_mirror/resolve/main/hanfu_illustrious_V1.0.safetensors", lora1, 10_000_000)
results["lora_hanfu"] = ok
if ok:
    ensure_link(lora1, COMFY/"loras"/lora1.name)

print("RESULTS", results)
json.dump(results, open(PACK/"styles"/"download_results_ipa.json","w"), indent=2)
print("DONE_PY")
PY

echo "=== SUMMARY ==="
du -sh "$PACK" "$PACK"/* 2>/dev/null
ls -lah "$COMFY/models/ipadapter" "$COMFY/models/clip_vision" "$COMFY/models/loras" "$COMFY/models/checkpoints" 2>/dev/null | sed -n '1,120p'
echo "DONE_IPA $(date -Iseconds)"
