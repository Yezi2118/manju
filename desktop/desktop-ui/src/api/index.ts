/* ══════════════════════════════════════════════════════════════════
   API 抽象层 —— 前端与后端的**唯一**耦合点。
   目标：后端无论换成 Go（Wails）还是保留 Python，前端都不改。
   做法：所有网络访问都收敛到本文件的 `api()` + 若干具名函数，
        页面组件只 import 这些函数，不直接 fetch。
   ⚠️ 开发期走 Vite 代理（同源 /api/*），所以这里默认 base = ''。
      Vite 的 proxy 把 /api 转发到 http://127.0.0.1:8760。
      生产（Wails 内嵌）时同源，同样成立。
   ══════════════════════════════════════════════════════════════════ */
import type {
  Bootstrap, ConsistencyReport, CostReport, NtsReport, PreviewReport, VisionConsistencyReport,
  RefLibrary, RefUploadResult, RunPayload, ShotsPayload, Snapshot,
  StageKey, WorkflowCheck,
} from './types';

/** 允许用 VITE_API_BASE 覆盖（例如直连 8760，需后端开 CORS）。默认同源。 */
export const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) || '';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status = 0) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

type FetchOpts = RequestInit & {
  timeoutMs?: number;
  /** ⭐ 允许 body.ok === false 正常返回（不抛异常）。
   *  用于「失败也是一种有效结果」的接口，例如连通性探测 ——
   *  探测失败时后端返回 {ok:false, stage, desc}，前端需要**读这些字段**
   *  来告诉用户「是 Key 错了还是地址错了」，而不是笼统报一个异常。 */
  allowNotOk?: boolean;
};

/** 底层请求：统一 JSON、统一错误、统一超时。
 *  ⚠️ 后端失败时返回 `{ok:false, error}`，HTTP 状态码可能是 400/502/500 ——
 *     所以判断成功必须同时看 r.ok **和** body.ok（旧前端的教训）。
 *     ⚠️ 但 `allowNotOk` 例外：见上面的说明。 */
export async function api<T = unknown>(path: string, opts: FetchOpts = {}): Promise<T> {
  const { timeoutMs = 120000, allowNotOk = false, ...rest } = opts;
  const ctl = new AbortController();
  const timer = timeoutMs > 0 ? setTimeout(() => ctl.abort(), timeoutMs) : null;
  let r: Response;
  try {
    r = await fetch(API_BASE + path, {
      ...rest,
      signal: ctl.signal,
      headers: { 'Content-Type': 'application/json', ...(rest.headers || {}) },
    });
  } catch (e) {
    if (timer) clearTimeout(timer);
    const msg = (e as Error)?.name === 'AbortError'
      ? `请求超时（${Math.round(timeoutMs / 1000)}s）：${path}`
      : `无法连接后端（${path}）：${(e as Error).message}`;
    throw new ApiError(msg);
  }
  if (timer) clearTimeout(timer);

  const text = await r.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    throw new ApiError(`返回不是 JSON（HTTP ${r.status}）：${text.slice(0, 200)}`, r.status);
  }
  const obj = (body || {}) as Record<string, unknown>;
  /* ⚠️ allowNotOk 时只把「HTTP 层失败」当异常；body.ok=false 是业务结果，原样返回。 */
  if (!r.ok) {
    throw new ApiError(String(obj.error || `HTTP ${r.status}`), r.status);
  }
  if (!allowNotOk && obj.ok === false) {
    /* ⭐ 报错文案的取值顺序：error → desc → msg → HTTP 码。
       后端不同接口用的字段名不统一（生图/探测用 desc，仙宫云控制台也用 desc），
       只认 error 的话会退化成一句毫无信息量的「HTTP 200」——
       用户看到「HTTP 200」根本不知道发生了什么（实测踩到：
       令牌无效时界面显示「无法获取实例：HTTP 200」）。 */
    throw new ApiError(
      String(obj.error || obj.desc || obj.msg || `HTTP ${r.status}`),
      r.status,
    );
  }
  return body as T;
}

const post = <T>(path: string, payload: unknown, timeoutMs?: number) =>
  api<T>(path, { method: 'POST', body: JSON.stringify(payload ?? {}), timeoutMs });

/* ── 只读接口 ──────────────────────────────────────────────────── */

/** 首屏唯一数据源。⚠️ 后端在 ComfyUI 不可达时**也应**快速返回（已修过 78s 超时）。 */
export const getBootstrap = () =>
  api<Bootstrap>('/api/bootstrap', { timeoutMs: 30000 });

/** 任务快照 —— 轮询用（1s 一次）。 */
export const getJob = () => api<Snapshot>('/api/job', { timeoutMs: 8000 });

export const pingComfy = () =>
  api<{ ok: boolean; desc: string; url?: string }>('/api/ping', { timeoutMs: 10000 });

/** OpenAI 兼容接口连通性探测（只发 GET /models，不产生计费）。
 *  ⭐ 填完 base_url + key 就能先测一次，不用等跑完一整轮分镜才发现 Key 错了。 */
export interface ApiProbeResult {
  ok: boolean;
  /** ok=成功；config=没填齐；auth=401/403；url=404 路径不对；http=其他状态码；net=连不上 */
  stage: 'ok' | 'config' | 'auth' | 'url' | 'http' | 'net';
  base: string;
  url?: string;
  ms?: number;
  status?: number;
  models?: string[];
  model_count?: number;
  detail?: string;
  desc: string;
}

export const probeApi = (
  kind: 'img' | 'vid' | 'llm' | 'tts',
  base?: string,
  key?: string,
) => {
  const q = new URLSearchParams({ kind });
  // 只在显式传了值时才带上，否则后端读已存设置
  if (base !== undefined) q.set('base', base);
  if (key !== undefined) q.set('key', key);
  return api<ApiProbeResult>(`/api/api_probe?${q.toString()}`, {
    timeoutMs: 25000,
    // ⭐ 探测失败（Key 错 / 地址错）是**有效结果**，要读 stage/desc 给用户看，
    //    不能当异常抛掉 —— 否则界面只会显示一个笼统的「请求失败」。
    allowNotOk: true,
  });
};

/** 文本模型连通性：真发一条最小 chat 请求。
 *  ⚠️ 与 probeApi 的区别：那个只 GET /models，**很多中转 /models 通但 chat 不通**
 *      （额外渠道校验，code 11128）。拆镜走的是 chat，所以必须测 chat。
 *  ⚠️ 会产生一次极小计费（约几十 token），只由用户点按钮触发。 */
export interface LlmProbeResult {
  ok: boolean;
  stage: 'ok' | 'config' | 'auth' | 'url' | 'channel' | 'rate' | 'http' | 'net';
  base: string;
  url?: string;
  ms?: number;
  status?: number;
  code?: number | null;
  model?: string;
  reply?: string;
  detail?: string;
  desc: string;
}

export const probeLlm = () =>
  api<LlmProbeResult>('/api/llm_probe', { timeoutMs: 90000, allowNotOk: true });

/** 文案 AI 改写 / 爆款开头：走后端 llm_chat（复用文本模型设定，不回显 Key）。 */
export interface LlmChatResult {
  ok: boolean;
  text?: string;
  model?: string;
  ms?: number;
  stage?: string;
  desc?: string;
  error?: string;
}

export const llmChat = (body: {
  messages: Array<{ role: string; content: string }>;
  temperature?: number;
  max_tokens?: number;
}) =>
  api<LlmChatResult>('/api/llm_chat', {
    method: 'POST',
    body: JSON.stringify(body ?? {}),
    timeoutMs: 120000,
    allowNotOk: true,
  });


/** 剧本 → 可出图「画面提示词」草稿（后端走 txt_channel/豆包，非原文塞 prompt） */
export interface ScriptDraftPromptRow {
  sid?: string;
  shot_no?: string;
  index?: number;
  prompt: string;
  dialogue?: string;
  seconds?: number;
  camera?: string;
}

export interface ScriptDraftPromptsResult {
  ok: boolean;
  rows?: ScriptDraftPromptRow[];
  source?: string;
  count?: number;
  model?: string;
  ms?: number;
  desc?: string;
  error?: string;
  stage?: string;
  raw_preview?: string;
}

export const scriptDraftPrompts = (body: {
  script: string;
  target_shots?: number;
  drama_name?: string;
  characters?: string;
  temperature?: number;
  max_tokens?: number;
}) =>
  api<ScriptDraftPromptsResult>('/api/script/draft_prompts', {
    method: 'POST',
    body: JSON.stringify(body ?? {}),
    timeoutMs: 360000,
    allowNotOk: true,
  });


/** 生图模型列表（下拉）。走后端 GET /api/direct_img/models，只读 /models，不计费。 */
export interface DirectImgModelsResult {
  ok: boolean;
  stage?: string;
  channel?: string;
  base?: string;
  url?: string;
  ms?: number;
  models?: string[];
  model_count?: number;
  detail?: string;
  desc?: string;
}

export const fetchDirectImgModels = (opts?: {
  channel?: string;
  base?: string;
  key?: string;
}) => {
  const q = new URLSearchParams();
  if (opts?.channel) q.set('channel', opts.channel);
  if (opts?.base !== undefined) q.set('base', opts.base);
  if (opts?.key !== undefined) q.set('key', opts.key);
  const qs = q.toString();
  return api<DirectImgModelsResult>(
    `/api/direct_img/models${qs ? `?${qs}` : ''}`,
    { timeoutMs: 25000, allowNotOk: true },
  );
};

/** 生图测试：真发 1 张小图。仅按钮触发。 */
export interface DirectImgTestResult {
  ok: boolean;
  stage?: string;
  channel?: string;
  model?: string;
  ms?: number;
  bytes?: number;
  path?: string;
  url?: string;
  prompt?: string;
  detail?: string;
  desc?: string;
}

export const testDirectImg = (body: {
  channel?: string;
  prompt?: string;
  force_direct?: boolean;
  img_api_base?: string;
  img_api_key?: string;
  img_api_model?: string;
  doubao_api_key?: string;
  doubao_base_url?: string;
  doubao_img_model?: string;
  img_channel?: string;
} = {}) =>
  api<DirectImgTestResult>('/api/direct_img/test', {
    method: 'POST',
    body: JSON.stringify(body ?? {}),
    timeoutMs: 180000,
    allowNotOk: true,
  });

/** 从剧本自动提取角色（填进「角色设定」）。
 *  ⭐ 角色设定是手填的，换剧本后旧角色会一直留着 —— 拆镜时会被整段
 *     拼进 system 提示词，于是新剧本里写着「沈知微」，模型却被告知
 *     「苏晚、陆砚舟」，画面必然和台词对不上。 */
export interface ExtractCharsResult {
  ok: boolean;
  characters?: string;
  count?: number;
  error?: string;
  truncated?: string[];
  warning?: string;
}

export const extractCharacters = (patch: {
  script?: string; drama_name?: string; genre?: string; custom_genre?: string;
}) => post<ExtractCharsResult>('/api/characters/extract', patch, 180000);

/** 按「角色设定」生成定妆照，落盘到剧集 character/。
 *  走区二同一条出图通道（remote=仙宫云 / local=本机）。
 *  names 可只生成部分角色；overwrite=true 覆盖已有同名 png。 */
export interface CharacterSheetItem {
  name: string;
  path?: string;
  url?: string;
  skipped?: boolean;
}
export interface CharacterSheetsResult {
  ok: boolean;
  items?: CharacterSheetItem[];
  errors?: { name?: string; error?: string }[];
  dir?: string;
  genre?: string;
  error?: string;
}
export const generateCharacterSheets = (body: {
  characters?: string;
  names?: string | string[];
  overwrite?: boolean;
}) => post<CharacterSheetsResult>('/api/characters/sheets', body, 900000);

/** P1-4：定妆 → 多视图 turnaround（opt-in）。落盘 refs/character/<名>_mv/。
 *  默认不改「生成定妆照」；须单独点「生成多视图」。 */
export interface CharacterMultiviewItem extends CharacterSheetItem {
  dir?: string;
  alias?: string;
  view_mode?: string;
  used_sheet_ref?: boolean;
}
export interface CharacterMultiviewResult {
  ok: boolean;
  items?: CharacterMultiviewItem[];
  errors?: { name?: string; error?: string }[];
  dir?: string;
  view_mode?: string;
  genre?: string;
  stage?: string;
  error?: string;
}
export const generateCharacterMultiview = (body: {
  characters?: string;
  names?: string | string[];
  view_mode?: string;
  overwrite?: boolean;
  use_sheet_ref?: boolean;
}) => post<CharacterMultiviewResult>('/api/characters/multiview', body, 900000);



/** 按「场景设定」生成场景图，落盘到剧集 refs/scene/。
 *  走区二同一条出图通道（remote=仙宫云 / local=本机）。 */
export interface SceneSheetItem {
  name: string;
  path?: string;
  url?: string;
  skipped?: boolean;
}
export interface SceneSheetsResult {
  scenes?: string;
  polished?: string[];
  ok: boolean;
  items?: SceneSheetItem[];
  errors?: { name?: string; error?: string }[];
  dir?: string;
  genre?: string;
  error?: string;
}
export const generateSceneSheets = (body: {
  scenes?: string;
  names?: string | string[];
  overwrite?: boolean;
}) => post<SceneSheetsResult>('/api/scenes/sheets', body, 900000);

/** P1-3：从剧本自动提取场景 + 轻量道具槽（填进「场景设定」/ shots_meta）。 */
export interface SceneExtractItem {
  name: string;
  desc?: string;
  props?: string[];
}
export interface ExtractScenesResult {
  ok: boolean;
  scenes?: string;
  count?: number;
  items?: SceneExtractItem[];
  props?: string[];
  used_llm?: boolean;
  struct_count?: number;
  llm_count?: number;
  llm_warning?: string;
  meta?: Record<string, unknown>;
  error?: string;
  warning?: string;
  polished?: string[];
  thin_names?: string[];
  rejected_thin?: string[];
  scene_retried?: boolean;
}
export const extractScenes = (patch: {
  script?: string;
  drama_name?: string;
  genre?: string;
  custom_genre?: string;
  apply_meta?: boolean;
  use_llm?: boolean;
  mock_text?: string;
}) => post<ExtractScenesResult>('/api/scenes/extract', patch, 180000);

export interface PolishScenesResult {
  ok: boolean;
  scenes?: string;
  count?: number;
  polished?: string[];
  thin_names?: string[];
  warning?: string;
  error?: string;
}
export const polishScenes = (patch: { scenes?: string; force?: boolean }) =>
  post<PolishScenesResult>('/api/scenes/polish', patch, 30000);


/** 一键把出场角色/场景自动写入 shots_meta 的 ref_image / ref_scene（P0）。 */
export interface RefsAutobindResult {
  ok: boolean;
  bind?: {
    ok?: boolean;
    changed?: boolean;
    shots?: number;
    bound_char?: number;
    bound_scene?: number;
    char_ratio?: number;
    scene_ratio?: number;
    char_files?: string[];
    scene_files?: string[];
    error?: string;
  };
  gate?: {
    ok?: boolean;
    checked?: number;
    error?: string;
    char_files?: string[];
    scene_files?: string[];
  };
  error?: string;
}
export const refsAutobind = (body: { overwrite?: boolean } = {}) =>
  post<RefsAutobindResult>('/api/refs/autobind', body, 60000);

/** 版本回退：把定妆照/场景图的某个历史版本（_vN）提升为当前定稿。
 *  后端会把回退前的定稿归档为新的 _vN，任何一步都可再退回。 */
export interface RefRollbackResult {
  ok: boolean;
  error?: string;
  desc?: string;
  final?: string;
  restored_from?: string;
  archived_to?: string | null;
  unchanged?: boolean;
}
export const refsRollback = (body: { kind: 'character' | 'scene'; name: string; version: string }) =>
  post<RefRollbackResult>('/api/refs/rollback', body, 60000);

/** 删除某个参考图版本（不可恢复）。version="" 删当前定稿，最近的旧版自动顶上。 */
export const refsDelete = (body: { kind: 'character' | 'scene'; name: string; version: string }) =>
  post<{ ok: boolean; error?: string; desc?: string; deleted?: string; promoted?: string | null }>(
    '/api/refs/delete', body, 60000);



export const getShots = () => api<ShotsPayload>('/api/shots');

export const checkWorkflow = () => api<WorkflowCheck>('/api/workflow/check', { timeoutMs: 60000 });

export const previewStage = (stage: StageKey) =>
  api<PreviewReport>(`/api/preview?stage=${encodeURIComponent(stage)}`, { timeoutMs: 60000 });

/** 成本护栏。shots 传镜数（不是镜号数组）。 */
export const getCost = (stage: StageKey | '', shots: number) =>
  api<CostReport>(`/api/cost?stage=${encodeURIComponent(stage)}&shots=${shots}`, { timeoutMs: 60000 });

export const getConsistency = () =>
  api<ConsistencyReport>('/api/consistency', { timeoutMs: 120000 });

/** P1-5：Vision / 多模态一致性抽检。mock=true 或传 mock_results 可离线。 */
export const checkConsistencyVision = (body?: {
  shots?: number[] | 'all' | string;
  kind?: 'character' | 'scene' | 'both';
  mock?: boolean;
  mock_results?: Record<string, unknown>;
  max_shots?: number;
}) => post<VisionConsistencyReport>('/api/consistency/vision', body || {}, 300000);

/** P1-5：把 Vision 未通过镜喂给 P1-2 retry_failed（默认 zone2）。 */
export const retryConsistencyFailed = (body?: {
  shots?: number[];
  stage?: StageKey;
  params?: Record<string, unknown>;
}) => post<{ ok: boolean; mode: string; steps: number; plan?: { stage: string; shot: number }[] }>(
  '/api/consistency/retry',
  body || {},
  60000,
);


export const getNts = () => api<NtsReport>('/api/nts', { timeoutMs: 30000 });

export const getRefLibrary = () => api<RefLibrary>('/api/ref/list', { timeoutMs: 20000 });

/* ── 写接口 ────────────────────────────────────────────────────── */

/** 保存设置（只有 POST，没有 GET —— 读设置走 bootstrap.settings）。 */
export const saveSettings = (params: Record<string, unknown>) =>
  post<{ ok: boolean; settings: Record<string, unknown>; channel_hygiene_warns?: string[] }>('/api/settings', params);

/** 上传剧本文件（txt/md/docx/pdf → 纯文本）。b64 不带 data: 前缀。 */
export const uploadScript = (name: string, b64: string) =>
  post<{ ok: boolean; name: string; chars: number; text: string }>('/api/upload', { name, b64 });

/** 上传参考素材（二进制）。kind: char=定妆照 / scene=场景图 / video=参考视频。 */
export const uploadRef = (body: {
  shot: number;
  name: string;
  b64: string;
  kind: 'char' | 'scene' | 'video';
  /** 定妆照替换第 n 槽 */
  index?: number;
  /** 定妆照追加新槽 */
  append?: boolean;
}) => post<RefUploadResult>('/api/ref/upload', body, 300000);

/** 把「已生成的片段」注册为某镜参考视频（后端建硬链接，不复制大文件）。 */
export const pickClipRef = (shot: number, name: string) =>
  post<RefUploadResult>('/api/ref/pick_clip', { shot, name });

/** ⭐ 启动任务。单镜重生成 = mode:'stage' + shots:[k]。 */
export const runJob = (payload: RunPayload) =>
  post<{ ok: boolean; mode: string; steps: number }>('/api/run', payload, 60000);

/** P1-2：只重试最近失败的镜级步骤（成功镜不动）。可选 stage 过滤。 */
export const retryFailedJob = (opts?: { stage?: StageKey; params?: Record<string, unknown> }) =>
  post<{ ok: boolean; mode: string; steps: number; plan?: { stage: string; shot: number }[] }>(
    '/api/run',
    { mode: 'retry_failed', stage: opts?.stage, params: opts?.params || {} },
    60000,
  );

export const stopJob = () => post<{ ok: boolean }>('/api/stop', {});

/** 保存分镜表（整表覆盖写，后端会先备份旧表）。 */
export const saveShots = (body: {
  params: Record<string, unknown>;
  shots: Record<string, unknown>[];
}) => post<{ ok: boolean; count: number; backup: string | null; csv: string }>('/api/shots', body);

/** 一键将本集全部分镜 asset_status 标为 approved（先备份 shots_meta；门闸仍保留）。 */
export const approveAllAssets = (body?: {
  params?: Record<string, unknown>;
  status?: string;
}) => post<{
  ok: boolean;
  count: number;
  approved: number;
  backup: string | null;
  csv: string;
  meta: string;
}>('/api/shots/approve_assets', body || {});

/** 分镜全局参数 → 写入每镜 shots_meta（all=覆盖；unset_only=仅未单独设置）。 */

/** 定点重拍：提升某版本为正式产物（旧正式版归档 _vN） */
export const promoteShotTake = (body: {
  shot: number;
  file: string;
  kind?: 'image' | 'video';
  params?: Record<string, unknown>;
}) => post<{ ok: boolean; path?: string; archived?: string | null; noop?: boolean }>(
  '/api/shots/promote_take', body,
);

/** 出图前按镜级 look_era 注入妆造描述 */
export const injectLooks = (body?: { params?: Record<string, unknown> }) =>
  post<{ ok: boolean; changed: number; count: number }>('/api/shots/inject_looks', body || {});

/** 资产影响面：哪些镜引用了角色/场景 */
export const assetsImpact = (body?: {
  characters?: string;
  scenes?: string;
  params?: Record<string, unknown>;
}) => post<{
  ok: boolean;
  count: number;
  shots: number[];
  reasons?: Record<string, string[]>;
}>('/api/assets/impact', body || {});

/** 按镜号整理导出包（剪映/CapCut 衔接） */
export const exportEpisodePack = (body?: {
  dest?: string;
  params?: Record<string, unknown>;
}) => post<{
  ok: boolean;
  path: string;
  name?: string;
  images?: number;
  videos?: number;
}>('/api/export/pack', body || {});

export const applyShotGlobals = (body: {
  mode?: 'all' | 'unset_only';
  params?: Record<string, unknown>;
  values?: Record<string, unknown>;
}) => post<{
  ok: boolean;
  mode: string;
  updated: number;
  total: number;
  fields: string[];
  backup: string | null;
  csv: string;
  values: Record<string, unknown>;
}>('/api/shots/apply_globals', body);

/** 在系统资源管理器里打开路径（目录 / 文件）。 */
export const openPath = (path: string) => post<{ ok: boolean }>('/api/open', { path });

/** 本机文件夹选择框（输出根目录）。取消时 path 为空串。 */
export const pickDir = (initial?: string) =>
  post<{ ok: boolean; path: string }>('/api/pick_dir', { initial: initial || '' }, 300000);

/* ── 仙宫云（GPU 算力）控制台 ───────────────────────────────────── */

export interface XgcInstance {
  id?: string;
  name?: string;
  status?: string;
  gpu_model?: string;
  gpu_count?: number;
  /** ⭐ 实例就绪后用来「连上去」的入口（官方接口在运行中才返回） */
  jupyter_url?: string;
  jupyter_token?: string;
  ssh_domain?: string;
  ssh_port?: string;
  ssh_user?: string;
  web_url?: string;
  /** 不同接口字段名不完全一致，这里放宽 —— 界面自己兜底显示 */
  [k: string]: unknown;
}

export interface XgcInstancesResult {
  ok: boolean;
  stage?: 'ok' | 'config' | 'auth' | 'http';
  desc?: string;
  instances?: XgcInstance[];
  count?: number;
  /** 账户余额（元）。后端顺手查的，界面用来提示「还能跑多久」。
   *  ⚠️ 可能为 null（余额接口偶发不可用），不要当成 0 显示。 */
  balance?: number | null;
}

/** 实例列表。token 传空则用后端已存的那个。
 *  ⭐ 用 allowNotOk：失败时后端给的是 {ok:false, stage, desc}，
 *     界面要**原样显示 desc**（「未找到访问令牌」这种），而不是抛异常。
 *     抛异常会丢掉 stage，也没法区分「没填令牌」和「令牌无效」。 */
export const xgcInstances = (token?: string) =>
  api<XgcInstancesResult>('/api/xgc/instances', {
    method: 'POST',
    body: JSON.stringify({ token: token ?? '' }),
    timeoutMs: 60000,
    allowNotOk: true,
  });

export type XgcAction =
  | 'list' | 'get' | 'images' | 'deploy'
  | 'boot' | 'shutdown' | 'release_gpu' | 'shutdown_destroy' | 'destroy';

export interface XgcCallResult {
  ok: boolean;
  stage?: string;
  desc?: string;
  action?: XgcAction;
  /** 这个动作会不会花钱 / 删数据 —— 前端据此决定要不要二次确认 */
  danger?: boolean;
  hint?: string;
  data?: unknown;
}

/** 执行一个动作。⚠️ 危险动作请先在界面二次确认再调。
 *  ⭐ 同样用 allowNotOk：动作失败时要拿到 desc / hint（例如「余额不足」），
 *     而不是一句「HTTP 200」。 */
export const xgcCall = (action: XgcAction, id?: string, payload?: Record<string, unknown>) =>
  api<XgcCallResult>('/api/xgc', {
    method: 'POST',
    body: JSON.stringify({
      action,
      payload: { ...(payload || {}), ...(id ? { id } : {}) },
    }),
    timeoutMs: 90000,
    allowNotOk: true,
  });

/* ── 产物预览 URL ──────────────────────────────────────────────── */

/** 产物（图/视频/音频）的浏览器可访问地址。后端限制在输出根目录之内。 */
export const artifactUrl = (path?: string | null) =>
  path ? `${API_BASE}/api/artifact?path=${encodeURIComponent(path)}` : '';

/** 拼接剧集目录与子路径。⚠️ 必须支持**任意段数** —— 双槽参考图是 4 段，
 *  写死 3 参会静默丢掉文件名，缩略图永远不显示（旧前端实测踩到）。 */
export const joinPath = (...parts: (string | undefined | null)[]) =>
  parts.filter((x) => x !== undefined && x !== null && x !== '')
    .join('/').replace(/\\/g, '/').replace(/\/{2,}/g, '/');

/** FileReader → 纯 base64（去掉 `data:...;base64,` 前缀）。 */
export function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => {
      const v = String(r.result || '');
      const k = v.indexOf('base64,');
      resolve(k >= 0 ? v.slice(k + 7) : v);
    };
    r.onerror = () => reject(new Error('读取文件失败'));
    r.readAsDataURL(file);
  });
}


/** 导入后剧本摘要（本地启发式；可选 LLM 润色，失败回落）。 */
export interface ScriptSummaryResult {
  ok: boolean;
  title?: string;
  summary?: string;
  preview?: string;
  chars?: number;
  lines?: number;
  est_shots?: number;
  source?: 'local' | 'llm';
  error?: string;
}
export const scriptSummary = (body: {
  script?: string;
  title_hint?: string;
  target_shots?: number;
  use_llm?: boolean;
}) => post<ScriptSummaryResult>('/api/script/summary', body, 90000);

/** 全局资产就绪：角色/场景文本 + 定妆/场景图文件计数。 */
export interface AssetsReadinessResult {
  ok: boolean;
  ready?: boolean;
  characters_text?: boolean;
  scenes_text?: boolean;
  char_names?: number;
  scene_names?: number;
  char_sheet_count?: number;
  scene_sheet_count?: number;
  char_files?: string[];
  scene_files?: string[];
  blockers?: string[];
  hint?: string;
  episode_dir?: string;
  error?: string;
}
export const assetsReadiness = (body: {
  require_sheets?: boolean;
  params?: Record<string, unknown>;
} = {}) => post<AssetsReadinessResult>('/api/assets/readiness', body, 30000);

/* ── 环境体检：这份工作流在当前这台 ComfyUI 上缺什么 ─────────────────
   ⭐ 目的：工作流要能「放到任何电脑都能用」。换机器时不该只丢一句
      `bad_combo`，而要直接说：哪个节点、缺什么文件、放哪个目录、
      影响哪些阶段、这台机器上有什么可以替代。 */
export interface PreflightMissing {
  node: string;
  type: string;
  title?: string;
  field: string;
  value: string;
  dir?: string;
  stages?: string[];
  alternatives?: string[];
}
export interface PreflightPack {
  pack: string;
  label: string;
  install: string;
  missing_types: string[];
  partial: boolean;
}
export interface PreflightCore {
  type: string;
  hint: string;
}
export interface PreflightResult {
  ok: boolean;
  missing: PreflightMissing[];
  /** ⭐ 缺插件：ComfyUI 加载时会整块丢节点、连线全断，比缺模型更难查 */
  missing_packs?: PreflightPack[];
  /** 缺 ComfyUI 自带的内置扩展（版本太旧，不是插件问题） */
  missing_core?: PreflightCore[];
  checked: number;
  comfy?: string;
  stages?: Record<string, number>;
  model_check_error?: string;
  error?: string;
  /** 本机 ComfyUI 报的算力设备（cuda / cpu） */
  devices?: { name: string; type: string }[];
  /** 有可用 NVIDIA 卡时是卡名，否则空串 */
  gpu?: string;
  /** 没有可用显卡时的可读提示 —— 换电脑最容易漏的一层 */
  gpu_warning?: string;
}
export const preflight = () => api<PreflightResult>('/api/preflight', { timeoutMs: 30000 });

/* 换电脑迁移清单（Markdown）。⚠️ 后端保证不含任何密钥 ——
   只导出地址/模型名/通道这类可公开配置。 */
export const migrateChecklist = () =>
  api<{ ok: boolean; markdown: string }>('/api/migrate/checklist', { timeoutMs: 30000 });
