#!/bin/bash
# =============================================================================
# 漫剧工作流 · 仙宫云一键部署脚本
# -----------------------------------------------------------------------------
# 用法（在仙宫云实例的 JupyterLab 终端里执行）：
#     cd /root
#     unzip -o 漫剧部署包-*.zip -d /root/_deploy_tmp
#     bash /root/_deploy_tmp/deploy.sh
#
# 它做什么：
#   1. 自动定位 ComfyUI 根目录（仙宫云镜像的路径各家不同，不写死）
#   2. 备份将被覆盖的文件（带时间戳）
#   3. 放置自研节点 + 工作流 + 桌面端
#   4. 检查/安装节点依赖
#   5. 校验工作流 JSON 与节点加载
#   6. 打印启动命令
#
# 安全性：只增不删；覆盖前一律备份；不碰 models/ 与 output/ 里的用户产物。
# =============================================================================
set -u

TS=$(date +%Y%m%d-%H%M%S)
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

RED=$'\033[31m'; GRN=$'\033[32m'; YEL=$'\033[33m'; CYA=$'\033[36m'; RST=$'\033[0m'
ok()   { echo "${GRN}  ✔${RST} $*"; }
warn() { echo "${YEL}  ⚠${RST} $*"; }
err()  { echo "${RED}  ✘${RST} $*"; }
info() { echo "${CYA}  ·${RST} $*"; }
hr()   { echo "--------------------------------------------------------------------"; }

echo "===================================================================="
echo " 漫剧工作流 · 云端部署    $(date '+%Y-%m-%d %H:%M:%S')"
echo "===================================================================="

# ── 1. 定位 ComfyUI 根目录 ────────────────────────────────────────────────
echo
echo "【1/6】定位 ComfyUI 根目录"
COMFY=""
for c in \
    "$HOME/ComfyUI" \
    "/root/ComfyUI" \
    "/workspace/ComfyUI" \
    "/data/ComfyUI" \
    "/root/autodl-tmp/ComfyUI" \
    "/hy-tmp/ComfyUI" \
    "$(find /root /workspace /data /hy-tmp -maxdepth 4 -type d -name ComfyUI -print -quit 2>/dev/null)"
do
    if [ -n "$c" ] && [ -f "$c/main.py" ]; then
        COMFY="$c"; break
    fi
done

if [ -z "$COMFY" ]; then
    err "没找到 ComfyUI 目录（找过 /root /workspace /data /hy-tmp）"
    echo
    echo "  请手动指定，例如："
    echo "      COMFY=/你的/ComfyUI bash $HERE/deploy.sh"
    echo
    if [ -n "${COMFY_OVERRIDE:-}" ] && [ -f "$COMFY_OVERRIDE/main.py" ]; then
        COMFY="$COMFY_OVERRIDE"
        ok "使用 COMFY_OVERRIDE=$COMFY"
    else
        exit 1
    fi
fi
ok "ComfyUI: $COMFY"

# ── 2. 探测 Python ────────────────────────────────────────────────────────
echo
echo "【2/6】探测 Python 解释器"
PY=""
for p in \
    "$COMFY/../python_embeded/python.exe" \
    "$(command -v python3)" \
    "$(command -v python)" \
    "/usr/bin/python3" \
    "$(find / -maxdepth 4 -name 'python3' -type f -path '*bin*' -print -quit 2>/dev/null)"
do
    if [ -n "$p" ] && [ -x "$p" ] && "$p" -c "import sys; sys.exit(0 if sys.version_info>=(3,9) else 1)" 2>/dev/null; then
        PY="$p"; break
    fi
done
if [ -z "$PY" ]; then
    err "找不到可用的 Python 3.9+"; exit 1
fi
ok "Python: $PY  ($("$PY" -V 2>&1))"

# ── 3. 备份 ───────────────────────────────────────────────────────────────
echo
echo "【3/6】备份将被覆盖的文件"
BK="$COMFY/_deploy_backup_$TS"
mkdir -p "$BK"
backup() {
    # $1 = 目标路径（相对 COMFY）
    local rel="$1"
    if [ -e "$COMFY/$rel" ]; then
        mkdir -p "$BK/$(dirname "$rel")"
        cp -r "$COMFY/$rel" "$BK/$rel" 2>/dev/null && info "备份 $rel"
    fi
}
backup "custom_nodes/comfyui_drama_pipeline"
backup "custom_nodes/comfyui_novel_writer"
backup "user/default/workflows/漫剧"
backup "drama_desktop"
ok "备份目录: $BK"

# ── 4. 放置文件 ───────────────────────────────────────────────────────────
echo
echo "【4/6】放置文件"
copy_tree() {
    # $1 = 源（包内），$2 = 目标（COMFY 下）
    local src="$HERE/$1" dst="$COMFY/$2"
    if [ ! -d "$src" ]; then warn "包内没有 $1，跳过"; return; fi
    mkdir -p "$dst"
    cp -rf "$src/." "$dst/"
    ok "$2  ← $(find "$src" -type f | wc -l) 个文件"
}
copy_tree "custom_nodes/comfyui_drama_pipeline" "custom_nodes/comfyui_drama_pipeline"
copy_tree "custom_nodes/comfyui_novel_writer"   "custom_nodes/comfyui_novel_writer"
copy_tree "user/default/workflows/漫剧"          "user/default/workflows/漫剧"
copy_tree "drama_desktop"                       "drama_desktop"

# 桌面端的 data 目录（用户配置）单独建，避免首次运行报错
mkdir -p "$COMFY/drama_desktop/data"
ok "已确保 drama_desktop/data 存在"

# ── 5. 依赖与语法检查 ─────────────────────────────────────────────────────
echo
echo "【5/6】检查依赖与语法"
cd "$COMFY"

# ⭐ 依赖清单**按源码实际 import 推导**（不要凭感觉加）：
#    · numpy / PIL  → 自研节点读写图片（nodes.py 里 `import numpy` / `from PIL import`）
#    · edge_tts     → 配音（`import edge_tts`），缺失时该节点会报错但其他功能不受影响
#    · torch / folder_paths / comfy_api → **ComfyUI 自带**，不装
NEED_PKGS=""
for mod in numpy PIL; do
    if ! "$PY" -c "import $mod" 2>/dev/null; then
        NEED_PKGS="$NEED_PKGS $mod"
    fi
done
if [ -n "$NEED_PKGS" ]; then
    warn "缺少:$NEED_PKGS —— 这两个是 ComfyUI 基础依赖，缺失说明镜像异常"
    "$PY" -m pip install -q $NEED_PKGS 2>&1 | tail -3 || warn "pip 安装失败，请手动处理"
else
    ok "基础依赖齐全（numpy / PIL）"
fi

# edge_tts 是可选的：缺了只影响「配音」这一步，不阻塞出图/出视频
if ! "$PY" -c "import edge_tts" 2>/dev/null; then
    warn "未安装 edge_tts（配音节点会失败，出图/出视频不受影响）"
    "$PY" -m pip install -q edge_tts 2>&1 | tail -2 \
        && ok "已安装 edge_tts" \
        || warn "edge_tts 安装失败：可稍后手动 pip install edge_tts"
else
    ok "edge_tts 已就绪（配音可用）"
fi

# 语法检查（编译所有 .py，不执行）
SYNTAX_BAD=0
for f in custom_nodes/comfyui_drama_pipeline/nodes.py \
         custom_nodes/comfyui_drama_pipeline/__init__.py \
         drama_desktop/app.py drama_desktop/wfcore.py \
         drama_desktop/comfy.py drama_desktop/storyboard.py \
         drama_desktop/consistency.py
do
    if [ -f "$f" ]; then
        if "$PY" -m py_compile "$f" 2>/dev/null; then
            :
        else
            err "语法错误: $f"; SYNTAX_BAD=1
        fi
    fi
done
[ "$SYNTAX_BAD" = "0" ] && ok "所有 Python 文件语法正常"

# 工作流 JSON 校验
"$PY" - <<'PYEOF'
import json, os, sys, glob
wf_dir = "user/default/workflows/漫剧"
bad = 0
for p in sorted(glob.glob(os.path.join(wf_dir, "*.json"))):
    try:
        d = json.load(open(p, encoding="utf-8"))
        n = len(d.get("nodes", []))
        l = len(d.get("links", []))
        print("      %-42s %3d 节点 / %3d 连线" % (os.path.basename(p), n, l))
    except Exception as e:
        print("      ✘ %s: %s" % (os.path.basename(p), e))
        bad = 1
sys.exit(bad)
PYEOF
[ $? = 0 ] && ok "工作流 JSON 全部可解析"

# ── 6. 完成 ───────────────────────────────────────────────────────────────
echo
echo "【6/6】完成"
hr
echo "  下一步："
echo
echo "  ① 启动 ComfyUI（如果镜像没自带启动脚本）"
echo "       cd $COMFY"
echo "       $PY main.py --listen 0.0.0.0 --port 8188"
echo
echo "  ② 启动漫剧桌面端（可选，提供分镜工作台界面）"
echo "       cd $COMFY/drama_desktop"
echo "       $PY app.py --port 8760 --no-browser"
echo "       # 然后从仙宫云的「自定义服务/端口映射」里打开 8760"
echo
echo "  ③ 在桌面端里填设置："
echo "       · 输出根目录：$COMFY/output/漫剧"
echo "       · ComfyUI 地址：http://127.0.0.1:8188"
echo "       · 工作流：$COMFY/user/default/workflows/漫剧/漫剧工作流-00端到端.json"
echo "       · LLM API Key（区一拆镜用）"
echo
echo "  ④ 若模型缺失，放到 $COMFY/models/ 对应子目录："
echo "       checkpoints/  animagine-xl-3.1.safetensors（出图）"
echo "       checkpoints/  ltxv-2b-0.9.8-distilled.safetensors（生视频，一体包含 VAE）"
echo "       text_encoders/t5xxl_fp8_e4m3fn.safetensors（LTX 的 T5 编码器）"
echo "       详细说明见包内 README-部署说明.md"
echo
hr
echo "  回滚：把 $BK 里的内容覆盖回去即可"
echo "===================================================================="
