# 漫剧桌面端 · 技术栈迁移方案（Wails v2 + Go + React 18 + Semi Design）

> **文档性质**：调研 + 验证 + 分阶段迁移计划。**不是**重写授权，也**不是**已完成的重构。
> **成文日期**：2026-10-13
> **工作区**：`E:\漫剧工作流`
> **被迁移对象**：`E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\`（现役、可用、纯 stdlib Python）
> **用户指令（逐字）**：「项目定位是一个桌面端，全面修改技术栈为：Wails v2.12 + Go 1.26 + React 18 + 前端组件库：Semi UI」
>
> **一句话结论**：目标技术栈**全部真实存在且互相兼容**，版本**已锁定 Go 1.26.x + Wails v2.12.0**；
> 本机 **Go 与 wails CLI 尚未安装**，且按决策**暂不安装**（挪到 P1 入口）；
> 现役 Python 桌面端是**纯编排层**（不含模型逻辑），迁移的**真正风险高度集中在 `wfcore.py`（UI→API 转换）**；
> **已定路线**：「**Go 换壳 + Python 保内核（sidecar）**」—— 先 sidecar 跑通，后续再**渐进移植**到 Go，
> 不一次性把 1800 行 battle-tested Python 重写。
>
> ⭐ **本文档已包含用户拍板的四项决策（见 §八），正文中所有冲突表述已同步修正为「已定」。**

---

## 〇、先看这一页（决策速览）

| 项 | 结论 |
|---|---|
| 目标版本是否真实 | ✅ **全部真实**。Wails v2.12.0 存在（2026-03-26 发布）；Go 1.26 存在（最新补丁 **go1.26.9**）；React 18.3.1 存在；Semi UI 最新 **2.104.0** |
| 版本兼容 | ✅ 兼容。Wails v2.12 要求 **Go ≥ 1.22**；Wails 要求 **Node ≥ 15**；Semi UI peerDeps 只要 **React ≥ 16** |
| ⭐ **版本锁定** | ✅ **已定**：严格锁 **Go 1.26.x + Wails v2.12.0**（**不用** Go 1.27 / Wails v2.16）。兼容性已核实（v2.12 要求 `go≥1.22`） |
| 本机工具链 | ⚠️ **Go 未安装、wails CLI 未安装**（⭐ 按决策 **暂不安装**，挪到 P1 入口）；Node **v24.14.1** / npm **11.12.0** ✅；WebView2 运行时 ✅ **154.0.4258.62**；git ✅ 2.53.0 |
| 是否要装东西 | ⭐ **已定：暂不安装**（等前端做完再说）。将来在 **P1 入口**执行：`winget install GoLang.Go`（须锁 1.26.x）→ `go install github.com/wailsapp/wails/v2/cmd/wails@v2.12.0` |
| 最大风险 | 🔴 **`wfcore.py`（1433 行）**——ComfyUI 版本强耦合、踩过 5+ 个静默失效坑，**用 Go 重写 = 把全部铁律重新踩一遍** ⇒ 故**保留为 Python sidecar**（见 §八 决策 1） |
| 已定路线 | ⭐ **Go 换壳（Wails）+ Python 内核保留为 sidecar 进程**（先跑通，后续**渐进移植**）；前端 React+Semi 重写（这部分 Python 无法复用，本就是 JS） |
| 现有前端能否复用 | ❌ 不能直接复用。`ui/app.js`（2224 行，无框架）是 DOM 直操 + 字符串拼 HTML，Semi 需要 React 组件化重写 |
| 新前端起点 | ⭐ `desktop-ui/`（React 18 + Semi 2.104 的 Vite 脚手架）**已由并行前端工作者填充 `src/`**（App/main/components/hooks/layout/pages/store/theme）→ **P0 前端起点（由前端工作者填充）** |
| 迁移期可用性 | ✅ 现役 Python 端**全程不动**，新栈并行开发，切换前用户始终有可用工具 |

---

## 一、工具链核验（实测数据，非推测）

> 核验时间：2026-10-13。全部命令在本机 PowerShell 实跑。

### 1.1 本机已有什么

| 组件 | 状态 | 实测值 | 备注 |
|---|---|---|---|
| **Go** | ❌ **未安装** | `go : 无法将“go”项识别为 cmdlet…` | `C:\Program Files\Go\bin\go.exe`、`%LOCALAPPDATA%\Programs\Go\bin\go.exe`、`C:\Go\bin\go.exe` **全部不存在**；`$env:GOROOT`/`$env:GOPATH` 为空 |
| **wails CLI** | ❌ **未安装** | `wails : 无法将“wails”项识别…` | 依赖 Go，Go 未装则必然没有 |
| **Node.js** | ✅ 已装 | **v24.14.1** | `C:\Program Files\nodejs\node.exe` |
| **npm** | ✅ 已装 | **11.12.0** | 满足 Wails「Node ≥ 15」要求 |
| **npx** | ✅ | 11.12.0 | |
| **git** | ✅ 已装 | **2.53.0.windows.2** | Wails 拉模板/依赖需要 |
| **winget** | ✅ 已装 | **v1.29.380** | 可直接装 Go |
| **WebView2 运行时** | ✅ **已装** | **154.0.4258.62** | ⭐ Wails Windows 端**必需**运行时，已就绪 → 免去「用户机器没 WebView2」的常见坑 |
| **scoop / choco** | ❌ 无 | — | 用 winget 即可 |

**可安装性验证**：`winget search --id GoLang.Go --exact` → **`Go Programming Language  GoLang.Go  1.27.0  winget`** ✅ 一条命令可装。

### 1.2 目标版本真实性核验（逐个查过，不是记忆）

| 目标 | 用户要求 | 事实 | 结论 |
|---|---|---|---|
| **Wails** | v2.12 | Go module proxy `github.com/wailsapp/wails/v2/@latest` → **`v2.16.0`（2026-09-14）**；`@v/v2.12.0.info` → **`v2.12.0`（2026-03-26）✅ 存在** | v2.12 **真实存在**；但已不是最新，v2 线已到 **v2.16.0** |
| **Go** | 1.26 | `go.dev/dl/?mode=json` → 最新稳定 **`go1.27.2`**；`include=all` → **`go1.26.9` 存在** | Go 1.26 **真实存在**（最新补丁 1.26.9）；但已被 1.27 取代 |
| **React** | 18 | npm `react` → latest **19.3.0**；`react@18` → **18.3.1** | React 18.3.1 **真实存在**（React 19 已 GA） |
| **Semi UI** | Semi Design | npm `@douyinfe/semi-ui` → **2.104.0**；peerDeps → `{react: '>=16.0.0', react-dom: '>=16.0.0'}` | ✅ **2.104.0**，**与 React 18 兼容**（peerDeps 下限 16） |

**兼容性交叉验证**：

| 约束 | 来源 | 实际 | 判定 |
|---|---|---|---|
| Wails v2.12 → Go 版本 | `wails/v2@v2.12.0.mod` 首行 `go 1.22.0` | Go 1.26 / 1.27 均 ≥ 1.22 | ✅ |
| Wails v2.16 → Go 版本 | `wails/v2@v2.16.0.mod` 首行 `go 1.25.0` | Go 1.26 / 1.27 均 ≥ 1.25 | ✅ |
| Wails → Node | 官方 Installation 文档「NPM (Node 15+)」 | Node 24.14.1 | ✅ |
| Semi UI → React | `peerDependencies.react = ">=16.0.0"` | React 18.3.1 | ✅ |
| Semi UI 主题 → 构建 | 官方 Vite 接入用 `@douyinfe/semi-vite-plugin` | npm 有 **2.104.0** | ✅ |

**Semi 生态包**（npm 实测，全部 2.104.0）：`semi-ui` / `semi-icons` / `semi-illustrations` / `semi-foundation` / `semi-theme-default` / `semi-vite-plugin` / `semi-webpack-plugin` / `semi-rspack-plugin`。
⚠️ `@douyinfe/semi-theme-dsm` **不存在**（DSM 定制主题是发布到你自己的 npm 包名，不是固定包名）。

### 1.3 版本锁定（⭐ 已定，用户拍板）

> **结论**：**严格锁定 Go 1.26.x + Wails v2.12.0**（用户决策 2）。**不使用** Go 1.27 / Wails v2.16。

| 项 | 锁定值 | 核实依据 |
|---|---|---|
| **Go** | **1.26.x**（最新补丁 **go1.26.9**） | `go.dev/dl/?mode=json&include=all` → `go1.26.9` 存在 |
| **Wails** | **v2.12.0** | `proxy.golang.org/.../@v/v2.12.0.info` → `{"Version":"v2.12.0","Time":"2026-03-26"}` |
| **二者兼容** | ✅ | `wails/v2@v2.12.0.mod` 首行 **`go 1.22.0`** ⇒ 要求 **Go ≥ 1.22**，而 **1.26 ≥ 1.22** ✅ |

**锁定意味着什么（诚实说清）**：

1. ⚠️ **Wails v2.12 之后，v2 线已发布到 v2.16.0**（2026-09-14）。锁定 v2.12.0 意味着
   **放弃 v2.13 → v2.16 的后续修复**（依赖升级：`go-git` 5.13.2→5.19.2、`x/net` 0.35→0.56、`x/sys` 0.30→0.46 等，
   以及期间修掉的问题）。**这是一次有意识的取舍** —— 换取版本确定性。
2. ⚠️ 锁定 **Go 1.26** 意味着放弃 1.27 的语言/标准库改进。注意 `go.mod` 里的 `go 1.x` 是**最低要求**，
   用更高版本编译器构建同一模块通常可行，但**本项目按指令统一用 1.26.x**，避免出现「文档说 1.26、实际用 1.27」的偏差。
3. ✅ **风险缓解**：Wails v2 内小版本 **API 兼容**。若将来需要升级，改动集中在 `go.mod` 一行 +
   `wails.json` 重新生成绑定，成本低。**升级不属于本次范围**。

> ⚠️ **安装时必须显式指定版本**（`winget install GoLang.Go` 默认给 **1.27.0**，**不能**裸用）：
> ```powershell
> winget install GoLang.Go --version 1.26.9      # 或从 go.dev/dl 下 go1.26.9.windows-amd64.msi
> go install github.com/wailsapp/wails/v2/cmd/wails@v2.12.0
> ```

### 1.4 安装步骤（⭐ 已定：暂不执行，挪到 P1 入口）

> **用户决策 3**：**暂不安装 Go / Wails 工具链**（先做前端）。以下命令**只在 P1 阶段入口执行**，
> 且**必须锁版本**（见上）。**本文档成文时未执行任何安装。**

```powershell
# ⚠️ 以下命令在 P1 入口执行，当前不执行。

# 1) 安装 Go 1.26.x（⭐ 必须显式锁版本 —— winget 默认给 1.27.0，裸用会偏离锁定）
winget install GoLang.Go --version 1.26.9
# 或：从 https://go.dev/dl/ 下 go1.26.9.windows-amd64.msi 安装

# 2) 重开终端，验证
go version          # 期望 go version go1.26.9 windows/amd64

# 3) 安装 wails CLI（⭐ 锁 v2.12.0；装到 %GOPATH%\bin，需在 PATH 里）
go install github.com/wailsapp/wails/v2/cmd/wails@v2.12.0

# 4) 体检（会检查 WebView2 / Node / Go / NSIS 等）
wails doctor
```

> ⭐ **版本一致性**：`go install ...@v2.12.0` 装的是 v2.12.0 的 CLI，
> 项目 `go.mod` 里的 `wails/v2` 依赖也**必须**是 `v2.12.0`（CLI 与运行时版本保持一致，避免脚手架/构建行为差异）。

---

## 二、现状盘点：要迁移的到底是什么

### 2.1 现役桌面端文件清单（实测行数）

| 文件 | 行数 | 职责 | 备注 |
|---|---|---|---|
| `app.py` | 1856 | HTTP 服务 + 参数模型 + **7 阶段编排** + ~20 路由 | ⚠️ CRLF |
| `wfcore.py` | 1433 | ⭐ **UI 格式→API 格式转换** / 动态输入展开 / 离线校验 / 角色定位 / 成本护栏 | ⚠️ LF |
| `comfy.py` | 526 | `ComfyClient`（HTTP 502 重试）+ **手写 WebSocket** + `JobRunner` 状态机 | LF |
| `storyboard.py` | 524 | `分镜表.csv`（5 列）+ `shots_meta.json` 读写/CRUD/NTS | LF |
| `consistency.py` | 398 | 生成后一致性校验（pHash + 色相直方图，只读） | LF |
| `ui/app.js` | 2224 | 前端全部逻辑（无框架，DOM 直操 + 拼 HTML） | ⚠️ CRLF |
| `ui/index.html` | 347 | 单页界面 | ⚠️ CRLF |
| `ui/style.css` | 855 | 4 套皮肤（CSS 变量） | LF |
| `_pack.py` / `_deploy/` | 123 + 197 + 113 | 打包/部署脚本（**不参与桌面端运行**） | — |
| **合计（运行时）** | **≈ 8163 行** | | |

### 2.2 依赖资产（**不在迁移范围**，是外部契约）

- `ComfyUI/custom_nodes/comfyui_drama_pipeline/nodes.py`（11 自研节点，纯文本/ffmpeg）
- `ComfyUI/user/default/workflows/漫剧/漫剧工作流-00端到端.json`（97 节点 / 129 连线 / 13 组，由 `_build_drama_v3.py` 生成）
- ComfyUI 本体（`127.0.0.1:8188`）

> ⭐ **迁移只动 `drama_desktop/` 这一层**。节点包与工作流 JSON **一个字都不改** —— 这是硬约束。

### 2.3 数据契约（迁移必须逐字节保持）

| 契约 | 内容 | 为什么不能变 |
|---|---|---|
| `分镜表.csv` | **严格 5 列**：`镜号,画面提示词,台词,时长,运镜`；`utf-8-sig`；`\r\n` 行尾 | 下游节点（取镜/配音/字幕/合成）**按位置取列**，加列即全线错位 |
| `shots_meta.json` | 扩展字段（gen_mode/engine/ref_image/ref_scene/ref_video/status/emotion/people），键 = **位置号** | 键用前端 sid 会「meta 静默失联」（实测踩到，连定妆照一起丢） |
| `镜NNN_vN.png` / `镜NNN.mp4` / `镜NNN.wav` | 产物命名 + 版本后缀 | `scan_artifacts` 正则 `镜\s*(\d+)` + `_v(\d+)$` 解析 |
| `/api/*` 响应形状 | 见 §3.2 | 新前端要与旧后端联调，必须一致 |

---

## 三、逐模块迁移分类（a/b/c/d）

> 分类含义：
> **(a)** 必须用 Go 重写 · **(b)** 保留 Python 作 sidecar/子进程 · **(c)** 移植到 React+Semi · **(d)** 原样不动

| # | 模块 | 行数 | 分类 | 理由 |
|---|---|---|---|---|
| 1 | `app.py` HTTP 服务 / 路由 | ~600 | **(a) Go 重写（薄）** | Wails 自带 `Bind`/`Events`，HTTP 层整体消失；路由变 Go 方法绑定 |
| 2 | `app.py` 阶段编排（`_drive`/`_run_stage`/`start_plan`） | ~400 | **(a) Go 重写** | 纯控制流（串行 plan 循环 + 进度快照），Go 重写清晰；且要与 Wails Events 集成 |
| 3 | `app.py` 参数模型（`DEFAULT_SETTINGS`/`params_to_values`/`ALLOW_EMPTY`） | ~250 | **(a) Go 重写** | 纯数据映射，无 Python 特性 |
| 4 | `app.py` 指纹函数（`shot_fingerprint`/`voice_fingerprint`） | ~90 | **(a) Go 重写** ⚠️ | 算法简单（`h*131+ord` 64 位滚动哈希），但**必须逐位复刻**，否则缓存签名与旧值不一致 |
| 5 | `app.py` 参考素材（`ref_pick_spec`/`handle_ref_upload`/`handle_ref_list`） | ~330 | **(a) Go 重写** | 文件 IO + 元数据读写，Go 更合适；含路径消毒（安全相关） |
| 6 | `app.py` 只读报告（`consistency_report`/`nts_report`/`shots_payload`） | ~150 | **(a) Go 重写**（转调 b） | 组装逻辑简单，底层算法留给 Python |
| 7 | `app.py` 静态文件 / artifact 服务 | ~120 | **(a) Go 重写（消失）** | Wails `AssetServer` 直接托管前端；artifact 走 `Bind` 或本地 file 协议 |
| 8 | **`wfcore.py` 全部** | **1433** | **(b) 保留 Python** 🔴 | ⭐ **最大风险点**，详见 §3.1。ComfyUI 版本强耦合 + 5+ 静默失效坑，重写=重踩 |
| 9 | `comfy.py` HTTP 客户端 | ~175 | **(a) Go 重写** | `net/http` + 重试 + `Proxy: nil`（Go 里更干净地绕开系统代理） |
| 10 | `comfy.py` WebSocket 监听 | ~130 | **(a) Go 重写** ✅ | ⭐ **Go 有现成 `gorilla/websocket`**（Wails 依赖树里就有），**手写 WS 帧编解码整个消失** |
| 11 | `comfy.py` `JobRunner` 状态机 | ~200 | **(a) Go 重写** | 状态机 + 事件映射，Go goroutine + channel 更自然 |
| 12 | `storyboard.py` CSV/JSON 读写 | ~260 | **(a) Go 重写** ⚠️ | 必须严格保持 `utf-8-sig` + `\r\n` + 5 列 + 原子写 + 备份 |
| 13 | `storyboard.py` 编辑操作（add/delete/move/merge/split） | ~90 | **(a) Go 重写** | 纯列表操作 |
| 14 | `storyboard.py` NTS（情绪/人物） | ~140 | **(a) Go 重写** | 解析规则（`parse_emotion` 宽容解析）必须逐条复刻 |
| 15 | `storyboard.py` `scan_artifacts` | ~60 | **(a) Go 重写** ⚠️ | 正则 + 版本号解析必须与旧版一致 |
| 16 | `consistency.py` | 398 | **(b) 保留 Python** | 依赖 **PIL + numpy**，ComfyUI 自带 Python 已有；Go 生态需 cgo/第三方，不值当 |
| 17 | `ui/index.html` | 347 | **(c) React+Semi 重写** | 结构化为组件树 |
| 18 | `ui/app.js` | 2224 | **(c) React+Semi 重写** | 无框架 DOM 直操 → React 组件 + hooks |
| 19 | `ui/style.css` | 855 | **(c) 部分保留** | 4 皮肤 CSS 变量 → Semi Design Token；布局类保留为自定义 CSS |
| 20 | `_pack.py` / `_deploy/` | — | **(d) 不动** | 与桌面端运行时无关 |
| 21 | `nodes.py` / 工作流 JSON | — | **(d) 不动** | 硬约束 |
| 22 | `data/settings.json` / 产物 | — | **(d) 不动** | 用户数据 |

**汇总**：
- **(a) Go 重写**：约 **2400 行** Python（HTTP 层 + 编排 + 客户端 + CSV/元数据）
- **(b) Python sidecar**：约 **1830 行**（`wfcore.py` 1433 + `consistency.py` 398）🔴
- **(c) React+Semi**：约 **3400 行**前端（JS/HTML/CSS）
- **(d) 不动**：节点包、工作流、脚本、用户数据

### 3.1 🔴 风险量化：为什么 `wfcore.py` 不能贸然重写

`wfcore.py` 是本项目**最难、最值钱、最不可替代**的一块。它的每一行几乎都对应一个**实测踩出来的坑**：

| 坑 | 后果 | 在 wfcore 的位置 |
|---|---|---|
| **裸别名被静默丢弃** | 界面改了参数、ComfyUI 返回 HTTP 200、`node_errors` 为空，**值根本没进工作流** | `bare_alias_map` / `rename_to_dynamic_names` / `validate_prompt` 的 `dynamic_alias_bare`（阻塞级） |
| **动态输入必须点号全名** | `model.aspect_ratio` vs `aspect_ratio` | `finalized_schema`（镜像 `comfy_api.latest._io.parse_class_inputs`） |
| **控件名映射双规则** | 规则 A（`inputs[].widget.name` 逐位对应）+ 规则 B（回退 `/object_info` 声明顺序） | `widget_names`（实测覆盖 61 节点） |
| **`ImpactSwitch` 自动增长槽位** | 节点用 `inspect.stack()` 探测调用方，`/object_info` 看不到 `input2+`，但校验器放行 | `dynamic_slot_prefix` |
| **bypass 链路重定向** | 节点被绕过时输出要重定向到类型匹配的上游 | `resolve_output` + bypass 映射 |
| **校验必须与 ComfyUI 一样宽松** | 太严会误拦合法工作流（min/max 只是提醒、未声明输入不报错） | `validate_prompt` + `WARN_KINDS` |
| **厂商面板按接线动态发现** | 不写死名单，按「上游输出类型」找 `ImpactSwitch` | `engine_roles` / `find_switch_with_upstreams` |
| **成本护栏剔除未选中分支** | 不剔除会谎报「14 个计费节点」 | `_switch_selected_nodes` / `cost_report` |

**量化评估**：

| 维度 | 评估 |
|---|---|
| 代码量 | 1433 行（占 Python 内核 17.5%，但**认知密度最高**） |
| 依赖外部版本 | ⭐ **强**：直接镜像 ComfyUI `execution.py` / `comfy_api.latest._io` 的内部行为，**ComfyUI 升级可能打破** |
| 已知缺陷历史 | 至少 **5 次**因这块的静默失效导致线上故障（见 MEMORY.md 铁律 5/6/12/16） |
| 重写风险 | 🔴 **高**。Go 重写需要：① 重新逆向 ComfyUI 的 `validate_inputs`/`get_finalized_class_inputs`；② 复刻全部 8 类坑的防护；③ 用**真实 ComfyUI**（97 节点工作流）逐条回归 |
| 重写收益 | 🟡 **中低**。这块是**纯 CPU 文本处理**，Python 与 Go 性能差异对用户不可感知（毫秒级） |
| **结论（⭐ 已定）** | ⭐⭐ **保留 Python 作为 sidecar**（用户决策 1）。先让 sidecar 在 P0/P1 跑通；**后续再按模块渐进移植到 Go**（见 §3.3 渐进移植路线），每个模块搬完都要过「字节级一致 + 静默失效回归」双重判据 |

**同理 `consistency.py`**：依赖 PIL + numpy（ComfyUI Python 已有），Go 侧要引入图像库（cgo 或纯 Go 实现），性价比低 → **保留 Python**。

### 3.2 sidecar 的接口设计（`wfcore.py` 怎么被 Go 调用）

现役 `wfcore.py` 是**纯函数模块**（无状态、无 IO 副作用，除 `load_workflow` 读文件），**天然适合做 sidecar**：

```
Go 进程 ──(stdin/stdout JSON-RPC 或 本地 HTTP)──> python wfcore_service.py
```

三种方案对比：

| 方案 | 优点 | 缺点 | 结论 |
|---|---|---|---|
| **A. 子进程 + stdio JSON-RPC** | 无端口占用、生命周期随主进程、无网络 | 需自己写 framing；调试稍麻烦 | ⭐ **已定（用户决策 4）** |
| **B. 本地 HTTP（复用现役 `app.py` 部分路由）** | 现役代码几乎不用改；可单独测试 | 占端口；系统代理坑（需 `NO_PROXY`）；进程管理复杂 | 已排除 |
| **C. 启动时一次性 exec（每次调用起进程）** | 最简单 | 每次调用冷启动 Python（~0.5s），首屏会慢 | 已排除 |

**已定接口面（只暴露 wfcore 的纯函数 + 文件读写）**：

| RPC 方法 | 对应 Python | 说明 |
|---|---|---|
| `wf.load` | `load_workflow` + `WorkflowDoc` | 返回节点/连线索引 |
| `wf.to_api` | `to_api_prompt` | UI→API + report |
| `wf.roles` | `resolve_roles` + `engine_roles` | 角色 + 引擎分组 schema |
| `wf.apply` | `apply_overrides` | 写值 + applied/skipped |
| `wf.validate` | `validate_prompt` + `blocking` | 错误列表 |
| `wf.cost` | `cost_report` | 成本摘要 |
| `sb.*` | `storyboard` 全部 | CSV/meta 读写与 CRUD（也可 Go 直做） |
| `cons.check` | `consistency.check_episode` | 一致性报告 |

> ⭐ **关键**：sidecar 只做「**纯计算**」，**不做网络请求**（ComfyUI 通信留在 Go，用 `gorilla/websocket` + `net/http`）。这样 sidecar 无状态、易测、崩溃不影响任务。

### 3.3 ⭐ 渐进移植路线（sidecar → Go，用户决策 1 的后半段）

> **前提**：sidecar **不是终点**，而是**先跑通的稳定基线**。Go 外壳稳定后，按模块**逐个**把 sidecar 里的能力搬到 Go。
> **原则**：**一次只搬一个模块**，搬完即验证，**不通过就回退到 sidecar**。

**移植顺序（按「依赖少 → 依赖多、风险低 → 风险高」排序）**：

| 批次 | 模块 | 对应 Python | 难度 | 备注 |
|---|---|---|---|---|
| 第 1 批 | `scan_artifacts` 产物清点 | `storyboard.scan_artifacts` | 🟢 低 | 纯正则 + 文件列举，先搬它练手 |
| 第 2 批 | CSV/meta 读写 + 编辑操作 | `storyboard.read_shots`/`write_shots`/`read_meta`/`write_meta`/`add/delete/move/merge/split` | 🟢 低 | 编码/行尾/5 列/原子写/备份是全部难点 |
| 第 3 批 | NTS 解析 | `storyboard.parse_emotion`/`parse_people`/`emotion_diagnosis`/`people_index`/`people_missing` | 🟡 中 | 宽容解析规则要逐条复刻 |
| 第 4 批 | 成本护栏 | `wfcore.billing_nodes`/`_switch_selected_nodes`/`cost_report` | 🟡 中 | 纯函数，但「剔除未选中分支」是准确性关键 |
| 第 5 批 | 角色/引擎定位 | `wfcore.resolve_roles`/`engine_roles`/`find_switch_with_upstreams` | 🟠 中高 | 按接线拓扑发现，不写死名单 |
| 第 6 批 | UI→API 转换 | `wfcore.to_api_prompt`/`widget_names`/`rename_to_dynamic_names`/`finalized_schema` | 🔴 高 | 全项目最险；**必须最后搬** |
| 第 7 批 | 离线校验 | `wfcore.validate_prompt`/`bare_alias_map`/`dynamic_slot_prefix` | 🔴 高 | 要「与 ComfyUI 一样宽松」 |
| 第 8 批 | 一致性校验 | `consistency.check_episode` | 🟠 中高 | 需 Go 图像库（pHash + HSV 直方图）；**性价比最低，可长期留在 Python** |

**⭐ 每个模块「搬完」的可验证判据（缺一不可）**：

1. **字节级一致**：对**同一输入**，Go 实现与 sidecar 的输出必须**逐字节相同**
   - 判据：对同一份 97 节点工作流 + 同一份 `settings.json` + 同一份 `分镜表.csv`，
     分别调用 Go 版与 Python 版，`md5(输出) == md5(输出)`。
   - 对 `to_api_prompt` 这类产物：**对整个 API prompt 做 canonical JSON 序列化后比 md5**（键序必须固定）。
2. **静默失效坑回归全绿**：该模块涉及的坑，其专项回归测试**全部通过**（见 §3.1 的 8 类坑表）。
   例：搬 `to_api_prompt` 后，必须验证「裸别名 → `dynamic_alias_bare` 阻塞级报错」仍生效。
3. **真实 ComfyUI 端到端**：用真实 8188 + 真实工作流跑一次对应阶段，`node_errors` 为空、`success`。
4. **双跑对拍**：Go 版与 Python 版**同时存在**（feature flag 切换），线上先切 1% → 观察 → 全量。
5. **回退开关**：任何时刻能把该模块切回 Python sidecar（配置项），不需要重新构建。

**移植期的形态**：sidecar 从「一整块」逐渐缩小，Go 侧逐模块接管：

```
P0/P1（起点）：  Go 外壳 ──stdio──► sidecar{wfcore + consistency + storyboard}   ← 全在 Python
第 1~3 批后：    Go{storyboard + NTS} ──stdio──► sidecar{wfcore + consistency}
第 4~7 批后：    Go{wfcore 全部}      ──stdio──► sidecar{consistency}
第 8 批（可选）：Go{全部}              （sidecar 可移除，或保留 consistency）
```

> ⚠️ **不要跳批**：第 6/7 批（UI→API + 校验）**必须最后做**，且**必须先有第 1~5 批打下的
> 完整回归测试基础设施**（能自动对拍、能自动跑 8 类坑的专项用例），否则等于裸奔重写。

---

## 四、新架构设计

### 4.1 进程与分层

```
┌──────────────────────────────────────────────────────────────┐
│  Wails 应用进程（Go 1.26.x · 锁定）                            │
│                                                                │
│  ┌────────────────────────┐   Bind（自动生成 TS 类型）          │
│  │  Go 后端（app.go）       │◄──────────────────────────┐      │
│  │  · 阶段编排（7 阶段）    │                            │      │
│  │  · 参数模型             │   Events（运行时事件）      │      │
│  │  · ComfyClient(net/http)│───────────────────────────►│      │
│  │  · WSListener(gorilla)  │   job:progress / job:log   │      │
│  │  · JobRunner(goroutine) │   job:done / job:error     │      │
│  │  · storyboard(Go)       │                            │      │
│  │  · wfcore client ───────┼──┐                         │      │
│  └────────────────────────┘  │                         │      │
│                               │ stdio JSON-RPC          │      │
│  ┌────────────────────────────▼──────────────────┐     │      │
│  │  Python sidecar（ComfyUI 自带 python.exe）      │     │      │
│  │  · wfcore.py（UI→API/校验/角色/成本）           │     │      │
│  │  · consistency.py（PIL+numpy 一致性）           │     │      │
│  └────────────────────────────────────────────────┘     │      │
│                                                          │      │
│  ┌────────────────────────────────────────────────┐     │      │
│  │  前端（WebView2 内嵌）                           │     │      │
│  │  React 18 + Semi UI 2.104 + Vite 5              │─────┘      │
│  │  · window.go.* 调用 Go 方法（Bind 生成）         │            │
│  │  · window.runtime.EventsOn(...) 收进度事件       │            │
│  └────────────────────────────────────────────────┘            │
└──────────────────────────┬───────────────────────────────────┘
                           │ HTTP + WebSocket
                  ┌────────▼────────┐
                  │ ComfyUI :8188   │  （常驻，不管起停）
                  └─────────────────┘
```

### 4.2 Wails ↔ React 绑定方式

Wails v2 的绑定模型（⭐ 本项目锁定 **v2.12.0**）：

```go
// main.go
type App struct{ ctx context.Context }

func (a *App) Bootstrap() (*BootstrapDTO, error)        { ... }
func (a *App) SaveSettings(patch map[string]any) (...)  { ... }
func (a *App) Shots() (*ShotsDTO, error)                { ... }
func (a *App) Run(req RunReq) (*RunResp, error)         { ... }
func (a *App) Stop() error                              { ... }
func (a *App) Job() (*JobSnapshot, error)               { ... }

func main() {
    app := &App{}
    wails.Run(&options.App{
        Title: "漫剧桌面端", Width: 1440, Height: 900,
        AssetServer: &assetserver.Options{Assets: assets},
        OnStartup: app.startup,
        Bind: []interface{}{app},
    })
}
```

前端（`wailsjs/go/main/App` 由 `wails dev`/`wails build` **自动生成**）：

```ts
import { Bootstrap, Run, Job, EventsOn } from '../wailsjs/go/main/App';
import { EventsOn as on } from '../wailsjs/runtime/runtime';

const boot = await Bootstrap();                 // 替代 GET /api/bootstrap
await Run({ mode: 'stage', stage: 'zone2', shots: [3] });
on('job:progress', (snap) => setProgress(snap)); // 替代 400ms 轮询 /api/job
```

⭐ **关键收益**：**轮询整个消失**。现役是前端每 400ms `GET /api/job`（`poll()`），新架构用 Wails **Events 推**（`job:progress` / `job:log` / `job:done`），进度更实时、无空转。

> ⚠️ **但要注意一条铁律的迁移**：MEMORY.md 铁律 19「**首屏路径禁止用重试型调用**」。
> 迁移后 `Bootstrap()` 内部**仍然**必须先调 `object_info_fast()`（1 次/6s/失败返回空），
> **绝不能**让 `Bootstrap` 因 ComfyUI 没起而阻塞 78 秒 → 新界面照样白屏。这条是**架构级**的，与语言无关。

### 4.3 ComfyUI 客户端放哪

**放 Go**（不在 sidecar）：

| 现役（Python） | 新（Go） | 收益 |
|---|---|---|
| `urllib` + 手写 `ProxyHandler({})` 绕代理 | `net/http` + `Transport{Proxy: nil}` | 更显式，且 **`NO_PROXY` 环境坑彻底消失** |
| 502 指数退避重试 | 同逻辑，Go 里 20 行 | 一致 |
| **手写 WebSocket**（帧编解码 ~130 行） | **`gorilla/websocket`**（Wails 依赖树已有） | ⭐ **删掉 130 行易错代码** |
| `JobRunner` 线程 + `threading.RLock` | goroutine + `sync.Mutex` + channel | 更自然 |
| `snapshot()` 带 5 秒锁超时降级 | Go `select` + `context.WithTimeout` | 同语义 |

⭐ **注意 `extra_data`**：`comfy_extra_data()`（云端鉴权）必须在 Go 侧注入到 `POST /prompt` 的 `extra_data`。这是**唯一**让 6 家出图 + 3 家编辑 + 5 家生视频云端节点拿到 Key 的通道，漏了就是「选了云端引擎必失败」。

### 4.4 进度流式（Events vs 轮询）

| 维度 | 现役（轮询） | 新（Wails Events） |
|---|---|---|
| 机制 | `setInterval(poll, 400)` → `GET /api/job` | Go 侧 `runtime.EventsEmit(ctx, "job:progress", snap)` |
| 延迟 | ≤400ms | ~即时 |
| 空转 | 每秒 2.5 次请求 | 0（仅状态变化时推） |
| 断线 | HTTP 失败静默 | Wails 内部 IPC，无需重连逻辑 |

**事件设计**（与现役 `snapshot()` 字段一一对应，保证前端逻辑可平移）：

```
job:progress  → { state, stage, shot, pct, elapsed, progress:{value,max},
                  done_nodes, total_nodes, current_label }
job:log       → { t, level, text }
job:outputs   → [{ node, label, files:[...], texts:[...] }]
job:done      → { state: 'done'|'error'|'stopped', error }
```

⭐ **必须保留现役的「唯一计算源」原则**：`jobProgressPct(s)`（第十轮抽出的唯一进度算法）
在 React 里应抽成 `useJobProgress()` hook / 纯函数，**四处（顶栏 pill / 底栏 / 抽屉 / 分镜卡）共用同一份**，
否则又会出现「两处显示不同的数」。

### 4.5 4 皮肤 → Semi Design Token / Dark Mode 映射

**现役**：`<html data-skin="light|dark|sepia|celadon">` + 4 组 CSS 变量覆盖（`ui/style.css` 的 `:root` 与 `[data-skin=...]`），存 `localStorage['drama.skin']`，首帧由 `index.html` 内联脚本处理防白闪。

**Semi 的机制**（已从本地文档 `content/advanced/dark-mode/index.md` 核实）：
- Semi **只认两态**：`document.body` 上的 `theme-mode='dark'`（存在=暗色，移除=亮色）。
- 提供全套 CSS Token：`--semi-color-primary` / `--semi-color-bg-0/1/2` / `--semi-color-text-0..3` / `--semi-color-border` / `--semi-color-fill-0..2` 等。
- 官方推荐 `body { color: var(--semi-color-text-0); background-color: var(--semi-color-bg-0); }`，业务组件自动继承。
- 局部明暗：`.semi-always-dark` / `.semi-always-light`（弹出层需配 `getPopupContainer`）。
- 定制主题：DSM 生成 npm 主题包，Vite 用 **`@douyinfe/semi-vite-plugin`** 接入。

**映射策略**（4 皮肤 → Semi）：

| 现役皮肤 | Semi 映射方式 | 实现 |
|---|---|---|
| **light** | Semi 原生亮色 | `body` 无 `theme-mode` |
| **dark** | Semi 原生暗色 | `body[theme-mode='dark']` |
| **sepia（护眼米黄）** | ⭐ 自定义主题变量覆盖 | 用 `--semi-color-bg-*` / `--semi-color-text-*` 覆盖成米黄色系；用 `[data-skin='sepia']` 选择器包一层 |
| **celadon（青瓷）** | ⭐ 自定义主色 | 覆盖 `--semi-color-primary*` 为青绿；同样用 `[data-skin='celadon']` |

**推荐的落地写法**（保留 `data-skin` 作为「皮肤」维度，`theme-mode` 作为「明暗」维度）：

```html
<!-- index.html 内联脚本（已有雏形，desktop-ui/index.html 已写） -->
<script>
(function () {
  var OK = ['light','dark','sepia','celadon'];
  var m = /[?&]skin=([a-zA-Z]+)/.exec(location.search);
  var s = (m && OK.indexOf(m[1].toLowerCase())>=0) ? m[1].toLowerCase() : null;
  if (!s) { try { s = localStorage.getItem('drama.skin'); } catch(e){} }
  if (!s || OK.indexOf(s)<0) s = 'light';
  document.documentElement.setAttribute('data-skin', s);
  // 只有 dark 走 Semi 原生暗色；sepia/celadon 是「亮色 + 换色板」
  if (s === 'dark') document.body.setAttribute('theme-mode','dark');
})();
</script>
```

```css
/* theme.css —— 用 Semi Token 覆写，而不是写死颜色 */
:root { /* 默认 = Semi 原生亮色，什么都不用覆盖 */ }

/* 护眼米黄：覆盖背景/文本/描边 token */
[data-skin='sepia'] {
  --semi-color-bg-0: #f6f1e4;
  --semi-color-bg-1: #fbf7ec;
  --semi-color-bg-2: #efe8d6;
  --semi-color-text-0: #3b3226;
  --semi-color-text-1: #5a4f3e;
  --semi-color-border: #ddd2ba;
}

/* 青瓷：亮底 + 青绿主色 */
[data-skin='celadon'] {
  --semi-color-primary:   rgba(var(--semi-teal-5), 1);
  --semi-color-primary-hover: rgba(var(--semi-teal-6), 1);
  --semi-color-primary-active:rgba(var(--semi-teal-7), 1);
  --semi-color-bg-0: #f2f7f4;
}
```

⚠️ **注意事项**：
1. **切换必须同步改 `body[theme-mode]`**，只改 `data-skin` 不够 —— Semi 组件不会跟随。
2. 首帧**必须内联**（`index.html`），否则暗色皮肤启动白闪（现役已踩过，注释写明「外链 app.js 太晚」）。
3. 若 sepia/celadon 下要「弹出层也跟着变」，Semi 的 `theme-mode` 是全局的，自定义皮肤靠 CSS 变量覆盖即可（比 `.semi-always-*` 更省事）。
4. **不要写死颜色** —— 现役 `style.css` 的注释明确警告：「新增样式时不要写死颜色，否则深色皮肤下会出现白底白字」。迁移后这条依然成立，且**必须只用 `--semi-*` token**。

### 4.6 分镜工作台 → Semi 组件映射

| 现役 UI | 现役实现 | Semi 组件 |
|---|---|---|
| 分镜卡片 | `shotCard()` 拼 HTML 字符串 | `<Card>` + `<Badge>` + `<Tag>` |
| 卡片网格 | `.sb-grid`（CSS Grid） | `<Row gutter><Col>` 或 CSS Grid 保留 |
| **拖拽重排** | `moveShotLocal` + HTML5 DnD | ⭐ **`@dnd-kit/core`（已装 6.3.1）** 或 Semi `DragMove` |
| 单镜「▶ 生成此镜 / 重生成此镜」 | 按钮文案随 `has_image` 变 | `<Button theme="solid" type={hasImage?'tertiary':'primary'}>` |
| 编辑抽屉（点卡片展开） | `#drawer` + `transform` | ⭐ **`<SideSheet>`** |
| 运镜下拉 | `cameraOptions(cur)` | `<Select>` |
| 景别下拉 | （项目书要求，现役缺失） | `<Select>` |
| 生成方式（文生图/图生图/文生视频） | `GEN_MODES` | `<Select>` 或 `<RadioGroup>` |
| 参考图上传（多张定妆照槽） | `charSlotHtml` + `<input type=file>` | ⭐ **`<Upload>`** + `<Avatar>` 缩略图 |
| 参考视频（复用已生成片段） | `pickClipRefVideo` | `<Select>` + `<Upload>` |
| 进度条（四处常驻） | `jobProgressPct` + 4 个 DOM | ⭐ **`<Progress>`**（`stroke`/`percent`） |
| 情绪曲线 SVG | `emotionCurveSvg` 手写 SVG | 保留手写 SVG（Semi `Chart` 是 plus 包，可评估） |
| 角色 chip | 手写 | `<Tag>` |
| 一致性角标 | `consBadgeFor` | `<Badge>` / `<Tag>` |
| 剧情体检面板 | `#sbNtsPanel` | `<Card>` + `<Collapse>` + `<Timeline>`（诊断建议） |
| 批量粘贴提示词 | `prompt()` 弹框 | ⭐ **`<Modal>`** + `<TextArea>` |
| 成本确认 | `confirm()` | ⭐ **`<Modal>`**（列计费引擎 + 放大倍数） |
| Toast / 提示 | `setBanner` | ⭐ **`<Toast>` / `<Banner>`** |
| 步骤条（7 阶段） | 底栏 7 个按钮 | `<Steps>` + `<Button>` |
| 模块总览 / 吸顶导航 | `MODULES` + `modNav*` | ⭐ **`<Tabs>` / `<Nav>` / `<Anchor>`** |
| 空态（还没有分镜） | `sbHint` 文本 | ⭐ **`<Empty>` + `@douyinfe/semi-illustrations`** |
| 加载态 | 无 | ⭐ **`<Skeleton>`** |
| 工作流自检报告 | `checkWorkflow` → 弹框 | `<SideSheet>` + `<Table>`（控件名来源分布） |
| 引擎厂商联动面板（4 组） | `renderEngineGroups` 手写 | `<Form>` + `<Select>` + `<InputNumber>` + `<Switch>` |

⭐ **强烈建议用 `<Form>`**：现役 `FIELDS` 数组 + 手写 `collect()`/`autosave()`，Semi 的 `<Form>` 有受控值 + 校验 + 布局，能显著减少样板。但要注意：**autosave 的时机语义必须保持**（`image_local` 的 change 会写 `/api/settings`，无头测试必须打隔离实例）。

---

## 五、分阶段迁移计划（P0 / P1 / P2）

> **总原则**：① **现役 Python 端全程不动、保持可用**；② 新栈并行开发；③ **每阶段有可验证的验收判据**；④ 不追求一次性切换。

### P0 · 前端先行（不装 Go/Wails，先把 React+Semi 界面做出来）

> ⭐ **用户决策 3**：**暂不安装 Go / Wails**。P0 **不依赖 Go 工具链** ——
> 前端对着**现役 Python 后端（8760）**联调即可推进（`desktop-ui/vite.config.ts` 已配好 `/api` proxy → `127.0.0.1:8760`）。
> **Go 工具链的安装在 P1 入口**（见下方 P1-0）。

| # | 交付物 | 具体内容 | 验收判据 |
|---|---|---|---|
| P0-1 | **前端骨架 + 主题**（由前端工作者填充） | `desktop-ui/src/`：`main.tsx` + `App.tsx` + `AppShell`；`ConfigProvider`（zh-CN）；`theme-mode` 4 皮肤 | 4 个皮肤 chip 点击即切；刷新后保持；无白闪；`npm run build` 通过 |
| P0-2 | **前端 API 层** | `src/api/`（对齐现役 `/api/*` 响应形状）+ `src/store/` | 对着现役 8760 能拿到真实 `bootstrap`/`shots` |
| P0-3 | **分镜工作台（只读 + 编辑）** | `ShotCard`/`StoryboardPage`；`<Card>`/`<Badge>`/`<Empty>`/`<Skeleton>`/`<SideSheet>` | 渲染真实分镜；空态 `<Empty>`；编辑保存后 CSV 严格 5 列 + `utf-8-sig` + `\r\n` |
| P0-4 | **进度（四处常驻）** | `useProgress` hook（唯一计算源）+ `<Progress>` × 4 | 四处百分比数值一致；进度条真实像素宽度 > 0 |
| P0-5 | **各设置页** | `SetupPage`/`StylePage`/`LlmPage`/`MediaPage`/`OutputPage`/`EpisodePage` | 与现役 bootstrap 字段逐项对齐；autosave 语义一致 |
| **P0 验收** | | **React+Semi 界面能对着现役 Python 后端完整跑起来** | ⭐ 里程碑（**不装 Go 即可达成**） |

### P1 · Go 外壳接入（⭐ 入口：安装工具链）

| # | 交付物 | 具体内容 | 验收判据 |
|---|---|---|---|
| **P1-0** | ⭐ **工具链就绪（P1 入口）** | **此刻才安装**：`winget install GoLang.Go --version 1.26.9` → `go install github.com/wailsapp/wails/v2/cmd/wails@v2.12.0`；`wails doctor` 全绿 | `go version` → **go1.26.x**；`wails version` → **v2.12.0**；`wails doctor` 报告 WebView2/Node/Go 均 OK |
| P1-1 | **Wails 项目骨架** | `E:\漫剧工作流\drama-wails\`；`main.go` + `app.go` + `wails.json`；`go.mod` 锁 `wails/v2 v2.12.0`；接入 `desktop-ui/dist` | `wails dev` 能打开窗口，显示 P0 的 React 页面 |
| P1-2 | **Go：ComfyUI 客户端** | `net/http`（Proxy:nil + 502 重试）+ `gorilla/websocket` + `JobRunner`（goroutine） | 对真实 8188：`ping` OK；提交**最小图**（2 节点）拿到 `success`；`node_errors` 能读到 |
| P1-3 | **Go：sidecar 通道** | `wfcore_service.py`（stdio JSON-RPC 包 `wfcore.py`）+ Go 侧 client | `wf.load`/`wf.to_api` 对真实 97 节点工作流返回与现役 Python **逐字节一致**的 prompt（用现役 `app.py` 输出做基准对拍） |
| P1-4 | **Go：编排骨架** | 7 阶段定义 + `prune_to_ancestors` + `detach_zone1_dependency` + `run_stage` + Events 推送 | 跑 **zone0**（零成本、秒出）成功；Events 能推 `job:progress`/`job:done` |
| P1-5 | **单镜重跑（核心）** | Go `shot_fingerprint` **逐位复刻** Python 算法；`cache_bust` 注入；单镜卡片「生成/重生成」 | ⭐ **铁律 1**：重跑第 K 镜，其余镜产物 **mtime + md5 字节级不变** |
| P1-6 | **分镜编辑** | `<SideSheet>` 编辑 + `<Form>`（提示词/台词/时长/运镜/景别）；保存走 Go `save_shots` | 保存后 `分镜表.csv` 严格 5 列 + `utf-8-sig` + `\r\n`；`shots_meta.json` 键=位置号 |
| P1-7 | **拖拽重排 / 增删合并** | `@dnd-kit` 或 Semi `DragMove`；`move/merge/split` 走 Go | 重排后 `镜号` 重新编号 1..N；meta 不丢（**铁律 17**） |
| P1-8 | **参考素材上传** | `<Upload>` 多张定妆照槽 + 场景图 + 参考视频；Go `handle_ref_upload` | 落盘 `refs/<kind>/`；路径消毒（挡 `../`）；meta 记 list |
| P1-9 | **成本护栏** | `<Modal>` 确认（列计费引擎 + 按镜放大倍数） | zone0/zone1/voice/srt/compose 报 **0**；zone2（24 镜）报 **1 × 24** |
| P1-10 | **引擎厂商面板（4 组）** | `<Form>` + 联动（选厂商→模型→该档参数） | 与现役 `/api/bootstrap` 的 `engine_groups` **逐字段一致**；改了真写进 prompt |
| P1-11 | **进度常驻四处** | `<Progress>` × 4（顶栏/底栏/抽屉/卡片）；`useProgress` 唯一源 | 四处百分比**数值一致**；进度条真实像素宽度 > 0 |
| P1-12 | **无重试首屏** | `Bootstrap()` 内部用 `object_info_fast()`（1 次/6s/失败空） | ⭐ **铁律 19**：ComfyUI 没起时 `Bootstrap` **≤ 3 秒**返回，界面不白屏 |
| P1-13 | **NTS 剧情体检** | 情绪曲线 SVG + 节奏诊断 + 角色 chip；Go 转调 sidecar `sb.*` | 与现役 `/api/nts` 输出一致 |
| P1-14 | **一致性检查** | `<SideSheet>` 报告 + 卡片角标；Go 转调 sidecar `cons.check` | 纯只读（不写任何产物）；离群检测与现役一致 |
| **P1 验收** | | **「分镜级可干预 + 单镜重生成」闭环在新栈可用（Go 外壳 + Python sidecar）** | ⭐⭐ 用户诉求的核心 |

### P2 · 收尾与切换

| # | 交付物 | 具体内容 | 验收判据 |
|---|---|---|---|
| P2-1 | **全流程 + 分步执行** | 一键全流程 + 7 阶段按钮 + 停止 | 与现役 `handle_run` 的 plan 生成逻辑一致 |
| P2-2 | **产物预览 / 打开目录** | `<Image>` / `<video>` 预览；`open_in_os` 走 Go | 只允许读输出根目录内文件（**安全**） |
| P2-3 | **打包 exe** | `wails build` → 单 exe（含 sidecar 的 Python 依赖处理） | 目标机（有 WebView2）双击可运行 |
| P2-4 | **并行验证 / 切换** | 新旧双跑对拍（同输入 → 同 prompt / 同产物）；灰度切换 | ⭐ **对拍全绿**后才切换默认入口 |
| P2-5 | **旧前端退役（⭐ 不等于删除）** | `drama_desktop/ui/` **停止维护、不再迭代**；但**整个 `drama_desktop/` 目录至少保留一个发布周期**作为可回退的完整可用工具，**期间不删任何文件** | 见下方「退役 vs 删除」 |
| **P2 验收** | | **新栈成为默认入口，旧端（完整目录）可回退** | ⭐⭐⭐ 迁移完成 |

#### P2-5 详述：「退役」与「删除」的区别（⭐ 用户决策 4）

| 概念 | 含义 | 本项目怎么做 |
|---|---|---|
| **退役（decommission）** | 该部分**不再维护、不再迭代、不再加新功能**；但**文件仍在磁盘上**，仍可运行 | `drama_desktop/ui/` 退役 —— 新界面验收通过后，**不再改 `ui/*`**；`app.py`/`wfcore.py` 等**也不再加新功能**（除非修 P0 级 bug） |
| **删除（delete）** | 文件从磁盘移除 | ⛔ **本周期内不做**。`drama_desktop/` **一个文件都不删** |

**回退窗口（保留期）规则**：

1. **起点**：新界面 **P2-4 验收通过**（新栈成为默认入口）之日。
2. **时长**：**至少一个发布周期**（即新栈至少发布/自用一轮，确认稳定）。
3. **期间约束**：`drama_desktop/` 目录**原样保留**，包括 `ui/`、`app.py`、`wfcore.py`、`comfy.py`、`storyboard.py`、`consistency.py`、`.bat`、备份文件 —— **不删、不移动、不改名**。
4. **回退方式**：双击原 `漫剧桌面端.bat`（或 `python app.py --port 8760 --no-browser`）即可用**完整旧版**；这是**进程级**回退（两套独立应用），不是「同一进程两套前端」。
5. **结束条件（同时满足才可归档/删除）**：
   - ✅ 新栈已稳定运行 **≥ 1 个发布周期**，无 P0/P1 级缺陷；
   - ✅ 新栈的 **sidecar 已按 §3.3 移植到第 5 批或更后**（说明 Python 侧能力已被 Go 接管大半）；
   - ✅ **用户显式确认**可以归档。
6. **归档方式（而非直接删）**：满足上述条件后，**先打包快照**（zip 到 `E:\漫剧工作流\归档\`），**再**考虑删除；快照至少再保留一个周期。

> ⚠️ **不要因为「新界面好看」就提前删旧端** —— 旧端是**唯一经过 15 轮真实踩坑验证**的工具；
> 新栈在 sidecar 全部移植完之前，**内核仍是 Python**。删早了等于把唯一可回退的完整工具毁掉。

### 迁移期可用性保障（硬要求）

| 措施 | 说明 |
|---|---|
| **现役端不动** | `drama_desktop/` **零改动**（本次已确认：未修改任何文件）。用户始终能双击 `漫剧桌面端.bat` 用旧版 |
| **旧前端退役 ≠ 删除** | ⭐ 新界面验收通过后，`drama_desktop/ui/` **不再维护、不再迭代**；但**整个 `drama_desktop/` 目录至少保留一个发布周期**作为完整可用工具，**期间不删任何文件**（详见 P2-5） |
| **端口隔离** | 旧端继续 `8760`；新端（若 sidecar 走 HTTP）用 `8770+`；测试用 `8792+` |
| **数据共享只读** | 新端**先只读** `分镜表.csv` / `shots_meta.json`，写入前先做双跑对拍 |
| **双跑对拍** | 同一输入分别喂旧/新，比对 `build_prompt` 输出、`分镜表.csv` 字节、产物 md5 |
| **回退点** | 每个阶段结束在 `E:\漫剧工作流\` 留一份可运行快照 |

---

## 六、决策回顾（⭐ 已由用户拍板）

> ⭐ **本节记录决策的来龙去脉；四项决策的正式结论见 §八。以下全部为「已定」，不再待确认。**

### 决策 1 ⭐⭐（已定）：`wfcore.py`（+`consistency.py`）—— 重写 Go 还是保留 Python sidecar？

| 方案 | 工作量 | 风险 | 收益 |
|---|---|---|---|
| **A. 保留 Python sidecar** ⭐ **已定** | 低（写 ~200 行 RPC 包装） | 🟢 低（battle-tested 代码不动） | 保住 8 类静默失效防护；性能无影响 |
| **B. Go 完全重写** | 🔴 高（1433 行 + 重新逆向 ComfyUI 内部行为） | 🔴 高（需用真实 97 节点工作流逐条回归，重踩全部坑） | 单二进制、无 Python 依赖 |
| **C. 渐进移植**（先 A，后逐模块移植 + 双跑对拍） ⭐ **已定（后续阶段）** | 中 | 🟡 中 | 兼顾 |

**⭐ 已定：A（先）→ C（后）** —— 先让 sidecar 在 P0/P1 跑通，**后续再按模块渐进移植到 Go**（见 §3.3）。
理由：这块是纯 CPU 文本处理，Go 的收益（性能）**用户完全不可感知**，
而重写的风险（静默失效）**用户立刻可感知**（就是「界面改了参数没生效」那类最难查的 bug）。

### 决策 2（已定）：现有 vanilla-JS 前端要不要留作 fallback？

| 选项 | 说明 |
|---|---|
| **A. 不留 fallback 前端** ⭐ **已定** | React 版验收通过后，旧 `ui/` **退役**（不再维护、不再迭代）。避免两套前端同时维护 |
| **B. 留** | 保留 `ui/` + `app.py` 作为「保底界面」。代价：两套 UI 双份维护 |

**⭐ 已定：A** —— 但**整个 `drama_desktop/` 目录至少保留一个发布周期**作为**进程级**回退
（不是「同一进程两套前端」，而是「两套独立应用」）。**退役 ≠ 删除**，详见 P2-5。

### 决策 3 ⭐（已定）：Go 1.26 / Wails v2.12 严格锁定

| 项 | 锁定值 | 备注 |
|---|---|---|
| Go | ⭐ **1.26.x**（最新补丁 1.26.9） | **不用** 1.27；安装须显式 `--version 1.26.9`（winget 默认给 1.27.0） |
| Wails | ⭐ **v2.12.0** | **不用** v2.16；`go install ...@v2.12.0`，`go.mod` 也锁 `v2.12.0` |

**⭐ 已定：严格锁定 Go 1.26.x + Wails v2.12.0。** 兼容性已核实（v2.12 要求 `go ≥ 1.22`）。
⚠️ **风险提示**：Wails v2 线已到 **v2.16.0**，锁定 v2.12 意味着**放弃后续修复**（详见 §1.3）。

### 决策 4（已定）：sidecar 通信方式

| 选项 | 说明 |
|---|---|
| **A. stdio JSON-RPC** ⭐ **已定** | 无端口、无代理坑、生命周期随主进程 |
| **B. 本地 HTTP** | 可复用现役 `app.py` 部分路由；但有端口 + `NO_PROXY` 坑 |

**⭐ 已定：A**。本机有系统代理坑（`HTTP_PROXY=http://127.0.0.1:52206` 会代理本地请求 → 502），**stdio 天然免疫**。

### 决策 5（已定）：迁移优先级 —— 先做前端

| 选项 | 说明 | 适合 |
|---|---|---|
| **A. 先 React+Semi 前端，后接 Go** ⭐ **已定** | 前端对着**现役 Python 后端（8760）**开发，UI 先跑起来；**Go 工具链到 P1 才装** | ⭐ 用户能**最快看到新界面** |
| **B. 先 Go 后端，后做前端** | 后端对拍先行，前端最后 | 已排除 |

**⭐ 已定：A**。理由：① `desktop-ui/vite.config.ts` 已配好 proxy → `127.0.0.1:8760`；
② 前端是用户**看得见**的部分，先做能快速验证方向；③ **P0 完全不依赖 Go 工具链**（对应决策 3）。

---

## 七、风险登记册

| # | 风险 | 等级 | 影响 | 对策 |
|---|---|---|---|---|
| R1 | `wfcore.py` 重写引入静默失效 | 🔴 高 | 界面改了参数不生效（最难查） | **保留 sidecar**；若必须重写，双跑对拍 + 真实 97 节点回归 |
| R2 | `分镜表.csv` 编码/行尾/列数被改坏 | 🔴 高 | 下游全线错位 | Go 侧写死 `utf-8-sig` + `\r\n` + 5 列；**字节级断言** |
| R3 | `shots_meta.json` 键从「位置号」变「sid」 | 🔴 高 | meta 静默失联（情绪曲线/定妆照一起丢） | 键**恒用位置号**（铁律 17）；保存路径断言 |
| R4 | 首屏用重试型调用 → 白屏 | 🟠 中 | ComfyUI 没起时界面白屏 78s | `Bootstrap()` 用 `object_info_fast()`（铁律 19） |
| R5 | `cache_bust` 指纹算法与旧版不一致 | 🟠 中 | 单镜重跑缓存行为异常（要么不跑、要么全跑） | **逐位复刻** `h*131+ord` 64 位；用现役输出做基准对拍 |
| R6 | 4 皮肤映射到 Semi 后「白底白字」 | 🟠 中 | 深色/米黄皮肤下不可读 | 只用 `--semi-*` token；不写死颜色；4 皮肤逐一目视 + 截图 |
| R7 | sidecar Python 解释器不对 | 🟠 中 | `consistency` 报缺 PIL/numpy | 必须用 `E:\ComfyUI-aki\ComfyUI-aki-v3.2\python\python.exe` |
| R8 | Wails 打包后 sidecar 路径/依赖丢失 | 🟠 中 | exe 在别的机器跑不起来 | P2-3 专项处理；先确认目标机有 WebView2 |
| R9 | Go 未装导致 P1 无法启动 | 🟡 低 | 阻塞 | ⭐ **已定：暂不安装**（P0 前端先行）；P1 入口执行 `winget install GoLang.Go --version 1.26.9`（已验证可用） |
| R10 | 系统代理拦截本地请求 | 🟡 低 | 502 | sidecar 用 stdio（免疫）；Go 侧 `Transport{Proxy:nil}` |
| R11 | ⭐ **锁定 v2.12 放弃后续修复** | 🟡 低 | 拿不到 v2.13~v2.16 的 bug 修复 | 已定为**有意取舍**（见 §1.3）；Wails v2 内小版本 API 兼容，将来升级只需改 `go.mod` 一行（不在本次范围） |
| R12 | ⭐ **sidecar 渐进移植引入回归** | 🟠 中 | 搬到 Go 的模块出现静默失效 | 强制「**字节级一致 + 8 类坑回归全绿 + 真实端到端**」三重判据（§3.3）；保留 feature flag 随时切回 Python |
| R13 | ⭐ **过早删除旧端** | 🟠 中 | 失去唯一可回退的完整工具 | **退役 ≠ 删除**；`drama_desktop/` 至少保留一个发布周期，先打包归档再谈删除（P2-5） |

---

## 八、⭐ 已确认的决策（用户拍板）

> **本节为最高优先级结论。正文中所有与之冲突的表述均已同步修正。**
> 拍板日期：2026-10-13。

### 决策 1 —— `wfcore.py` + `consistency.py`：保留 Python sidecar，后续再渐进移植到 Go

| 项 | 已定内容 |
|---|---|
| **P0/P1 方案** | ⭐ **sidecar 是 P0/P1 的正式方案**（不是临时过渡）。`wfcore.py`（1433 行）+ `consistency.py`（398 行）**原样保留为 Python sidecar**，经 **stdio JSON-RPC** 被 Go 调用 |
| **P1 之后的路线** | ⭐ **渐进移植到 Go**（见 §3.3）：按 8 个批次逐个搬，**一次一个模块**，搬完即验证 |
| **每个模块搬完的判据** | ① **字节级一致**：同一输入下 Go 输出与 sidecar 输出 `md5` 相同；② **静默失效坑回归全绿**（§3.1 的 8 类坑专项用例全过）；③ **真实 ComfyUI 端到端** `node_errors` 空 + `success`；④ 保留 **feature flag** 可随时切回 Python |
| **禁止** | 跳批；先搬第 6/7 批（UI→API + 校验）—— 必须最后做 |

### 决策 2 —— 版本严格锁定：Go 1.26 + Wails v2.12

| 项 | 已定内容 |
|---|---|
| **Go** | ⭐ 锁 **1.26.x**（最新补丁 **go1.26.9**）。**不用 1.27**。安装：`winget install GoLang.Go --version 1.26.9` |
| **Wails** | ⭐ 锁 **v2.12.0**。**不用 v2.16**。安装：`go install github.com/wailsapp/wails/v2/cmd/wails@v2.12.0`；`go.mod` 也锁 `wails/v2 v2.12.0` |
| **兼容性** | ✅ 已核实：`wails/v2@v2.12.0.mod` 首行 `go 1.22.0` ⇒ 要求 Go ≥ 1.22，而 1.26 ≥ 1.22 |
| ⚠️ **风险提示** | **Wails v2 线已发布到 v2.16.0**（2026-09-14）。锁定 v2.12 意味着**放弃 v2.13→v2.16 的后续修复**（依赖升级与期间修掉的问题）。这是**有意识的取舍**，换取版本确定性 |

### 决策 3 —— 暂不安装 Go / Wails 工具链

| 项 | 已定内容 |
|---|---|
| **当前动作** | ⭐ **先别装，等前端做完再说**。本文档成文时**未执行任何安装** |
| **安装时机** | 挪到 **P1 阶段入口**（见 §五 的 **P1-0**） |
| **安装命令（将来执行）** | `winget install GoLang.Go --version 1.26.9` → `go install github.com/wailsapp/wails/v2/cmd/wails@v2.12.0` → `wails doctor` |
| **P0 影响** | ✅ **无**。P0 是**前端先行**，对着**现役 Python 后端（8760）**联调，**不需要 Go** |

### 决策 4 —— 旧前端退役，但保留整个 `drama_desktop/` 一个周期作进程级回退

| 项 | 已定内容 |
|---|---|
| **退役** | ⭐ 新界面验收通过后，`drama_desktop/ui/` **不再维护、不再迭代**（不加新功能、不改样式） |
| **不删除** | ⭐ **整个 `drama_desktop/` 目录至少保留一个发布周期**作为可回退的**完整可用工具**，**期间不删任何文件**（含 `ui/`、`app.py`、`wfcore.py`、`comfy.py`、`storyboard.py`、`consistency.py`、`.bat`、备份） |
| **退役 vs 删除** | **退役** = 不维护但文件仍在、仍可运行；**删除** = 从磁盘移除。本周期**只退役、不删除** |
| **回退方式** | 双击原 `漫剧桌面端.bat`（或 `python app.py --port 8760 --no-browser`）→ 完整旧版可用。**进程级**回退（两套独立应用） |
| **回退窗口结束条件** | ① 新栈稳定运行 ≥ 1 个发布周期且无 P0/P1 缺陷；② sidecar 已移植到第 5 批或更后；③ **用户显式确认**。满足后**先打包归档快照**，再考虑删除 |

---

## 九、本方案的验证状态（诚实说明）

| 项 | 状态 |
|---|---|
| 工具链核验 | ✅ **实测**（本机 PowerShell 实跑 `go version`/`wails version`/`node --version`/WebView2 注册表/`winget search`） |
| 版本真实性 | ✅ **实测**（Go module proxy `@latest`/`.info`/`.mod`、`go.dev/dl/?mode=json`、`npm view`） |
| 版本兼容性 | ✅ **实测**（读 `.mod` 的 `go 1.22.0`/`go 1.25.0`；读 npm peerDependencies；读 Wails 官方文档） |
| 现状代码盘点 | ✅ **实测**（逐文件读 + 行数统计） |
| Semi 主题机制 | ✅ **实测**（读本地 `node_modules/@douyinfe/semi-ui/content/advanced/dark-mode/index.md`，非记忆） |
| 迁移分类与风险量化 | 🟡 **分析**（基于代码结构与 MEMORY.md 的踩坑史，非运行验证） |
| **本方案未做的事** | ❌ 未安装 Go/wails（⭐ 按决策**暂不安装**）；❌ 未创建 Wails 项目；❌ 未改动 `drama_desktop/` 任何文件；❌ 未跑任何迁移后的代码 |

> ⚠️ **重要提醒**：本方案**未**创建任何可运行的 Wails 项目（用户指令是「不要盲目的全量重写」，交付物是**验证过的计划**）。
> 工作区已有的 `desktop-ui/`（React 18 + Semi 2.104 的 Vite 脚手架）**由并行前端工作者填充了 `src/`**
> （`App.tsx`/`main.tsx`/`components/`/`hooks/`/`layout/`/`pages/`/`store/`/`theme/`），
> **不是我创建的，我也没有改动它** —— 该目录标注为 **「P0 前端起点（由前端工作者填充）」**。
> `desktop-ui/index.html` 已做 `data-skin` + `theme-mode` 首帧映射；`vite.config.ts` 已配 `/api` proxy → `127.0.0.1:8760`。

---

## 十、下一步（⭐ 按已定决策）

**四项决策已拍板**（见 §八），故不再需要「确认决策」这一步。**当前第一步是纯前端**：

1. ⭐ **P0：推进前端**（**不装 Go**）—— `desktop-ui/` 的 `src/` **已由并行前端工作者填充**
   （`App.tsx`/`main.tsx`/`components/`/`hooks/`/`layout/`/`pages/`/`store/`/`theme/`）。
   对着**现役 Python 后端（8760）**联调，把 React+Semi 界面做完整（P0-1 ~ P0-5）。
   - 需要现役后端在跑：`cd E:/ComfyUI-aki/ComfyUI-aki-v3.2/drama_desktop && ../python/python.exe app.py --port 8760 --no-browser`
   - `cd desktop-ui && npm run dev`（Vite 已配 `/api` proxy → `127.0.0.1:8760`）
2. **P0 验收**：React+Semi 界面能对着现役后端完整跑起来（渲染真实分镜、4 皮肤可切、进度四处一致）。
3. ⭐ **P1 入口**：**此时才安装工具链** ——
   `winget install GoLang.Go --version 1.26.9` → `go install github.com/wailsapp/wails/v2/cmd/wails@v2.12.0` → `wails doctor`。
4. **P1**：搭 `drama-wails/` 骨架（`go.mod` 锁 `wails/v2 v2.12.0`）+ Go ComfyUI 客户端 + sidecar 通道（P1-1 ~ P1-4）。
5. **P1 验收**：新栈（Go 外壳 + Python sidecar）跑通 **zone0**，并完成单镜重跑闭环。
6. **P2**：打包、双跑对拍、切换默认入口；旧端**退役但不删**（保留 ≥ 1 个发布周期）。

---

## 附：本次核验的原始命令与结果

```text
# Go
> go version
go : 无法将“go”项识别为 cmdlet…          ← 未安装
> Test-Path "C:\Program Files\Go\bin\go.exe"    → False
> winget search --id GoLang.Go --exact
Go Programming Language  GoLang.Go  1.27.0  winget   ← 可装

# wails
> wails version
wails : 无法将“wails”项识别为 cmdlet…     ← 未安装

# Node
> node --version    → v24.14.1
> npm --version     → 11.12.0
> npx --version     → 11.12.0
> git --version     → git version 2.53.0.windows.2
> winget --version  → v1.29.380

# WebView2（Wails Windows 必需）
HKLM\...\EdgeUpdate\Clients\{F3017226-...}  pv = 154.0.4258.62   ← 已装
C:\Program Files (x86)\Microsoft\EdgeWebView\Application\154.0.4258.62

# 目标版本
proxy.golang.org/github.com/wailsapp/wails/v2/@latest
  → {"Version":"v2.16.0","Time":"2026-09-14T09:13:24Z"}
proxy.golang.org/github.com/wailsapp/wails/v2/@v/v2.12.0.info
  → {"Version":"v2.12.0","Time":"2026-03-26T10:03:42Z"}          ← v2.12 存在
proxy.golang.org/github.com/wailsapp/wails/v2/@v/v2.12.0.mod
  → module ... ; go 1.22.0                                        ← 要求 Go≥1.22
proxy.golang.org/github.com/wailsapp/wails/v2/@v/v2.16.0.mod
  → module ... ; go 1.25.0                                        ← 要求 Go≥1.25
go.dev/dl/?mode=json        → 最新稳定 go1.27.2
go.dev/dl/?mode=json&include=all → go1.26.9 存在                  ← Go 1.26 存在
npm view react version            → 19.3.0（latest）；18.3.1（18 线）
npm view @douyinfe/semi-ui version        → 2.104.0
npm view @douyinfe/semi-ui peerDependencies → { react: '>=16.0.0', 'react-dom': '>=16.0.0' }
npm view @douyinfe/semi-vite-plugin version → 2.104.0

# 已存在的脚手架（非本次创建）
E:\漫剧工作流\desktop-ui\package.json
  → React 18.3.1 / @douyinfe/semi-ui ^2.80.0 / vite ^5.4.11 / typescript ^5.6.3
E:\漫剧工作流\desktop-ui\node_modules\
  → @douyinfe/semi-ui 2.104.0 / react 18.3.1 / vite 5.4.21 / @dnd-kit/core 6.3.1（已装）
E:\漫剧工作流\desktop-ui\src\   → 已由并行前端工作者填充：
                                   App.tsx / main.tsx / api/ / components/ / hooks/
                                   / layout/ / pages/ / store/ / theme/
                                   ⭐ 标注为「P0 前端起点（由前端工作者填充）」，本次未改动
E:\漫剧工作流\desktop-ui\index.html → 已做 data-skin + theme-mode 首帧映射
E:\漫剧工作流\desktop-ui\vite.config.ts → 已配 /api proxy → 127.0.0.1:8760
```

---

*本文档由 2026-10-13 的调研会话产出。所有版本号与工具链状态均为本机实测，非推测。*
