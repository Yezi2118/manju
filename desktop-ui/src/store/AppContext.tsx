/* ══════════════════════════════════════════════════════════════════
   全局状态（Context + useReducer）
   —— 刻意不引入 Redux/zustand：状态只有「设置 / 分镜 / 任务 / 引导数据」四块，
      用 Context 足够，也少一个依赖。
   ⚠️ 关键设计：分镜（SHOTS）是**唯一编辑源**。用户改的任何字段先落在
      本地数组，点「保存」才写盘 —— 避免误改就落盘。
   ══════════════════════════════════════════════════════════════════ */
import React, {
  createContext, useCallback, useContext, useEffect, useMemo, useReducer, useRef,
} from 'react';
import * as api from '../api';
import type {
  Bootstrap, ConsistencyReport, NtsReport, RefLibrary, Shot, Snapshot,
} from '../api/types';
import { CHECK_FIELDS, NUMBER_FIELDS, TEXT_FIELDS } from './fields';
import { requestPage, takeAwaitShotPromptPreview, setOpenShotPromptPreview } from '../layout/pages';
import { shouldAutoOpenShotPromptPreview } from '../shotPromptAutoOpen';

export type Settings = Record<string, unknown>;

/** 定妆照归一化成字符串数组。
 *  ⚠️ 兼容三种历史形态：数组 / `"a|b|c"` 字符串 / 单文件名。 */
export function normalizeRefImage(v: unknown): string[] {
  if (Array.isArray(v)) return v.map((x) => String(x ?? '').trim());
  if (typeof v === 'string' && v) return v.split('|').map((x) => x.trim());
  return [];
}
export type BannerKind = 'ok' | 'err' | 'warn' | 'info';

export interface AppState {
  boot: Bootstrap | null;
  bootError: string | null;
  loading: boolean;

  /** 设置表单（本地镜像，改动即时写入，防抖落盘） */
  settings: Settings;
  /** 工作流里的当前值 —— 设置没填时的兜底来源 */
  current: Settings;

  /** ⭐ 分镜：唯一编辑源 */
  shots: Shot[];
  shotsDirty: boolean;
  episodeDir: string;

  refLib: RefLibrary | null;

  /** 任务快照（轮询写入） */
  snap: Snapshot | null;
  /** 是否有任务在跑（决定是否轮询） */
  busy: boolean;

  cons: ConsistencyReport | null;
  nts: NtsReport | null;

  banner: { text: string; kind: BannerKind } | null;

  /** 首屏是否已结束（成功或失败） */
  ready: boolean;
}

export const initialState: AppState = {
  boot: null, bootError: null, loading: true,
  settings: {}, current: {},
  shots: [], shotsDirty: false, episodeDir: '',
  refLib: null,
  snap: null, busy: false,
  cons: null, nts: null,
  banner: null,
  ready: false,
};

type Action =
  | { type: 'boot/start' }
  | { type: 'boot/ok'; boot: Bootstrap }
  | { type: 'boot/err'; error: string }
  | { type: 'settings/patch'; patch: Settings }
  | { type: 'shots/set'; shots: Shot[]; episodeDir?: string; dirty?: boolean }
  | { type: 'shots/patch'; index: number; patch: Partial<Shot> }
  | { type: 'shots/dirty'; dirty: boolean }
  | { type: 'reflib'; lib: RefLibrary | null }
  | { type: 'snap'; snap: Snapshot }
  | { type: 'busy'; busy: boolean }
  | { type: 'cons'; cons: ConsistencyReport | null }
  | { type: 'nts'; nts: NtsReport | null }
  | { type: 'banner'; banner: AppState['banner'] };

/* ⭐ 从任务产物里捞出「业务失败」文本。
   ⚠️ 为什么需要：ComfyUI 节点把错误写进**文本输出**（如「❌ 拆镜失败：HTTP 400 …」），
      而任务状态依然是 `done`、`job_errors` 也是空的。
      不主动检查就会出现「界面显示完成、实际 0 镜、什么都不说」——
      用户最难自查的失败形态（他以为跑成功了）。
   ⚠️ 只认 `❌` 开头的行：正常产物（分镜预览、状态文本）不带这个前缀，
      误报会把成功任务说成失败，比不报更糟。 */
export function collectFailureText(snap: Snapshot | null): string | null {
  const texts = (snap?.job?.outputs || []).flatMap((o) => o.texts || []);
  const bad = texts
    .flatMap((t) => String(t).split('\n'))
    .map((l) => l.trim())
    .filter((l) => l.startsWith('❌'));
  if (!bad.length) return null;
  // 去重后拼接；过长时截断，避免把整个响应体塞进横幅
  const uniq = Array.from(new Set(bad));
  const msg = uniq.join(' / ');
  return explainFailure(msg.length > 300 ? `${msg.slice(0, 300)}…` : msg);
}

/* ⭐ 把上游的原始报错翻译成「用户能照着修」的话。
   ⚠️ 后端返回的是给开发者看的 JSON（requestId、displayMsg 双语…），
      直接怼到界面上用户只会看到一坨乱码，还是不知道该改什么。
   这里只处理**已知的、有明确修法**的几种；未知错误原样保留（不要吞掉信息）。 */
export function explainFailure(raw: string): string {
  // 渠道校验（11128）：中转站/官方风控判定「不是官方客户端」
  if (/11128|request illegal|渠道校验|channel verification/i.test(raw)) {
    return '模型接口拒绝了这次请求（code 11128「请求被拦截 / 未通过渠道校验」）。'
      + '这不是剧本的问题：当前配置的模型端点（base_url）不接受非官方客户端调用。'
      + '解决：在「文本模型」页换一个可用的接口地址与 Key，或打开「空跑」先验证流程。';
  }
  // 鉴权
  if (/401|invalid_api_key|Incorrect API key/i.test(raw)) {
    return '模型接口鉴权失败（401）。去「文本模型」页检查 API Key 是否填对、是否已过期。';
  }
  // 模型名不存在
  if (/model_not_found|does not exist|no such model/i.test(raw)) {
    return '模型名不存在。去「文本模型」页确认「模型名」与该接口支持的列表一致。';
  }
  // 余额
  if (/insufficient|quota|余额|欠费/i.test(raw)) {
    return '模型账户余额不足或额度用尽。充值后再试。';
  }
  // 超时 / 网络
  if (/timeout|timed out|Connection|连不上|Network is unreachable/i.test(raw)) {
    return '连不上模型接口（超时/网络）。检查 base_url 是否可达、是否需要代理。';
  }
  return raw;
}

/* ⭐ 后端分镜数比本地多 ⇒ 一定发生了「拆镜」。
   这时必须接受后端版本（否则用户看不到刚生成的分镜），
   即使本地还有未保存改动 —— 那些改动针对的是已经不存在的旧镜。
   ⚠️ 只在**变多**时让位：变少可能是用户在删镜，不能拿后端旧数据覆盖他。 */
function shotCountGrew(local: Shot[], remote: unknown): boolean {
  if (!Array.isArray(remote)) return false;
  return remote.length > local.length;
}

export function reducer(state: AppState, a: Action): AppState {  switch (a.type) {
    case 'boot/start':
      return { ...state, loading: true, bootError: null };
    case 'boot/ok': {
      const b = a.boot;
      return {
        ...state,
        loading: false,
        boot: b,
        bootError: null,
        /* 值来源优先级：工作流当前值 → 后端保存的设置 → **本地已有值**。
           ⚠️ 最后一项 `...state.settings` 是必须的：本 action 不只用于首屏，
           `refreshBoot()` 在**每次任务跑完**都会派发它（见轮询 useEffect）。
           若这里整体替换，用户刚粘贴/上传的剧本、刚改的参数就会被后端旧值
           冲掉 —— 表现为「上传了剧本，跑一次就没了」。首次加载时
           state.settings 是 {}，所以这一项不影响首屏行为。 */
        settings: { ...(b.current || {}), ...(b.settings || {}), ...state.settings },
        current: b.current || {},
        /* ⭐⭐ 分镜也必须遵守同一条「本地优先」规则 —— 但只在**有未保存改动**时。
           ⚠️ 这里踩过：`refreshBoot()` 在每次任务跑完都会派发 boot/ok，
              原来无条件写 `shots: b.shot_data.shots` + `shotsDirty: false`，
              于是用户在分镜工作台改了一半提示词、点执行，
              跑完那一瞬间**编辑内容被后端旧数据覆盖**，脏标记还被清成 false
              ⇒ `reloadShots` 的守卫（读 shotsDirtyRef）失效、
              ⇒ `beforeunload` 的关窗提醒也失效（都读同一个标记）。
              表现就是「改的东西莫名其妙没了，而且关窗也不再提示」。
           ⭐ 但「区一刚拆完镜」是例外：那时后端**多了新分镜**，
              本地那份是旧的，必须让位，否则用户看不到刚生成的分镜。
              判据：镜数变多了 → 一定发生了拆镜，接受后端版本。 */
        shots: (state.shotsDirty && !shotCountGrew(state.shots, b.shot_data?.shots))
          ? state.shots
          : ((b.shot_data?.shots as Shot[]) || []),
        shotsDirty: state.shotsDirty
          && !shotCountGrew(state.shots, b.shot_data?.shots),
        episodeDir: b.shot_data?.episode_dir || b.episode?.dir || '',
        busy: !!b.busy,
        ready: true,
      };
    }
    case 'boot/err':
      return { ...state, loading: false, bootError: a.error, ready: true };
    case 'settings/patch':
      return { ...state, settings: { ...state.settings, ...a.patch } };
    case 'shots/set':
      return {
        ...state, shots: a.shots, shotsDirty: !!a.dirty,
        episodeDir: a.episodeDir !== undefined ? a.episodeDir : state.episodeDir,
      };
    case 'shots/patch': {
      const next = state.shots.slice();
      if (!next[a.index]) return state;
      next[a.index] = { ...next[a.index], ...a.patch };
      return { ...state, shots: next, shotsDirty: true };
    }
    case 'shots/dirty':
      return { ...state, shotsDirty: a.dirty };
    case 'reflib':
      return { ...state, refLib: a.lib };
    case 'snap':
      return { ...state, snap: a.snap };
    case 'busy':
      return { ...state, busy: a.busy };
    case 'cons':
      return { ...state, cons: a.cons };
    case 'nts':
      return { ...state, nts: a.nts };
    case 'banner':
      return { ...state, banner: a.banner };
    default:
      return state;
  }
}

interface Ctx extends AppState {
  dispatch: React.Dispatch<Action>;
  /** 改一个设置项（即时写入本地 + 防抖落盘） */
  setSetting: (key: string, value: unknown) => void;
  patchSettings: (patch: Settings) => void;
  /** 收集当前设置 → 提交给后端的 params */
  collect: () => Settings;
  /** ⭐ 立刻把当前设置落盘（不等防抖）。
   *  ⚠️ 为什么需要：设置是 600ms 防抖自动保存的，用户看不到任何「已保存」反馈，
   *     会怀疑「我填的 Key 到底存了没有」—— 尤其填完就关窗口/切页的情况。
   *     给一个显式按钮，把「保存」变成用户可确认的动作。 */
  saveSettings: () => Promise<void>;
  patchShot: (index: number, patch: Partial<Shot>) => void;
  /** 整体替换分镜（增删排序后） */
  replaceShots: (shots: Shot[]) => void;
  reloadShots: (opts?: { silent?: boolean; force?: boolean }) => Promise<void>;
  persistShots: (opts?: { silent?: boolean; shots?: Shot[] }) => Promise<void>;
  reloadRefLib: () => Promise<void>;
  say: (text: string, kind?: BannerKind, ms?: number) => void;
  refreshBoot: () => Promise<void>;
  /** 标记任务开始 / 结束（驱动轮询） */
  setBusy: (busy: boolean) => void;
  /** ⭐ 该控件在当前工作流里是否存在。false = 界面上的选择不会生效，
   *  必须置灰并打标 —— 绝不静默（尤其「本地⇄云端」两个花钱开关）。 */
  missingRole: (key: string) => boolean;
  /** 跑一次剧情体检（NTS）并把结果写进 store */
  loadNts: () => Promise<void>;
  /** 跑一次一致性检查并把结果写进 store */
  loadConsistency: () => Promise<void>;
}

const AppCtx = createContext<Ctx | null>(null);

/* 区一刚拆完镜（0 镜 → 有镜）时把分镜工作台带到用户眼前。
   本项目是一页一菜单架构，所以「滚到分镜工作台」= 切到 storyboard 页。
   pages.tsx 只依赖 react + semi-icons，不反向依赖 store，可安全静态引入。 */
function scrollToStoryboard() {
  requestPage('storyboard');
}

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [state, dispatch] = useReducer(reducer, initialState);
  const saveTimer = useRef<number | null>(null);
  const bannerTimer = useRef<number | null>(null);
  /* ⭐ shotsDirty 的镜像 ref —— reloadShots 的守卫要读「当前」脏标记，
     但把 state.shotsDirty 放进依赖会让轮询 useEffect 每编辑一次就重建定时器。
     用 ref 读最新值，依赖里只留 say，定时器全程稳定。 */
  const shotsDirtyRef = useRef(false);
  /* ⭐ 上一次任务步数镜像 —— 逐镜实时回显用（step_results 增长 → 静默刷新分镜） */
  const lastStepsRef = useRef(-1);
  /* ⭐ shots 的镜像 ref —— 轮询终止分支要判断「是不是 0 镜 → 有镜」，
     用 ref 读最新值以免把 shots 放进依赖。 */
  const shotsRef = useRef<Shot[]>([]);

  /* ── 参数收集规则 ──
     ⚠️ 白名单收集：只发后端 DEFAULT_SETTINGS 里的 key + 厂商/引擎面板的值。
        多余的 key 后端会忽略，但保持干净更利于将来换后端。
     ⭐ collect()（手动保存 / 提交任务）与防抖落盘**共用这一份**，
        避免「手动保存」和「自动保存」两套规则不一致。 */
  const collectFrom = useCallback((s: Settings): Settings => {
    const p: Settings = {};
    (TEXT_FIELDS as readonly string[]).forEach((k) => {
      const v = s[k];
      if (v === undefined) return;
      p[k] = NUMBER_FIELDS.has(k) ? (v === '' || v === null ? null : Number(v)) : v;
    });
    (CHECK_FIELDS as readonly string[]).forEach((k) => { p[k] = !!s[k]; });
    // 厂商 / 引擎面板的值（点号全名 key，如 `model.aspect_ratio`）原样带上
    Object.keys(s).forEach((k) => {
      if (k in p) return;
      if ((TEXT_FIELDS as readonly string[]).includes(k)) return;
      if ((CHECK_FIELDS as readonly string[]).includes(k)) return;
      if (k === 'script') return;
      if (/^[a-z0-9]+_(vendor|v\d+_)/.test(k) || k.startsWith('model.')) p[k] = s[k];
    });
    p.script = s.script ?? '';
    return p;
  }, []);

  const collect = useCallback((): Settings => collectFrom(state.settings),
    [collectFrom, state.settings]);

  /* ── 防抖落盘 ──
     ⚠️⚠️ 必须用 ref 读「最新」settings，不能直接用 collect 闭包。
     原因：setSetting 是「先 dispatch、再 scheduleSave」，而 scheduleSave 里
     排进 setTimeout 的 flushSettings 属于**本次渲染**，它的 collect 读的是
     dispatch **之前**的 state。结果就是：
       · 每改一次，落盘的是「上一次」的值（永远慢一拍）；
       · 若最后一次改动后没有后续输入来刷新闭包，那个改动**永远不会落盘**
         —— 实测：清空 API Key 后界面显示已空，后端却仍保留旧 Key。
     用 ref 每次渲染同步最新值，flush 时读 ref 即可拿到当前值。 */
  const settingsRef = useRef(state.settings);
  useEffect(() => { settingsRef.current = state.settings; }, [state.settings]);

  const say = useCallback((text: string, kind: BannerKind = 'info', ms = 5000) => {
    if (bannerTimer.current) window.clearTimeout(bannerTimer.current);
    dispatch({ type: 'banner', banner: text ? { text, kind } : null });
    if (text && ms > 0) {
      bannerTimer.current = window.setTimeout(
        () => dispatch({ type: 'banner', banner: null }), ms);
    }
  }, []);

  const flushSettings = useCallback(async () => {
    try {
      const res = await api.saveSettings(collectFrom(settingsRef.current));
      const warns = Array.isArray((res as { channel_hygiene_warns?: unknown })?.channel_hygiene_warns)
        ? ((res as { channel_hygiene_warns: string[] }).channel_hygiene_warns || [])
        : [];
      for (const w of warns) {
        if (w) say(String(w), 'warn', 8000);
      }
      const synced = (res as { settings?: Record<string, unknown> })?.settings;
      if (synced && typeof synced === 'object') {
        const patch: Record<string, unknown> = {};
        for (const k of ['img_channel', 'video_channel', 'video_local', 'image_local', 'img_direct_off'] as const) {
          if (k in synced && synced[k] !== settingsRef.current[k]) patch[k] = synced[k];
        }
        if (Object.keys(patch).length) {
          // 只 dispatch，不 scheduleSave，避免卫生回落再触发保存环
          settingsRef.current = { ...settingsRef.current, ...patch };
          dispatch({ type: 'settings/patch', patch });
        }
      }
    } catch { /* 静默：保存失败不打断操作 */ }
  }, [collectFrom, say]);

  const scheduleSave = useCallback(() => {
    if (saveTimer.current) window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(flushSettings, 600);
  }, [flushSettings]);

  const setSetting = useCallback((key: string, value: unknown) => {
    dispatch({ type: 'settings/patch', patch: { [key]: value } });
    scheduleSave();
  }, [scheduleSave]);

  const patchSettings = useCallback((patch: Settings) => {
    dispatch({ type: 'settings/patch', patch });
    scheduleSave();
  }, [scheduleSave]);

  /* ── 分镜 ── */
  const patchShot = useCallback((index: number, patch: Partial<Shot>) => {
    dispatch({ type: 'shots/patch', index, patch });
  }, []);

  const replaceShots = useCallback((shots: Shot[]) => {
    shotsRef.current = shots;
    dispatch({ type: 'shots/set', shots, dirty: true });
  }, []);

  const persistShots = useCallback(async (opts?: { silent?: boolean; shots?: Shot[] }) => {
    // 允许传入刚 replace 的 shots，避免 React state 尚未提交时把旧 asset_status 写回盘
    // 默认读 shotsRef（同步于 replaceShots），不要用本闭包的 state.shots，
    // 否则批准后立刻点「开始」会把未批准的旧表写回，门闸继续拒绝。
    const list = opts?.shots ?? shotsRef.current ?? state.shots;
    const payload = {
      params: collect(),
      shots: list.map((s, i) => ({
        sid: String(i + 1), shot_no: String(i + 1),
        prompt: s.prompt || '', dialogue: s.dialogue || '',
        seconds: Number(s.seconds) || 4, camera: s.camera || '推近',
        gen_mode: s.gen_mode || 't2i', engine: s.engine || '',
        // 定妆照落盘统一成 "a|b|c"（空槽剔除）；无定妆照传 '' 表示显式清空
        ref_image: normalizeRefImage(s.ref_image).filter(Boolean).join('|'),
        ref_scene: s.ref_scene || '',
        ref_video: s.ref_video || '',
        status: s.status || '',
        asset_status: s.asset_status || '',
        look_era: s.look_era || '',
        people: s.people || [],
        emotion: s.emotion == null ? null : s.emotion,
        // 镜级覆盖（必须随表保存，否则 save_shots 因 sent_any 会丢掉旧 meta）
        img_aspect: s.img_aspect || '',
        img_direct_size: s.img_direct_size || '',
        img_api_model: s.img_api_model || '',
        seed: s.seed == null ? null : s.seed,
        img_cfg: s.img_cfg == null ? null : s.img_cfg,
        i2i_denoise: s.i2i_denoise == null ? null : s.i2i_denoise,
        negative_prompt: s.negative_prompt || '',
        vid_duration: s.vid_duration == null || s.vid_duration === '' ? null : s.vid_duration,
        motion_strength: s.motion_strength == null ? null : s.motion_strength,
      })),
    };
    const j = await api.saveShots(payload);
    dispatch({ type: 'shots/dirty', dirty: false });
    if (!opts?.silent) {
      say(`已保存 ${j.count} 镜${j.backup ? '（旧表已备份）' : ''}`, 'ok');
    }
  }, [collect, state.shots, say]);

  const reloadShots = useCallback(async (opts?: { silent?: boolean; force?: boolean }) => {    /* ⚠️ silent 只控制「是否提示错误」，**不**放行覆盖未保存改动。
       放行会丢掉用户正在编辑的提示词（旧前端 app.js 明确写了
       「有未保存改动时不覆盖」）。要强制覆盖必须显式传 force。 */
    if (!opts?.force && shotsDirtyRef.current) return;
    try {
      const j = await api.getShots();
      dispatch({
        type: 'shots/set', shots: (j.shots as Shot[]) || [],
        episodeDir: j.episode_dir, dirty: false,
      });
    } catch (e) {
      if (!opts?.silent) say('读分镜失败：' + (e as Error).message, 'err');
    }
  }, [say]);

  const reloadRefLib = useCallback(async () => {
    try {
      dispatch({ type: 'reflib', lib: await api.getRefLibrary() });
    } catch {
      // ⚠️ 静默降级：素材库只是「省一次上传」的便利，不能挡住上传
      dispatch({ type: 'reflib', lib: null });
    }
  }, []);

  const refreshBoot = useCallback(async () => {
    try {
      dispatch({ type: 'boot/ok', boot: await api.getBootstrap() });
    } catch { /* 静默 */ }
  }, []);

  const setBusy = useCallback((busy: boolean) => dispatch({ type: 'busy', busy }), []);

  const missingRole = useCallback(
    (key: string) => !!state.boot?.missing_roles?.some((m) => m.key === key),
    [state.boot],
  );

  /* ⭐ 剧情体检 / 一致性检查：把请求与提示语集中在 store 里，
     这样工具条按钮与面板共用同一条路径，不会两处逻辑不一致。 */
  const loadNts = useCallback(async () => {
    try {
      const rep = await api.getNts();
      dispatch({ type: 'nts', nts: rep });
      const e = rep.emotion || ({} as NtsReport['emotion']);
      if (!rep.available) say('剧情体检：' + (e.summary || '暂无情绪数据'), 'warn', 7000);
      else if (e.ok) say('剧情体检通过：' + (e.summary || ''), 'ok', 7000);
      else say('剧情体检：' + (e.summary || '有建议待处理'), 'warn', 7000);
    } catch (e) {
      say('剧情体检失败：' + (e as Error).message, 'err', 8000);
    }
  }, [say]);

  const loadConsistency = useCallback(async () => {
    try {
      const rep = await api.getConsistency();
      dispatch({ type: 'cons', cons: rep });
      const s = rep.summary || ({} as NonNullable<ConsistencyReport['summary']>);
      if (!rep.available) say('一致性检查不可用：' + (rep.reason || '未知原因'), 'warn', 7000);
      else if (s.verdict === 'skip') say(s.headline || '没有可校验的镜', 'warn', 7000);
      else if (s.verdict === 'ok') say(s.headline || '各镜与参考图一致', 'ok', 7000);
      else say(s.headline || '有镜需要复核', 'warn', 7000);
    } catch (e) {
      say('一致性检查失败：' + (e as Error).message, 'err', 8000);
    }
  }, [say]);

  /* ── 首屏 ── */
  useEffect(() => {
    let alive = true;
    dispatch({ type: 'boot/start' });
    api.getBootstrap()
      .then((b) => { if (alive) dispatch({ type: 'boot/ok', boot: b }); })
      .catch((e) => { if (alive) dispatch({ type: 'boot/err', error: e.message }); });
    return () => { alive = false; };
  }, []);

  useEffect(() => { void reloadRefLib(); }, [reloadRefLib]);

  /* shotsDirty 的镜像（供 reloadShots 的守卫读取最新值，见上面的 ref 说明） */
  useEffect(() => { shotsDirtyRef.current = state.shotsDirty; }, [state.shotsDirty]);
  /* shots 的镜像（供轮询终止分支判断 0 镜 → 有镜） */
  useEffect(() => { shotsRef.current = state.shots; }, [state.shots]);

  /* ⭐ 有未保存的分镜改动时，关窗/刷新给一次拦截提醒 ——
     否则用户改了半天提示词，手一抖刷新就全没了（旧前端有同样的守卫）。 */
  useEffect(() => {
    if (!state.shotsDirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
      return '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [state.shotsDirty]);

  /* ── 任务轮询 ──
     ⚠️ 全局单一定时器：四处置进度（顶栏 / 底栏 / 抽屉 / 分镜卡）都读同一个
        snapshot，保证显示的是同一个数，不会两处不一致。 */
  useEffect(() => {
    if (!state.busy) return;
    let stopped = false;
    const tick = async () => {
      try {
        const s = await api.getJob();
        if (stopped) return;
        dispatch({ type: 'snap', snap: s });
        /* ⭐ 逐镜实时回显：每当 step_results 增长（一镜完成），静默刷新分镜 ——
           用户「出一张图就能在对应分镜里看到」，不必等整批跑完。
           ⚠️ 有未保存改动时不刷（reloadShots 内部会因 dirty 跳过，这里也跳过）。 */
        const nSteps = (s.step_results || []).length;
        if (nSteps !== lastStepsRef.current) {
          lastStepsRef.current = nSteps;
          if (!shotsDirtyRef.current) void reloadShots({ silent: true });
        }
        const running = s.pipeline_state === 'running' || s.pipeline_state === 'starting';
        if (!running) {
          dispatch({ type: 'busy', busy: false });
          /* ⭐ 跑完必须刷新剧集信息（顶栏工作流 mtime / 剧集镜头数 / 产物数），
             否则界面还停在开跑前的旧状态。 */
          void refreshBoot();
          /* ⭐ 跑完必须刷新分镜：区一产出的提示词 / 区二产出的画面必须**立刻**
             出现在分镜卡里，否则用户以为「跑完了但什么都没发生」。
             ⚠️ 有未保存改动时**不覆盖**（reloadShots 内部会因 dirty 直接返回），
                避免丢掉用户正在编辑的提示词 —— 这是旧前端写明的约定。 */
          if (!shotsDirtyRef.current) {
            const hadNoShots = shotsRef.current.length === 0;
            const awaitPreview = takeAwaitShotPromptPreview();
            await reloadShots({ silent: true });
            /* only zone1 / storyboard-split auto-opens preview; charsheets must not */
            if (shouldAutoOpenShotPromptPreview(awaitPreview, s)) {
              /* 不依赖 shotsRef 是否已同步：弹窗读 store.shots，下一拍会刷新 */
              setOpenShotPromptPreview(true);
              say('拆镜完成：请预览画面提示词，改完点「认可并导入分镜台」', 'ok', 8000);
            } else if (hadNoShots && shotsRef.current.length > 0) {
              /* 兼容：未置预览旗时仍滚到分镜台 */
              scrollToStoryboard();
            }
          }
          /* ⭐⭐ 关键：ComfyUI 节点把业务错误写进**文本输出**（如
             「❌ 拆镜失败：HTTP 400 …」），任务状态仍是 done、job_errors 也是空。
             ⇒ 不检查产物就会出现「显示完成、实际 0 镜、什么都不说」。
             这是用户最难自查的失败形态（他以为跑成功了）。
             所以任务一结束就扫一遍产物文本，把 ❌ 行直接抛给用户看。 */
          const fail = collectFailureText(s);
          if (fail) {
            say(`任务结束但有错误：${fail}`, 'err', 20000);
          }
        }
      } catch { /* 网络抖动：跳过这一拍 */ }
    };
    void tick();
    const t = window.setInterval(tick, 1000);
    return () => { stopped = true; window.clearInterval(t); };
  }, [state.busy, reloadShots, refreshBoot]);

  const value = useMemo<Ctx>(() => ({
    ...state,
    dispatch,
    setSetting, patchSettings, collect,
    saveSettings: flushSettings,
    patchShot, replaceShots, reloadShots, persistShots,
    reloadRefLib, say, refreshBoot, setBusy, missingRole, loadNts, loadConsistency,
  }), [state, setSetting, patchSettings, collect, flushSettings, patchShot, replaceShots,
       reloadShots, persistShots, reloadRefLib, say, refreshBoot, setBusy, missingRole,
       loadNts, loadConsistency]);
  return <AppCtx.Provider value={value}>{children}</AppCtx.Provider>;
}

export function useApp(): Ctx {
  const c = useContext(AppCtx);
  if (!c) throw new Error('useApp 必须在 <AppProvider> 内使用');
  return c;
}
