# 漫剧桌面端

把 `漫剧工作流-00端到端.json` 包装成一个**窗口化的桌面工具**：
粘贴/上传小说 → 选画风 → 选模型 → 点一下就跑完整条漫剧流水线。

```
双击项目根目录的  「漫剧桌面端.bat」  即可
```

---

## 一、它解决了什么

工作流本身很强大，但要手工改十几个节点的控件值、还要逐镜点 Queue。
桌面端把这些收敛成「一次填写、一键执行」：

| 需求 | 落地方式 |
|---|---|
| ① 生成桌面端 | Python 后端 + Edge `--app` 无地址栏窗口（零第三方依赖） |
| ② 上传或输入剧本/小说 | 粘贴框 + 拖拽 `.txt/.md`（自动识别 UTF-8 / GBK / Big5） |
| ③ 选择漫剧画面风格 | 43 种画风预设下拉（直接读 `nodes.py` 的 `STYLE_PRESETS`，选中即改写画风串） |
| ④ 文本解析选用的模型 | `base_url` / `model` / `api_key` / 温度 / 分镜模式 |
| ⑤ 生图或生视频调用的模型 | **出图**：6 个云端厂商（Gemini / Seedream 即梦 / Flux 2 / Krea 2 / GPT-Image / Grok Imagine），面板**按工作流接线自动发现**，参数随厂商与模型联动（见「二点六」）；**生视频**：接口②（云端 Kling ↔ 本地 LTX），含时长 |
| ⑥ 桌面端可调用这个工作流 | 内置 UI 格式 → API 格式转换器（见下文「核心难点」） |
| ⑦ 操作简单方便 | 一键全流程 + 分步执行 + 实时进度 + 产物一键打开 |

**不做的事**：不管理 ComfyUI 的启动/关闭（假定它常驻），只检测并显示连接状态。

---

## 二、两种执行方式

**一键全流程**（`▶ 一键全流程`）
```
区零 角色资产 → 区一 剧本→分镜表 → 区二 逐镜出图（自动按镜头数循环）
             → 静转动（逐镜）→ 整集配音 → 字幕 → 合成成片
```
勾选「复用已有分镜表」时会跳过区一，省一次文本模型调用。

**分步执行**（底部 7 个按钮）
每个按钮只跑该阶段需要的节点子图（自动裁掉无关分支）。
「区二」「静转动」是一次一镜的，会弹框让你填 `all` / `3` / `1-5`。

> 为什么区二必须循环：`DramaStoryboardLoad` 有个 `index` 控件，一次只处理一镜。
> 桌面端把它变成循环，对使用者隐藏掉这个细节。

---

## 二点五、界面皮肤

顶栏右侧 4 个色卡，**点一下就换**，选择会记住（下次打开还是它）：

| 皮肤 | 适合 |
|---|---|
| **浅色** | 默认，白天 |
| **深色** | 晚上，或嫌白底刺眼 |
| **护眼米黄** | 长时间读/改剧本 |
| **青瓷** | 浅底 + 青绿主色 |

**实现方式**：所有颜色都抽成 CSS 变量，皮肤 = 一组变量覆盖，切换只改
`<html data-skin="…">` —— 不重建 DOM、不重排，所以是瞬间的。

- 变量定义在 `ui/style.css` 顶部的 `:root` 和 `[data-skin="…"]` 块里。
  **新增样式时不要写死颜色**，否则深色皮肤下会出现「白底白字」。
- 偏好存 `localStorage`（键 `drama.skin`），不是 `settings.json`：
  立刻生效不用等网络往返，也不会被 `/api/settings` 顺手带进工作流参数里。
- 首帧由 `index.html` 里一段**内联**脚本处理（外链的 `app.js` 太晚），
  否则深色皮肤启动会白闪一下。
- 想临时看某个皮肤：地址后加 `?skin=dark`（**不会落盘**，刷新即恢复）。


## 二点六、出图厂商参数面板 ⭐

工作流的出图环节是一个 `ImpactSwitch`，后面挂着 **6 家云端厂商**，同一时刻只有一家真正执行。
桌面端把「厂商选择」和「这一家的参数」做成了联动面板。

### 用起来是这样

1. 卡片 5 里选 **出图厂商**（1=Gemini / 2=Seedream 即梦 / 3=Flux 2 / 4=Krea 2 / 5=GPT-Image / 6=Grok Imagine）。
2. 选 **厂商模型** —— 下拉项**随厂商变**，且会跟着厂商的档位继续变
   （例：Gemini 选到 Lite 档，分辨率只剩 `1K` 一个选项）。
3. 下面只列出**这家这个档位真正声明了的参数**（比例 / 分辨率档 / 思考档 / 尺寸预设 / 宽高 / 画质…），
   数值控件会带上 `min`/`max` 限制，提示直接写在控件下方。

⚠️ **Flux 2 和 GPT-Image 需要先登录 Comfy 账号**，否则会报
`Unauthorized: Please login first to use this node`。面板会把这句显示成警告。
（其余 4 家不需要。）

### 它是怎么「自动」的

- **不写死厂商名单**。厂商列表来自**接线拓扑**：找 `ImpactSwitch`，
  看它的 `input1..inputN` 各自连到了谁，只保留 `/object_info` 里 `output` 含 `IMAGE` 的上游
  （要求 ≥2 个，以排除别的用途的 `ImpactSwitch`）。所以生成器加/删一家厂商，面板自动跟着变。
- **厂商显示名取 `/object_info` 的 `display_name`，不取节点标题** ——
  因为另一个 agent 会给标题加 `STEP4-x` 前缀（见「三点五」），标题不可靠。
- **参数名取"点号全名"**：`model.aspect_ratio` / `model.width` …（原因见 3.2）。
- 界面上**只显示用户碰过的值**，没碰过的一律不提交，避免把工作流原有配置覆盖掉。

### 三个容易再犯的坑（都已修，别再踩）

| 坑 | 现象 | 修法 |
|---|---|---|
| **裸别名被静默丢弃** | 面板上改了「比例/分辨率」，看着正常，**实际没生效** | 角色控件名一律用点号全名；校验时对裸别名报**阻塞级**错误；`allowed_inputs` 白名单里剔除裸别名 |
| **用"选项列表为空"判断参数是否存在** | Flux / Seedream 的「宽/高」数值框**整段消失** | 用 schema 里的 `models_with`（哪些档位**声明了**该参数）判断，不看选项列表 |
| **`seed` 越界会直接花钱** | 64 位种子对 Seedream/Krea/GPT/Grok 非法（上限 2147483647），但**没被选中的分支根本不被 ComfyUI 校验**，非法值会一路进 API 请求 | 统一 `VENDOR_SEED = 1234567890`；`apply_overrides` 加数值范围守卫 |

> 另注：预设类参数的**字符串必须逐字匹配（含前缀）**。
> 生成器曾写 `"2304x1728 (4:3)"` 而真实选项是 `"(2K) 2304x1728 (4:3)"`，
> 节点的 `if label == size_preset` 永不命中、预设被**静默忽略**。

### 二点七、引擎分组：文生视频 / 图生视频 / 图像编辑 ⭐

出图面板之外，还有**三组引擎选择器**（2026-09-27 新增），都在卡片 5 里：

| 分组 | 成员（按接线自动发现） | 控件前缀 |
|---|---|---|
| **文生视频** | Flux 3 / Seedance 文生 / Grok Imagine | `t2v_*` |
| **图生视频** | Kling（原有）/ Seedance i2v | `i2v_*` |
| **图像编辑** | Flux Kontext Pro / Nano Banana Pro / Wan i2i | `edit_*` |

**共用一个渲染器**：后端 `wfcore.engine_roles()` 按
**上游输出类型**（IMAGE → 出图/图像编辑；VIDEO → 生视频）自动发现**四组**，
前端按组渲染。标 `id` 处：`img` 组沿用旧元素（`img_vendor` / `vendorModel` /
`vendorFields`），其余组用 `eg_sel_<prefix>` / `eg_model_<prefix>` /
`eg_fields_<prefix>`。

**不改就没事**：没碰过的值一律不提交，工作流保持原样；未选中的分支不执行、不扣费。

**已知约束**：
- `model` 是 `COMFY_DYNAMICCOMBO_V3` 的节点（Wan2.7 / Vidu Q3 / Seedance 2.0 /
  HappyHorse 等）**不在工作流里**，所以面板上也没有 —— 想在界面里手工拖入后再用。
- 有的节点**没有 model 输入**（Kling 只有 `model_name`；Flux 3 文生视频没有）⇒
  面板会**隐藏档位下拉**、只显示它真正有的参数。别硬造 model 下拉。
- 视频类参数（时长/分辨率）会直接影响云端计费。

### 二点八、成本护栏（P0-1）⭐

云端出图/生视频是**真花钱**。跑之前会弹一次确认，列清楚**本次会跑哪些计费引擎**。

**它在防什么**（都是真实存在的机制）：
1. 工作流把 6 家出图 / 3 家文生视频挂在 `ImpactSwitch` 后面 ⇒
   ComfyUI 的 lazy 求值**只豁免执行、不豁免校验**；未选中分支的非法参数
   （如超 INT32 的 seed）**不会报错**，一旦切过去就直接进 API。
2. 「选个引擎、点一下」就花钱，**跑之前此前没有任何提示**。

**怎么算的**（`wfcore.cost_report`，纯函数、**永不抛异常**）：
- `billing_nodes()` —— 按 `/object_info` 的 `category` 以 `partner/` 开头判定计费节点；
- `_switch_selected_nodes()` —— **剔除 `ImpactSwitch` 未选中的分支**
  （⭐ 关键：否则会谎报「14 个计费节点」，实际只跑 1 个）；
- 桌面端 `/api/cost?stage=&shots=` 先 `prune_to_ancestors` 裁到该阶段子图，再算。

**实测准确性**：
| 阶段 | 报出的计费节点数 |
|---|---|
| zone0 / zone1 / voice / srt / compose | **0**（本地，不花钱） |
| zone2（24 镜） | 1 × 24 次 |
| i2v（24 镜） | 2 × 24 次 |
| 全流程 | 4（各选择器的选中项） |

**界面表现**：`confirmCost()` 在 `doRun()` 里先问后端；有花费就 `confirm()`
列出引擎与放大倍数，用户点取消则**不执行**。查不到就放行（护栏不能变成故障点）。

**节点侧**：自研包不发云端请求，所以只做**设计期提醒** ——
`nodes.py` 暴露 `billing_node_types()` / `cost_hint()`，
并在 `DramaScriptToStoryboard`（区一，流水线起点）与
`DramaStoryboardLoad`（02 取镜，提示词出口）的 `info` 里各带一句成本说明。


---

## 三、核心难点：UI 格式 → API 格式

ComfyUI 的 `POST /prompt` 只吃 API 格式：

```json
{"12": {"class_type": "KSampler", "inputs": {"seed": 1, "model": ["33", 0]}}}
```

而工作流文件是 UI 格式（`nodes` / `links` / `widgets_values`）。转换规则是实测出来的：

### 3.1 控件值 → 控件名

| 规则 | 说明 |
|---|---|
| **A（首选）** | `node.inputs[]` 里带 `"widget":{"name":…}` 的条目，**出现顺序与 `widgets_values` 逐位对应**。实测覆盖 Gemini(11)、Kling(7)、KSampler(7) 等最刁钻的节点 |
| **B（回退）** | `inputs[]` 为空的老式节点（`ResolutionSelector`、`LoadImage`、`ComfySwitchNode`），改用 `/object_info` 声明的控件名（required 在前、optional 在后） |
| 丢弃 | `control_after_generate`（seed 的伴生控件）、`LoadImage` 的上传按钮、`ComfySwitchNode` 未连接 MatchType 插槽的残留值 |
| 链接优先 | 控件被转成输入且已连线时取连线，不取 `widgets_values` |

### 3.2 动态输入必须用点号全名 ⭐

新版 ComfyUI 有「动态输入」，子输入在 API prompt 里**必须**写成 `父.子`：

- `COMFY_DYNAMICCOMBO_V3`（如 `GeminiNanoBanana2V2.model`）
  → 按选中项展开：`model.aspect_ratio` / `model.resolution` / `model.thinking_level`
- `COMFY_AUTOGROW_V3`（如上面那个选项里的 `images`）
  → 展开成 `model.images.image_1` … `model.images.image_14`

**踩坑记录（两种，第二种更阴）**：

1. 只写裸名（`aspect_ratio`）→ ComfyUI **返回 HTTP 200 但带 `node_errors`**，
   把相关分支从执行图里**静默剔除** —— 不报错、不执行。所以提交后必须检查 `node_errors`，
   不能只看状态码。
2. ⭐ **点号全名和裸名同时存在时，裸名被无声丢弃，而且 `node_errors` 是空的**。
   `execution.validate_inputs` 只遍历**已声明**的输入名（从不反向遍历 prompt 去找多余的），
   `execution.get_input_data` 又被 `input_category is not None` 卡住 ——
   于是裸名那个值**没有任何报错**地消失了。实测症状：面板上改了比例/分辨率，
   界面一切正常、`node_errors` 也是空的，**但值根本没进工作流**。
   ⇒ 这类故障离线查不出来，只能靠「**不要生成裸别名**」从源头堵。
   本项目为此加了一条**阻塞级**校验（`dynamic_alias_bare`），
   并且把 `allowed_inputs` 白名单里的裸别名剔除 —— 之前正是这个白名单
   把本该兜底的改名步骤给架空了。

### 3.3 校验要跟 ComfyUI 对齐

- **只校验「输出节点及其上游」**。工作流里常有连了但没接到输出的备用分支，ComfyUI 根本不看它们。
- **`min`/`max` 只是提醒**。`execution.validate_inputs` 里有
  `if x not in validate_function_inputs and not validate_has_kwargs:` ——
  只要节点自己定义了 `validate_inputs(**kwargs)`，范围检查整段跳过。
  实测 Seedream / Krea / GPT-Image / Grok 的 seed 超出 INT32，ComfyUI 照样接受。
- **「输入名没声明」也只是提醒**。`validate_inputs` 是「遍历已声明的输入去 prompt 里找值」，
  它**从不反向遍历** prompt 去找多余的输入名 —— 所以多余的输入 ComfyUI 不报错，
  只是在 `get_input_data` 里被静默丢掉。我们的校验必须同样宽松，否则会比 ComfyUI 更严而误拦。
- **自动增长槽位要放行**。`ImpactSwitch` 这类节点（Impact Pack）在 `INPUT_TYPES()` 里
  **只**声明 `input1`，`input2/input3…` 靠前端「连一个多一个」动态生成。更刁的是它用
  `inspect.stack()` 探测调用方：只要调用者是 ComfyUI 的 `get_input_info`，就返回一个
  「接受任意输入名」的容器（`AllContainer`）—— 于是 `/object_info` 里看不到 `input2`，
  但校验器和执行器都放行。离线校验必须识别这种模式，否则会把合法工作流判成阻断。

---

## 三点五、工作流正在被别人改怎么办 ⭐

`_build_drama_v3.py` 和生成出来的工作流**同时有另一个 agent 在改**。实测它做过一次
「给所有标题加 `STEPx-y` 前缀」的重排，把语义部分也改了：

| 原来 | 改后 |
|---|---|
| `接口① ★ 出图：False=云端API / True=本地` | `STEP4-7 出图接口开关（False=云端 / True=本地SD）` |
| `★ 存图 → output/漫剧/…/shots/镜NNN` | `STEP4-13 ★ 出图落盘 shots/` |
| `定妆照 · 六段式文本` | `辅助A · 定妆照结果` |
| `★ 画风串（从下方预设库复制一条）` | *（节点被删掉了）* |

**靠标题定位的东西会整段失联**，所以本工具的定位策略是分层的：

1. **阶段输出节点 → 按节点类型 + 连线拓扑**（最稳）。
   例如区零 = `DramaCharacterSheet / DramaMultiView / DramaCameraSelect / DramaCameraLoRA`
   四个类型的节点，再沿连线**一跳**收下被它们喂的 `DramaShowText` 结果面板。
   类型名是代码里的类名，重命名标题动不了它。
2. **界面控件 → 按标题片段，但每个控件给多个候选**（`title_any`），
   并且优先匹配**语义尾巴**（`出图接口开关`）而不是会变的前缀（`接口①`）。
3. **找不到就明说**，绝不静默。`/api/bootstrap` 会返回 `missing_roles`，
   界面把对应控件**置灰 + 打红标「（工作流里没有）」**。
   这条对两个「本地⇄云端」开关尤其关键 —— 它们丢了的话，用户在界面上选「本地」
   根本不会写进工作流，而工作流默认走云端，**会直接扣费**。

> 判断「工作流是不是生成的」：节点 id 严格连续 `1..N` 无空洞、带自定义 `id` 字段、
> 每个节点都有 `title` ⇒ 脚本生成，**改 JSON 会被覆盖，要改生成器再重跑**。

---

## 四、文件结构

```
drama_desktop/
├── app.py          HTTP 服务 + 参数模型 + 阶段编排（纯 stdlib）
├── wfcore.py       ★ 工作流核心：UI→API 转换 / 动态输入展开 / 离线校验 / 角色定位
├── comfy.py        ComfyUI 客户端：HTTP（502 重试）+ 手写 WebSocket（实时进度）
├── ui/
│   ├── index.html  单页界面
│   ├── app.js      前端逻辑（无框架、无构建步骤）
│   └── style.css
├── data/           默认可写状态：settings.json（含 API Key，仅本机）、app.log、browser-profile
│                   多实例请 `python app.py --data-dir <独立目录>` （默认路径不变）
└── 调试模式.bat    带控制台的启动方式（排查问题用）

../漫剧桌面端.bat    ← 给用户双击的入口
```

### 几个设计取舍

- **纯标准库**：不装任何第三方包，方便日后 PyInstaller 打包。
- **皮肤走 CSS 变量**：一套 token + 几组覆盖，不引入主题框架、不需要构建步骤。
- **定位分层**：阶段按**节点类型 + 连线拓扑**，界面控件按**标题尾巴多候选**，
  找不到就显式报 `missing_roles`（见「三点五」）—— 因为工作流是生成器产出的、
  而且有另一个 agent 在改标题，任何单一定位方式都会脆。
- **界面参数不会污染工作流**：`apply_overrides` 只写该节点真正承认的取值。
  空字符串一律视为「不修改」—— 实测踩过：把 `model` 写成 `""` 会让 Gemini 节点整条失效。
- **UI 永不被卡死**：任务快照取锁带 5 秒超时，读不到就返回降级快照。

---

## 五、排查

| 现象 | 原因 |
|---|---|
| 顶部显示「未连接」 | ComfyUI 没在跑。本工具不负责启动它 |
| `Failed to fetch` / 打不开页面 | 后端没在跑。用 `调试模式.bat` 看报错 |
| 提示「分镜表不存在」 | 先跑「区一」，或取消勾选「复用已有分镜表」 |
| 节点被静默跳过 | 看进度抽屉里的日志；`node_errors` 会在这里显示 |
| 想手工改工作流 | ⚠️ 工作流是 `_build_drama_v3.py` 生成的，直接改 JSON 会被覆盖。改生成器再重跑 |

**工作流自检**（顶栏按钮）会做一次完整的「转换 + 校验」，显示：
控件名来源分布、动态输入改名处数、补默认值处数、丢弃的尾部控件值、以及所有阻塞问题。
