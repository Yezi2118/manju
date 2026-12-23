/* ══════════════════════════════════════════════════════════════════
   后端契约类型（与 Python 编排层 http://127.0.0.1:8760 一一对应）
   来源：drama_desktop/app.py 的 20 个路由 + shots_payload / bootstrap。
   ⚠️ 这里只描述**形状**，不含任何业务逻辑 —— 将来后端换成 Go/Wails，
      只要返回同样的 JSON，前端一行都不用改。
   ══════════════════════════════════════════════════════════════════ */

/** 7 个执行阶段（STAGES）。key 是唯一标识，name 是中文显示名。 */
export interface StageInfo {
  key: StageKey;
  name: string;
  desc: string;
  /** true = 一次一镜，桌面端按镜头数循环 */
  loop: boolean;
}

export type StageKey =
  | 'zone0' | 'zone1' | 'zone2' | 'i2v' | 't2v' | 'r2v' | 'vid_direct' | 'voice' | 'srt' | 'compose';

/** 厂商面板里的一个参数（比例 / 分辨率 / 思考档 / 尺寸预设 / 宽高…）。 */
export interface VendorField {
  /** ⚠️ 点号全名，如 `model.aspect_ratio`。写成裸名会被 ComfyUI 静默丢值。 */
  key: string;
  name: string;
  label: string;
  hint?: string;
  kind: 'combo' | 'number' | 'bool';
  default?: number | string | boolean | null;
  min?: number;
  max?: number;
  step?: number;
  /** 顶层参数的选项（与档位无关） */
  options?: string[];
  /** 每个档位各自的选项：{ 档位名: [...] } */
  options_by_model?: Record<string, string[]>;
  /** ⭐ 哪些档位**声明了**这个参数。不能用「选项列表为空」判断 —— 数值型
   *  参数的选项本来就是空的（Flux 的 width/height），会被误判成「这档没这个参数」。 */
  models_with?: string[];
}

/** 一家云端引擎（Gemini / Seedream / Kling / …），按工作流接线自动发现。 */
export interface Vendor {
  n: number;
  class_type: string;
  label?: string;
  /** 该家的档位控件名（点号全名）；没有 model 输入的节点为 undefined */
  model_key?: string;
  models?: string[];
  fields?: VendorField[];
  /** 需要登录 Comfy 账号（Flux 2 / GPT-Image） */
  needs_login?: boolean;
}

/** 一组引擎选择器（img 出图 / t2v 文生视频 / i2v 图生视频 / edit 图像编辑 / r2v 参考生视频）。 */
export interface EngineGroup {
  prefix: string;
  group_label?: string;
  switch_key: string;
  switch_node_id?: string | number;
  vendors: Vendor[];
}

export interface Presets {
  styles: string[];
  genres: string[];
  platforms: string[];
  voices: string[];
  sizes: string[];
  img_models: string[];
  vid_models: string[];
  vid_modes: string[];
  vid_durations: string[];
  ckpts: string[];
  style_packs?: string[];
  style_pack_detail?: Record<string, { ckpt?: string; lora?: string; lora_strength?: number; trigger?: string; loras?: { name?: string; strength?: number; trigger?: string }[]; i2v_engine?: string; genre_hints?: string[] }>;

  /** 精品资源：优秀精品 LoRA 目录（与 style_packs 解耦；未下发则前端骨架空态） */
  curated_loras?: {
    id?: string; name: string; file?: string; strength_hint?: number; strength?: number;
    tags?: string[]; trigger?: string; preview?: string; download_url?: string; url?: string; note?: string;
  }[];
  /** ⭐ 已标注 + 已过滤视频模型的 checkpoint 列表（生图下拉专用） */
  ckpt_opts?: { value: string; label: string; kind: 'image' | 'video' }[];
  /** ⭐ 生视频模型三件套的可选项（取自 ComfyUI 真实文件列表）。
   *  留空表示「没连上 ComfyUI」或「这台机器上没有这类模型」——
   *  此时下拉只显示占位符，用户填不了，也就不会选出 bad_combo。 */
  unet_opts?: string[];
  clip_opts?: string[];
  vae_opts?: string[];
  storyboard_modes: string[];
  voice_backends: string[];
  img_resolutions: string[];
  img_thinkings: string[];
  img_aspects: string[];
  vendors: Vendor[];
  engine_groups: EngineGroup[];
}

/** 分镜的产物状态（由磁盘扫描得出，不是模型记忆）。 */
export interface ShotArtifact {
  image?: string | null;
  video?: string | null;
  voice?: string | null;
  versions?: { v: number; file: string; created_at?: string }[];
  has_image: boolean;
  has_video: boolean;
  has_voice: boolean;
}

/** 一镜（分镜工作台的最小编辑单元）。 */
export interface Shot {
  /** ⭐ 稳定 ID —— 与位置号一致，重排时后端负责映射 */
  sid: string;
  index: number;
  shot_no: string;
  prompt: string;
  dialogue: string;
  seconds: number;
  camera: string;
  /** 剧情结构（NTS）：情绪强度 1~5，无标注为 null */
  emotion?: number | null;
  people?: string[];
  gen_mode: GenMode;
  engine?: string;
  /** Phase C：镜级直连覆盖（空=用全局 MediaPage 设置；仅 meta，不进 CSV） */
  img_aspect?: string;
  img_direct_size?: string;
  img_api_model?: string;
  /** Phase-1：镜级一致性覆盖（空/undefined=用全局） */
  seed?: number | null;
  img_cfg?: number | null;
  i2i_denoise?: number | null;
  negative_prompt?: string;
  /** Phase-2 可选镜级 */
  cn_type?: string;
  cn_weight?: number | null;
  cn_end?: number | null;
  vid_duration?: number | string | null;
  motion_strength?: number | null;
  /** ⭐ 定妆照：**数组**，一个场景可多人。
   *  ⚠️ 兼容历史形态（数组 / `"a|b|c"` 字符串 / 单文件名），所以类型放宽。 */
  ref_image: string[] | string;
  ref_scene?: string;
  ref_video?: string;
  /** 对标小云雀/即梦：镜级妆造时空（·出嫁 / ·逃亡） */
  look_era?: string;
  status?: string;
  /** P1-1：资产批准态。`approved` 才允许批量 zone2/i2v；缺省/其他=未批准 */
  asset_status?: string;
  artifact: ShotArtifact;
}

export type GenMode = 't2i' | 'i2i' | 't2v' | 'i2v' | 'r2v';

export interface ShotsPayload {
  ok: boolean;
  csv: string;
  episode_dir: string;
  count: number;
  shots: Shot[];
}

/** 工作流里找不到的界面控件 —— 必须显式呈现，否则用户会以为「选了本地」其实跑云端。 */
export interface MissingRole {
  key: string;
  label: string;
  type?: string;
  want?: unknown;
}

/** 由 MediaPage「一致性参数」旁路注入的控件（工作流可无对应节点，非危急）。 */
export interface SettingsDrivenRole {
  key: string;
  label: string;
  type?: string;
  inject?: string;
  status?: string;
}

export interface Bootstrap {
  ok: boolean;
  settings: Record<string, unknown>;
  comfy: { ok: boolean; desc: string; url?: string };
  presets: Presets;
  style_map: Record<string, string>;
  style_packs?: string[];
  style_pack_detail?: Record<string, { ckpt?: string; lora?: string; lora_strength?: number; trigger?: string; loras?: { name?: string; strength?: number; trigger?: string }[]; i2v_engine?: string; genre_hints?: string[] }>;

  /** 精品资源：优秀精品 LoRA 目录（与 style_packs 解耦；未下发则前端骨架空态） */
  curated_loras?: {
    id?: string; name: string; file?: string; strength_hint?: number; strength?: number;
    tags?: string[]; trigger?: string; preview?: string; download_url?: string; url?: string; note?: string;
  }[];
  /** ⭐ 运镜词表（11 项），来自 nodes.py —— 前端不写死 */
  camera_vocab: string[];
  /** ⭐ 语速（字/秒），用于「一集多少秒」估算 */
  cps: number;
  /** 工作流里的当前值（让界面一打开就是真实设置） */
  current: Record<string, unknown>;
  missing_roles: MissingRole[];
  /** ControlNet 等：由一致性参数注入，不进吓人横幅 */
  settings_driven_roles?: SettingsDrivenRole[];
  /** ⭐ ResolutionSelector 的原始参数，前端据此算「预计输出 w×h」 */
  local_img: { aspect_ratio?: string; megapixels?: number; multiple?: number };
  workflow: { path?: string; nodes?: number; links?: number; mtime?: string };
  stages: StageInfo[];
  episode: { dir: string; csv: string; shots: number };
  /** 出图 ckpt 与画风冲突时的警告文案 */
  ckpt_warn?: string;
  shot_data: ShotsPayload & { error?: string };
  cloud: {
    ready: boolean;
    has_key: boolean;
    has_token: boolean;
    tts_ready: boolean;
    /** OpenAI 兼容生图接口是否填齐（base_url + key） */
    img_api_ready?: boolean;
    /** ⭐ 直连出图是否真的生效（base_url + key + 模型名 三项齐全）。
     *  为 true 时区二不提交 ComfyUI，也不消耗 Comfy 额度。 */
    img_direct?: boolean;
    /** ⭐ 出图通道的实际裁决结果（三选一）。 */
    img_channel?: 'cloud' | 'local' | 'direct' | 'remote' | 'doubao' | 'jimeng' | 'liblib' | 'qwen_image';
    tts_channel?: string;
    music_channel?: string;
    /** 用户选的通道（可能因为缺配置而回落） */
    img_channel_requested?: string;
    /** 回落原因；空串表示按用户所选执行 */
    img_channel_fallback?: string;
    video_channel_fallback?: string;
    video_channels_ready?: Record<string, boolean>;
    /** 文本分析通道裁决（direct/doubao/deepseek/mock） */
    txt_channel?: 'direct' | 'doubao' | 'deepseek' | 'mock' | string;
    txt_channel_requested?: string;
    txt_channel_fallback?: string;
    txt_channels?: Record<string, string>;
    /** 四个通道各自是否可用（缺 ckpt / 缺中转配置 / 缺 comfy_url 时为 false） */
    img_channels_ready?: { cloud: boolean; local: boolean; direct: boolean; remote: boolean; doubao?: boolean; jimeng?: boolean; liblib?: boolean; qwen_image?: boolean };
    /** P1-6：生视频直连是否生效（vid_direct_enable ∧ 配置齐） */
    vid_direct?: boolean;
    /** 用户是否打开生视频直连开关 */
    vid_direct_enable?: boolean;
    /** OpenAI 兼容生视频接口是否填齐（base + key + model） */
    vid_api_ready?: boolean;
    billing_nodes: number;
  };
  warn?: string | null;
  busy: boolean;
}

export interface JobProgress {
  value: number;
  max: number;
}

export interface JobInfo {
  state?: string;
  elapsed?: number;
  current_label?: string;
  progress?: JobProgress;
  log?: { t?: string; level?: string; text: string }[];
  outputs?: OutputGroup[];
}

export interface OutputGroup {
  label: string;
  files?: { filename: string; subfolder?: string; type?: string }[];
  texts?: string[];
}

export type PipelineState = 'idle' | 'starting' | 'running' | 'done' | 'error' | 'stopped';

/** /api/job —— 轮询用。四处置进度显示共用这里的 plan_done/plan_total。 */
/** 旁路任务（定妆照/场景图等同步请求，不走 pipeline 线程） */
export interface SideTask {
  name: string;
  detail?: string;
  state: 'running' | 'ok' | 'error';
  t0: number;
  t1?: number | null;
  elapsed?: number | null;
  ok?: boolean | null;
  err?: string;
}

export interface Snapshot {
  pipeline_state: PipelineState;
  pipeline_log: { level?: string; text: string }[];
  job_errors: string[];
  /** P1-2：最近一次任务失败的镜级步骤（供一键只重试） */
  failed_steps?: { stage: StageKey; shot: number | null; error?: string; title?: string }[];
  step_results?: { stage: StageKey; shot: number | null; status: string; error?: string; title?: string }[];
  ok_steps?: number;
  plan_left: number;
  plan_total: number;
  plan_done: number;
  shots_total: number;
  shots_done: number;
  current_step: { stage: StageKey; stage_name: string; shot: number | null } | null;
  /** 旁路任务：运行中的在前，其后是最近完成的（后端已排好序） */
  side_tasks?: SideTask[];
  job: JobInfo | null;
}

/** /api/cost —— 成本护栏。count=0 表示这一阶段不花钱。 */
export interface CostReport {
  ok?: boolean;
  count: number;
  times?: number;
  stage?: string;
  billing?: {
    class_type: string;
    /* ⚠️ 后端 wfcore.py:1743 返回的字段名是 `display_name`（中文节点名），
       不是 `title`。早期这里写成 `title` ⇒ 成本弹窗读不到中文名，
       永远回落到英文 `class_type`（花钱前的提示最该看清的就是这个）。 */
    display_name?: string;
    count?: number;
    drivers?: string[];
  }[];
  scoped_nodes?: number;
}

/** /api/consistency —— 一致性校验（启发式，非判决）。 */
export interface ConsistencyReport {
  ok: boolean;
  available: boolean;
  reason?: string;
  csv?: string;
  thresholds?: { ok: number; warn: number };
  shots?: {
    sid: string;
    level: 'ok' | 'warn' | 'bad' | 'skip';
    score?: number | null;
    note?: string;
  }[];
  summary?: {
    verdict: 'ok' | 'warn' | 'bad' | 'skip';
    headline?: string;
    checked?: number;
    ok?: number;
    warn?: number;
    bad?: number;
    skipped?: number;
    median?: number;
    min?: number;
    max?: number;
    pairwise?: { avg: number };
    outliers?: { index: number; score: number }[];
    disclaimer?: string;
  };
}

/** /api/consistency/vision —— Vision/多模态抽检（可 mock）。 */
export interface VisionConsistencyShot {
  sid: string;
  index?: number;
  level: 'pass' | 'fail' | 'warn' | 'skip';
  pass?: boolean | null;
  score?: number | null;
  reasons?: string[];
  note?: string;
  ref?: string;
  out?: string;
  provider?: string;
}

export interface VisionConsistencyReport {
  ok: boolean;
  available: boolean;
  reason?: string;
  mode?: string;
  kind?: string;
  used_mock?: boolean;
  csv?: string;
  provider?: {
    ok?: boolean;
    source?: string;
    model?: string;
    base?: string;
    reason?: string;
  };
  shots?: VisionConsistencyShot[];
  failed_shots?: number[];
  summary?: {
    verdict: 'pass' | 'fail' | 'warn' | 'skip';
    headline?: string;
    checked?: number;
    pass?: number;
    warn?: number;
    fail?: number;
    skip?: number;
    disclaimer?: string;
  };
}

/** /api/nts —— 剧情结构体检：情绪曲线 + 角色出场。 */
export interface NtsReport {
  ok: boolean;
  available: boolean;
  reason?: string;
  csv?: string;
  emotion: {
    ok: boolean;
    points: { idx: number; emotion: number; text?: string; is_peak?: boolean; is_dip?: boolean }[];
    issues: { level: 'warn' | 'info'; text: string }[];
    summary?: string;
    score?: number | null;
    peak?: number | null;
    dip?: number | null;
    peaks?: number;
    covered?: number;
    total?: number;
  };
  people: { people: { name: string; count: number; shots: number[] }[] };
  missing: string[];
}

/** /api/workflow/check —— 工作流自检。 */
export interface WorkflowCheck {
  ok: boolean;
  nodes: number;
  errors: { node?: string | number; class_type?: string; kind?: string; detail?: string; severity?: string }[];
  warnings: unknown[];
  report: {
    widget_source_inputs: number;
    widget_source_object_info: number;
    renamed_dynamic: unknown[];
    filled_defaults: unknown[];
    dropped_widget_values: unknown[];
    muted?: unknown;
    bypassed?: unknown;
  };
}

/** /api/preview —— 本步会跑什么。 */
export interface PreviewReport {
  ok: boolean;
  stage: string;
  count: number;
  total: number;
  nodes: { id: string; type: string; title: string }[];
}

/** /api/ref/list —— 本剧集参考素材库。 */
export interface RefLibrary {
  ok: boolean;
  dir: string;
  episode_dir: string;
  character: string[];
  scene: string[];
  video: string[];
  files: string[];
  clips: { name: string; path: string }[];
  character_mtimes?: Record<string, number>;
  scene_mtimes?: Record<string, number>;
  /** 后端给出的可预览 URL（与 /api/artifact 一致，斜杠已归一） */
  character_urls?: Record<string, string>;
  scene_urls?: Record<string, string>;
}

export interface RefUploadResult {
  ok: boolean;
  name: string;
  path: string;
  shot: string;
  kind: string;
  size: number;
  value?: string | string[];
}

/** 提交任务的入参。 */
export interface RunPayload {
  mode: 'stage' | 'full' | 'retry_failed';
  stage?: StageKey;
  /** 'all' 或具体镜号数组（1-based） */
  shots?: 'all' | number[];
  params: Record<string, unknown>;
}
