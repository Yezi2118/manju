#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════
# 漫剧开源四服务 · 路径 A 安装脚本（仙宫云 Jupyter 容器等无 docker 环境）
#
# 用法（在 GPU 实例的终端里，deploy 目录下）：
#   bash xgc_install.sh                    # 装环境 + 下模型（默认 24g 档清单）
#   TIER=48g bash xgc_install.sh           # 48G 档
#   ONLY=h3-server bash xgc_install.sh     # 只补下某一组（见 download_models.py 头注释）
#   bash xgc_install.sh --start            # 装完直接按档位启动服务
#
# 幂等：重跑安全（已装的跳过、已下的模型跳过）。
# ══════════════════════════════════════════════════════════════
set -euo pipefail
cd "$(dirname "$0")"

TIER="${TIER:-24g}"
ONLY="${ONLY:-}"
VENV="$PWD/venvs"
LOGS="$PWD/logs"
mkdir -p "$VENV" "$LOGS"

log()  { printf '\033[1;36m[安装]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[注意]\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31m[失败]\033[0m %s\n' "$*"; exit 1; }

# ── 0. 基础环境 ────────────────────────────────────────────────
command -v python3 >/dev/null || fail "没有 python3"
PYVER=$(python3 -c 'import sys;print("%d.%d"%sys.version_info[:2])')
log "宿主 Python $PYVER（仅作参考：服务一律用 uv 托管的 3.11，不受镜像影响）"

if ! command -v uv >/dev/null 2>&1; then
  log "安装 uv ..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
# 预拉 uv 托管的 CPython 3.11（vLLM/SGLang 的甜点版本）
uv python install 3.11 >/dev/null 2>&1 || warn "uv 拉取 3.11 失败，将回退宿主 Python"

if ! command -v ffmpeg >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1 && [ "$(id -u)" = "0" ]; then
    apt-get update -qq && apt-get install -y -qq ffmpeg >/dev/null || warn "ffmpeg 安装失败（H3 需要它，请手动装）"
  else
    warn "没有 ffmpeg 且无 root：H3 的参考视频预处理/MP4 输出需要它，请手动安装"
  fi
fi

# 清掉云环境常见的代理变量，避免 pip/模型下载走错路
unset HTTP_PROXY HTTPS_PROXY http_proxy https_proxy ALL_PROXY all_proxy || true
# 国内 pip 镜像（uv 拉 vLLM/SGLang 快很多；可用环境变量覆盖）
export UV_DEFAULT_INDEX="${UV_DEFAULT_INDEX:-https://mirrors.aliyun.com/pypi/simple}"

venv_install() {  # venv_install <名字> <pip 规格...>
  local name="$1"; shift
  if [ -f "$VENV/$name/.installed" ]; then log "$name 依赖已装，跳过"; return 0; fi
  # 半成品环境（上次失败留下的）直接重建，保证幂等
  rm -rf "$VENV/$name"
  log "安装 $name：$*"
  uv venv "$VENV/$name" --python 3.11 >/dev/null
  # shellcheck disable=SC2086
  uv pip install --python "$VENV/$name/bin/python" "$@"
  touch "$VENV/$name/.installed"
}

# ── 1. 各服务依赖（版本规格可用环境变量覆盖，出处见 README）───
# 网关：极小
venv_install gateway "fastapi" "uvicorn[standard]" "httpx"

# 出图：SGLang-Diffusion。官方路线 = nightly docker 或源码安装；
# 此处用 PyPI 的 sglang 带 diffusion 附加件，规格待现场按官方安装指南校正。
SGLANG_SPEC="${SGLANG_SPEC:-sglang[diffusion] --prerelease=allow}"
venv_install images $SGLANG_SPEC

# 出视频 + 配音：vLLM-Omni（同一套环境跑两个 TTS 变体与 H3）
VLLM_OMNI_SPEC="${VLLM_OMNI_SPEC:-vllm-omni @ git+https://github.com/vllm-project/vllm-omni.git}"
venv_install omni "$VLLM_OMNI_SPEC" "flashinfer-python" || warn "omni 环境安装失败——先装其余服务，H3/TTS 稍后单独处理"

# 配乐：SGLang-Omni（官方 pinned 0.1.3）
venv_install music "sglang-omni==0.1.3"

# modelscope CLI（国内下载权重用）
uv pip install --python "$VENV/gateway/bin/python" modelscope huggingface_hub || warn "modelscope 安装失败，模型将只能走 HF"

# ── 2. 模型下载 ────────────────────────────────────────────────
MODELS_ROOT="${MODELS_ROOT:-$PWD/models}"
log "下载权重到 $MODELS_ROOT（tier=$TIER${ONLY:+，only=$ONLY}）"
PYBIN="$VENV/gateway/bin/python"
if [ -n "$ONLY" ]; then
  "$PYBIN" download_models.py --tier "$TIER" --root "$MODELS_ROOT" --only "$ONLY"
else
  "$PYBIN" download_models.py --tier "$TIER" --root "$MODELS_ROOT"
fi

# ── 3. 可选：直接启动 ──────────────────────────────────────────
if [ "${1:-}" = "--start" ] || [ "${START:-}" = "1" ]; then
  log "按 $TIER 档位启动服务 ..."
  TIER="$TIER" MODELS_ROOT="$MODELS_ROOT" VENV="$VENV" bash service_start.sh "$TIER"
  log "完成。网关健康检查：curl http://127.0.0.1:9100/healthz"
else
  log "环境与模型就绪。启动：TIER=$TIER MODELS_ROOT=$MODELS_ROOT VENV=$VENV bash service_start.sh $TIER"
fi
