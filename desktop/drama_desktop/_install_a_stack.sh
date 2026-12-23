#!/bin/bash
# A-stack install v2 — no set -e; log everything
LOG=/tmp/install_a_stack.log
exec >"$LOG" 2>&1
echo "START $(date -Iseconds)"
set +e
PACK=/root/ComfyUI/models/_packs
COMFY=/root/ComfyUI
mkdir -p "$PACK"/{checkpoints,loras,ipadapter,clip_vision,diffusion_models,vae,text_encoders,styles}
mkdir -p "$COMFY"/models/{checkpoints,loras,ipadapter,clip_vision,diffusion_models,vae,text_encoders}
echo "PACK=$PACK"
df -h / | head -3

source /root/miniconda3/etc/profile.d/conda.sh
conda activate comfyui
which python
python -c "import sys; print(sys.executable)"
pip install -q modelscope huggingface_hub 2>&1 | tail -5
python -c "import modelscope; print('MS', modelscope.__version__)" 2>&1

# IPAdapter plus node (optional; Easy-Use already has easy ipadapterApply)
if [ ! -d "$COMFY/custom_nodes/ComfyUI_IPAdapter_plus" ]; then
  git clone --depth 1 https://github.com/cubiq/ComfyUI_IPAdapter_plus.git "$COMFY/custom_nodes/ComfyUI_IPAdapter_plus" 2>&1 | tail -5
  if [ ! -d "$COMFY/custom_nodes/ComfyUI_IPAdapter_plus" ]; then
    git clone --depth 1 https://mirror.ghproxy.com/https://github.com/cubiq/ComfyUI_IPAdapter_plus.git "$COMFY/custom_nodes/ComfyUI_IPAdapter_plus" 2>&1 | tail -5
  fi
fi
ls "$COMFY/custom_nodes" | grep -i ipa || echo "NO_CUBIQ_IPA_NODE"

python <<'PY'
import os, shutil, traceback
from pathlib import Path
PACK = Path("/root/ComfyUI/models/_packs")
COMFY = Path("/root/ComfyUI/models")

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
                dest.unlink()
            # if downloaded under different name, rename/symlink
            if p.exists():
                try:
                    p.rename(dest)
                except Exception:
                    try:
                        dest.symlink_to(p)
                    except Exception:
                        shutil.copy2(p, dest)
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
        print("HF_GOT", p)
        if p.resolve() != dest.resolve():
            if dest.exists() or dest.is_symlink():
                dest.unlink()
            try:
                p.rename(dest)
            except Exception:
                try: dest.symlink_to(p)
                except Exception: shutil.copy2(p, dest)
        print("HF_OK", dest.name, dest.stat().st_size)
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

# 1) WAI Illustrious
dest = PACK/"checkpoints"/"waiIllustriousSDXL_v160.safetensors"
ok = dl_ms("QWQ114514123/WAI-illustrious-SDXL-v16", "waiIllustriousSDXL_v160.safetensors", dest, 2_000_000_000)
if not ok:
    ok = dl_hf("yufusoft/WAI-illustrious-SDXL", "waiIllustriousSDXL_v160.safetensors", dest, 2_000_000_000)
if not ok:
    ok = dl_url("https://www.modelscope.cn/models/QWQ114514123/WAI-illustrious-SDXL-v16/resolve/master/waiIllustriousSDXL_v160.safetensors", dest, 2_000_000_000)
results["wai_ckpt"] = ok
if ok: ensure_link(dest, COMFY/"checkpoints"/dest.name)

# 2) Wan2.2 5B trio
wan_files = [
 ("wan_unet", "Comfy-Org/Wan_2.2_ComfyUI_Repackaged", "split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors", PACK/"diffusion_models"/"wan2.2_ti2v_5B_fp16.safetensors", COMFY/"diffusion_models"/"wan2.2_ti2v_5B_fp16.safetensors", 5_000_000_000),
 ("wan_vae", "Comfy-Org/Wan_2.2_ComfyUI_Repackaged", "split_files/vae/wan2.2_vae.safetensors", PACK/"vae"/"wan2.2_vae.safetensors", COMFY/"vae"/"wan2.2_vae.safetensors", 100_000_000),
 ("wan_te", "Comfy-Org/Wan_2.1_ComfyUI_repackaged", "split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors", PACK/"text_encoders"/"umt5_xxl_fp8_e4m3fn_scaled.safetensors", COMFY/"text_encoders"/"umt5_xxl_fp8_e4m3fn_scaled.safetensors", 2_000_000_000),
]
for key, repo, fp, dest, link, mn in wan_files:
    ok = dl_ms(repo, fp, dest, mn)
    if not ok:
        # HF mirror
        ok = dl_hf(repo, fp, dest, mn)
    results[key] = ok
    if ok: ensure_link(dest, link)

# 3) IP-Adapter Plus + CLIP ViT-H
ipa = PACK/"ipadapter"/"ip-adapter-plus_sdxl_vit-h.safetensors"
ok = False
for repo, fp in [
 ("AI-ModelScope/IP-Adapter", "sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors"),
 ("h94/IP-Adapter", "sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors"),
]:
    ok = dl_ms(repo, fp, ipa, 100_000_000) if "ModelScope" in repo or repo.startswith("AI-") else False
    if not ok:
        ok = dl_hf("h94/IP-Adapter", "sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors", ipa, 100_000_000)
    if ok: break
if not ok:
    ok = dl_url("https://huggingface.co/h94/IP-Adapter/resolve/main/sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors", ipa, 100_000_000)
results["ipa_plus"] = ok
if ok: ensure_link(ipa, COMFY/"ipadapter"/ipa.name)

cv = PACK/"clip_vision"/"CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"
ok = False
# official IP-Adapter ships image_encoder as model.safetensors — rename
tmp = PACK/"clip_vision"/"model.safetensors"
for attempt in range(1):
    ok = dl_hf("h94/IP-Adapter", "models/image_encoder/model.safetensors", tmp, 1_000_000_000)
    if ok:
        if cv.exists() or cv.is_symlink():
            try: cv.unlink()
            except Exception: pass
        try: tmp.rename(cv)
        except Exception:
            shutil.copy2(tmp, cv)
        break
if not ok:
    ok = dl_url("https://huggingface.co/h94/IP-Adapter/resolve/main/models/image_encoder/model.safetensors", cv, 1_000_000_000)
results["clip_vit_h"] = ok
if ok: ensure_link(cv, COMFY/"clip_vision"/cv.name)

# FaceID optional
face = PACK/"ipadapter"/"ip-adapter-faceid-plusv2_sdxl.bin"
ok = dl_hf("h94/IP-Adapter-FaceID", "ip-adapter-faceid-plusv2_sdxl.bin", face, 500_000_000)
if not ok:
    ok = dl_url("https://huggingface.co/h94/IP-Adapter-FaceID/resolve/main/ip-adapter-faceid-plusv2_sdxl.bin", face, 500_000_000)
results["faceid"] = ok
if ok: ensure_link(face, COMFY/"ipadapter"/face.name)

# LoRAs
lora1 = PACK/"loras"/"hanfu_illustrious_V1.0.safetensors"
ok = dl_hf("bolero537/hanfu_illustrious", "hanfu_illustrious_V1.0.safetensors", lora1, 10_000_000)
if not ok:
    # civarchive / alternate
    ok = dl_url("https://huggingface.co/datasets/nsms556/model_mirror/resolve/main/hanfu_illustrious_V1.0.safetensors", lora1, 10_000_000)
results["lora_hanfu"] = ok
if ok: ensure_link(lora1, COMFY/"loras"/lora1.name)

lora2 = PACK/"loras"/"traditional_chinese_clothes_sdxl.safetensors"
ok = dl_hf("DeadlyStruggle/TraditionalChineseClothesSDXL", "TraditionalChineseClothesSDXL.safetensors", lora2, 10_000_000)
if not ok:
    ok = dl_url("https://civitai.com/api/download/models/1282253", lora2, 10_000_000)
results["lora_tcc"] = ok
if ok: ensure_link(lora2, COMFY/"loras"/lora2.name)

print("RESULTS", results)
import json
json.dump(results, open(PACK/"styles"/"download_results.json","w"), indent=2)
print("DONE_PY")
PY

# presets json
python <<'PY'
import json
from pathlib import Path
PACK=Path("/root/ComfyUI/models/_packs")
presets={
 "version":1,
 "base_image_policy":"private_from_public_comfy_env_nodes_only__weights_on_data_pack",
 "data_pack_root":str(PACK),
 "note":"Do not bake multi-style ckpt/lora into image; switch presets only. Save-image excludes data pack if kept outside image root — here packs live under Comfy models/_packs (instance disk). Prefer cloud-storage for long-term.",
 "presets":{
  "古言甜宠":{"ckpt":"waiIllustriousSDXL_v160.safetensors","loras":[{"name":"hanfu_illustrious_V1.0.safetensors","strength":0.7,"trigger":"hanfu, long sleeves, hair ornament"}],"ipadapter":{"model":"ip-adapter-plus_sdxl_vit-h.safetensors","clip_vision":"CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors","weight_char":0.85,"weight_scene":0.55,"easy_preset":"PLUS (high strength)"},"faceid":{"model":"ip-adapter-faceid-plusv2_sdxl.bin","enabled_if_present":True},"i2v_model":"wan2.2_ti2v_5B_fp16.safetensors","i2v_vae":"wan2.2_vae.safetensors","i2v_te":"umt5_xxl_fp8_e4m3fn_scaled.safetensors","style_preset_ui":"国漫厚涂","genre_hints":["古言甜宠","古装","穿越"]},
  "国风偏写实":{"ckpt":"waiIllustriousSDXL_v160.safetensors","loras":[{"name":"traditional_chinese_clothes_sdxl.safetensors","strength":0.65,"trigger":"traditional chinese clothes, hanfu"}],"ipadapter":{"model":"ip-adapter-plus_sdxl_vit-h.safetensors","clip_vision":"CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors","weight_char":0.8,"weight_scene":0.6,"easy_preset":"PLUS (high strength)"},"i2v_model":"wan2.2_ti2v_5B_fp16.safetensors","i2v_vae":"wan2.2_vae.safetensors","i2v_te":"umt5_xxl_fp8_e4m3fn_scaled.safetensors","style_preset_ui":"美漫写实","genre_hints":["国风","历史","写实"]},
  "二次元半厚涂":{"ckpt":"waiIllustriousSDXL_v160.safetensors","loras":[{"name":"hanfu_illustrious_V1.0.safetensors","strength":0.55,"trigger":"hanfu"}],"ipadapter":{"model":"ip-adapter-plus_sdxl_vit-h.safetensors","clip_vision":"CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors","weight_char":0.75,"weight_scene":0.45,"easy_preset":"PLUS (high strength)"},"i2v_model":"wan2.2_ti2v_5B_fp16.safetensors","i2v_vae":"wan2.2_vae.safetensors","i2v_te":"umt5_xxl_fp8_e4m3fn_scaled.safetensors","style_preset_ui":"国漫厚涂","genre_hints":["二次元","半厚涂","国漫"]}
 }
}
(PACK/"styles").mkdir(parents=True, exist_ok=True)
json.dump(presets, open(PACK/"styles"/"presets.json","w",encoding="utf-8"), ensure_ascii=False, indent=2)
print("PRESETS_OK")
PY

echo "=== SUMMARY ==="
find "$PACK" -type f -printf '%s\t%p\n' 2>/dev/null | sort -n | tail -40
ls -lah "$COMFY/models/checkpoints" "$COMFY/models/loras" "$COMFY/models/ipadapter" "$COMFY/models/clip_vision" "$COMFY/models/diffusion_models" "$COMFY/models/vae" "$COMFY/models/text_encoders" 2>/dev/null | sed -n '1,120p'
echo "DONE $(date -Iseconds)"
