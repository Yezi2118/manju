#!/bin/bash
# A-stack resume v3 — data-disk aware; resume incomplete Wan/IPA/LoRA
LOG=/tmp/install_a_stack_v3.log
exec >>"$LOG" 2>&1
echo "START_V3 $(date -Iseconds)"
set +e

# Detect data disk: prefer explicit env, then largest non-system mount with free space
detect_data_root() {
  if [ -n "$XG_DATA_ROOT" ] && [ -d "$XG_DATA_ROOT" ]; then echo "$XG_DATA_ROOT"; return; fi
  for cand in /root/data /data /root/autodl-tmp /autodl-tmp /workspace /mnt/data; do
    if [ -d "$cand" ] && touch "$cand/.wtest" 2>/dev/null; then rm -f "$cand/.wtest"; echo "$cand"; return; fi
  done
  # fall back: largest writable mount under /root excluding overlay quirks — keep packs under Comfy but flag
  echo ""
}
DATA_ROOT="$(detect_data_root)"
echo "DATA_ROOT='$DATA_ROOT'"
df -h | head -20

if [ -n "$DATA_ROOT" ]; then
  PACK="$DATA_ROOT/comfy_packs"
else
  PACK=/root/ComfyUI/models/_packs
  echo "WARN_NO_DATA_DISK using $PACK (may inflate system/image)"
fi
COMFY=/root/ComfyUI
mkdir -p "$PACK"/{checkpoints,loras,ipadapter,clip_vision,diffusion_models,vae,text_encoders,styles}
mkdir -p "$COMFY"/models/{checkpoints,loras,ipadapter,clip_vision,diffusion_models,vae,text_encoders}
# keep stable alias for local tooling
mkdir -p /root/ComfyUI/models
ln -sfn "$PACK" /root/ComfyUI/models/_packs
echo "PACK=$PACK"

source /root/miniconda3/etc/profile.d/conda.sh 2>/dev/null
conda activate comfyui 2>/dev/null
pip install -q modelscope huggingface_hub 2>&1 | tail -3

python <<PY
import os, shutil, traceback, json
from pathlib import Path
PACK = Path(os.environ.get("PACK_OVERRIDE") or "$PACK")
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
        except Exception:
            pass
    try:
        dst.symlink_to(src); print("SYMLINK", dst, "->", src)
    except Exception:
        shutil.copy2(src, dst); print("COPY", dst)
    return True

def size_ok(p: Path, min_bytes=1_000_000):
    return p.exists() and p.stat().st_size >= min_bytes

def gather_partial(name_hint: str):
    # find incomplete downloads under modelscope cache / nested split_files
    hits=[]
    for root in [PACK, Path.home()/".cache"/"modelscope", Path("/root/.cache/modelscope"), Path("/tmp")]:
        if not root.exists(): continue
        for p in root.rglob("*"):
            if p.is_file() and name_hint in p.name:
                hits.append(p)
    return hits

def dl_ms(repo, file_path, dest: Path, min_bytes=1_000_000):
    if size_ok(dest, min_bytes):
        print("SKIP", dest.name, dest.stat().st_size); return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    # resume: if nested copy already big enough, promote
    base = Path(file_path).name
    for p in gather_partial(base):
        try:
            if p.stat().st_size >= min_bytes and p.resolve() != dest.resolve():
                print("PROMOTE", p, p.stat().st_size)
                if dest.exists() or dest.is_symlink():
                    try: dest.unlink()
                    except Exception: pass
                try: shutil.move(str(p), str(dest))
                except Exception: shutil.copy2(p, dest)
                if size_ok(dest, min_bytes):
                    return True
        except Exception as e:
            print("PROMOTE_FAIL", e)
    try:
        from modelscope.hub.file_download import model_file_download
        # force cache into PACK to avoid system fill
        cache_dir = str(PACK / "_ms_cache")
        os.makedirs(cache_dir, exist_ok=True)
        os.environ["MODELSCOPE_CACHE"] = cache_dir
        p = model_file_download(model_id=repo, file_path=file_path, local_dir=str(dest.parent), cache_dir=cache_dir)
        p = Path(p)
        print("MS_GOT", p, p.stat().st_size if p.exists() else 0)
        if p.resolve() != dest.resolve() and p.exists():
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
        print("MS_FAIL", repo, file_path, type(e).__name__, str(e)[:240])
        traceback.print_exc()
        return False

def dl_hf(repo, file_path, dest: Path, min_bytes=1_000_000):
    if size_ok(dest, min_bytes):
        print("SKIP_HF", dest.name, dest.stat().st_size); return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        from huggingface_hub import hf_hub_download
        cache_dir = str(PACK / "_hf_cache")
        os.makedirs(cache_dir, exist_ok=True)
        p = hf_hub_download(repo_id=repo, filename=file_path, local_dir=str(dest.parent), cache_dir=cache_dir)
        p = Path(p)
        print("HF_GOT", p)
        if p.resolve() != dest.resolve() and p.exists():
            if dest.exists() or dest.is_symlink():
                try: dest.unlink()
                except Exception: pass
            try: p.rename(dest)
            except Exception:
                try: dest.symlink_to(p)
                except Exception: shutil.copy2(p, dest)
        print("HF_OK", dest.name, dest.stat().st_size if dest.exists() else 0)
        return size_ok(dest, min_bytes)
    except Exception as e:
        print("HF_FAIL", repo, file_path, type(e).__name__, str(e)[:240])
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

dest = PACK/"checkpoints"/"waiIllustriousSDXL_v160.safetensors"
ok = size_ok(dest, 2_000_000_000) or dl_ms("QWQ114514123/WAI-illustrious-SDXL-v16", "waiIllustriousSDXL_v160.safetensors", dest, 2_000_000_000)
if not ok: ok = dl_hf("yufusoft/WAI-illustrious-SDXL", "waiIllustriousSDXL_v160.safetensors", dest, 2_000_000_000)
results["wai_ckpt"] = ok
if ok: ensure_link(dest, COMFY/"checkpoints"/dest.name)

wan_files = [
 ("wan_unet", "Comfy-Org/Wan_2.2_ComfyUI_Repackaged", "split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors", PACK/"diffusion_models"/"wan2.2_ti2v_5B_fp16.safetensors", COMFY/"diffusion_models"/"wan2.2_ti2v_5B_fp16.safetensors", 5_000_000_000),
 ("wan_vae", "Comfy-Org/Wan_2.2_ComfyUI_Repackaged", "split_files/vae/wan2.2_vae.safetensors", PACK/"vae"/"wan2.2_vae.safetensors", COMFY/"vae"/"wan2.2_vae.safetensors", 100_000_000),
 ("wan_te", "Comfy-Org/Wan_2.1_ComfyUI_repackaged", "split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors", PACK/"text_encoders"/"umt5_xxl_fp8_e4m3fn_scaled.safetensors", COMFY/"text_encoders"/"umt5_xxl_fp8_e4m3fn_scaled.safetensors", 2_000_000_000),
]
for key, repo, fp, dest, link, mn in wan_files:
    ok = dl_ms(repo, fp, dest, mn)
    if not ok: ok = dl_hf(repo, fp, dest, mn)
    results[key] = ok
    if ok: ensure_link(dest, link)

ipa = PACK/"ipadapter"/"ip-adapter-plus_sdxl_vit-h.safetensors"
ok = dl_ms("AI-ModelScope/IP-Adapter", "sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors", ipa, 100_000_000)
if not ok: ok = dl_hf("h94/IP-Adapter", "sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors", ipa, 100_000_000)
if not ok: ok = dl_url("https://huggingface.co/h94/IP-Adapter/resolve/main/sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors", ipa, 100_000_000)
results["ipa_plus"] = ok
if ok: ensure_link(ipa, COMFY/"ipadapter"/ipa.name)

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
if ok: ensure_link(cv, COMFY/"clip_vision"/cv.name)

face = PACK/"ipadapter"/"ip-adapter-faceid-plusv2_sdxl.bin"
ok = dl_hf("h94/IP-Adapter-FaceID", "ip-adapter-faceid-plusv2_sdxl.bin", face, 500_000_000)
if not ok: ok = dl_url("https://huggingface.co/h94/IP-Adapter-FaceID/resolve/main/ip-adapter-faceid-plusv2_sdxl.bin", face, 500_000_000)
results["faceid"] = ok
if ok: ensure_link(face, COMFY/"ipadapter"/face.name)

lora1 = PACK/"loras"/"hanfu_illustrious_V1.0.safetensors"
ok = dl_hf("bolero537/hanfu_illustrious", "hanfu_illustrious_V1.0.safetensors", lora1, 10_000_000)
if not ok: ok = dl_url("https://huggingface.co/datasets/nsms556/model_mirror/resolve/main/hanfu_illustrious_V1.0.safetensors", lora1, 10_000_000)
results["lora_hanfu"] = ok
if ok: ensure_link(lora1, COMFY/"loras"/lora1.name)

lora2 = PACK/"loras"/"traditional_chinese_clothes_sdxl.safetensors"
ok = dl_hf("DeadlyStruggle/TraditionalChineseClothesSDXL", "TraditionalChineseClothesSDXL.safetensors", lora2, 10_000_000)
if not ok: ok = dl_url("https://civitai.com/api/download/models/1282253", lora2, 10_000_000)
results["lora_tcc"] = ok
if ok: ensure_link(lora2, COMFY/"loras"/lora2.name)

print("RESULTS", results)
json.dump(results, open(PACK/"styles"/"download_results.json","w"), indent=2)

presets={
 "version":1,
 "base_image_policy":"private_from_public_comfy_env_nodes_only__weights_on_data_pack",
 "data_pack_root":str(PACK),
 "data_root_detected":"$DATA_ROOT",
 "note":"Do not bake multi-style ckpt/lora into image; switch presets only. Weights on data disk; Comfy uses symlinks.",
 "presets":{
  "古言甜宠":{"ckpt":"waiIllustriousSDXL_v160.safetensors","loras":[{"name":"hanfu_illustrious_V1.0.safetensors","strength":0.7,"trigger":"hanfu, long sleeves, hair ornament"}],"ipadapter":{"model":"ip-adapter-plus_sdxl_vit-h.safetensors","clip_vision":"CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors","weight_char":0.85,"weight_scene":0.55,"easy_preset":"PLUS (high strength)"},"faceid":{"model":"ip-adapter-faceid-plusv2_sdxl.bin","enabled_if_present":True},"i2v_engine":"wan22_5b","i2v_model":"wan2.2_ti2v_5B_fp16.safetensors","i2v_vae":"wan2.2_vae.safetensors","i2v_te":"umt5_xxl_fp8_e4m3fn_scaled.safetensors","style_preset_ui":"国漫厚涂","genre_hints":["古言甜宠","古装","穿越"]},
  "国风偏写实":{"ckpt":"waiIllustriousSDXL_v160.safetensors","loras":[{"name":"traditional_chinese_clothes_sdxl.safetensors","strength":0.65,"trigger":"traditional chinese clothes, hanfu"}],"ipadapter":{"model":"ip-adapter-plus_sdxl_vit-h.safetensors","clip_vision":"CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors","weight_char":0.8,"weight_scene":0.6,"easy_preset":"PLUS (high strength)"},"i2v_engine":"wan22_5b","i2v_model":"wan2.2_ti2v_5B_fp16.safetensors","i2v_vae":"wan2.2_vae.safetensors","i2v_te":"umt5_xxl_fp8_e4m3fn_scaled.safetensors","style_preset_ui":"美漫写实","genre_hints":["国风","历史","写实"]},
  "二次元半厚涂":{"ckpt":"waiIllustriousSDXL_v160.safetensors","loras":[{"name":"hanfu_illustrious_V1.0.safetensors","strength":0.55,"trigger":"hanfu"}],"ipadapter":{"model":"ip-adapter-plus_sdxl_vit-h.safetensors","clip_vision":"CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors","weight_char":0.75,"weight_scene":0.45,"easy_preset":"PLUS (high strength)"},"i2v_engine":"wan22_5b","i2v_model":"wan2.2_ti2v_5B_fp16.safetensors","i2v_vae":"wan2.2_vae.safetensors","i2v_te":"umt5_xxl_fp8_e4m3fn_scaled.safetensors","style_preset_ui":"国漫厚涂","genre_hints":["二次元","半厚涂","国漫"]}
 }
}
(PACK/"styles").mkdir(parents=True, exist_ok=True)
json.dump(presets, open(PACK/"styles"/"presets.json","w",encoding="utf-8"), ensure_ascii=False, indent=2)
print("PRESETS_OK", PACK/"styles"/"presets.json")
print("DONE_PY")
PY

echo "=== SUMMARY ==="
du -sh "$PACK" "$PACK"/* 2>/dev/null
find "$PACK" -type f -printf '%s\t%p\n' 2>/dev/null | sort -n | tail -30
ls -lah "$COMFY/models/checkpoints" "$COMFY/models/loras" "$COMFY/models/ipadapter" "$COMFY/models/clip_vision" "$COMFY/models/diffusion_models" "$COMFY/models/vae" "$COMFY/models/text_encoders" 2>/dev/null | sed -n '1,160p'
echo "DONE_V3 $(date -Iseconds)"
