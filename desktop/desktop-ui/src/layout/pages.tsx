/* ══════════════════════════════════════════════════════════════════
   菜单定义 —— 创客入口（上）+ 流水线页面（下），扁平侧栏。
   「剧本」与「基本设定」已合并为「剧本与设定」一页（key 仍是 script）。
   script / style / llm / media / cloud / output / episode / changelog 仍保留路由与 PAGE_MAP，
   侧栏隐藏；llm/media 走 GlobalSettings「模型配置」；output/episode 走设置 Tab；
   changelog 仅首页右侧「更新记录」面板（亦可 requestPage 直达旧页）。
   ══════════════════════════════════════════════════════════════════ */
import type { ReactNode } from 'react';
import {
  IconColorPalette, IconPlay, IconEdit, IconPulse, IconStar,
  IconGridSquare, IconComment, IconImage, IconServer, IconFolder, IconSetting, IconBook, IconHistory,
  IconDownload, IconVideo, IconEdit2, IconUpload,
} from '@douyinfe/semi-icons';

export type PageKey =
  | 'home'
  | 'video-create' | 'copywriting' | 'cover' | 'batch-hd'
  | 'script' | 'storyboard' | 'style'
  | 'resources'
  | 'tools'
  | 'tutorials'
  | 'changelog'
  | 'llm' | 'media' | 'cloud' | 'output' | 'voice' | 'episode';

export interface PageDef {
  key: PageKey;
  /** 侧栏显示名 */
  name: string;
  /** 页头副标题 */
  desc: string;
  icon: ReactNode;
  /** 所属分组（侧栏分组标题；首页单独） */
  group: string;
}

export const PAGES: PageDef[] = [
  {
    key: 'home', name: '我的首页', group: '创作',
    desc: '流水线总览与快捷入口',
    icon: <IconColorPalette />,
  },
  {
    key: 'video-create', name: '视频创作', group: '创作',
    desc: '开始原创：剧本→风格与比例→全局资产→分镜出图（小云雀式流水线）',
    icon: <IconPlay />,
  },
  {
    key: 'copywriting', name: '文案创作', group: '创作',
    desc: '文案入口：接到「剧本与设定」真实拆镜流程',
    icon: <IconEdit />,
  },
  {
    key: 'voice', name: '配音制作', group: '创作',
    desc: '配音后端、音色与云端 TTS 接口（预留）',
    icon: <IconPulse />,
  },
  {
    key: 'cover', name: '封面制作', group: '创作',
    desc: '创客式封面工场：比例 / 边框 / 主图标题分集 / 本地配置与 PNG',
    icon: <IconStar />,
  },
  {
    key: 'batch-hd', name: '批量超清', group: '创作',
    desc: '多图上传 / 保存路径 / 倍率与并行 / 开始高清（暂未接入超清 API 时为本地列表）',
    icon: <IconUpload />,
  },
  {
    key: 'script', name: '剧本与设定', group: '内容',
    desc: '剧本→摘要→项目设置(风格≠题材·比例)→全局定妆/无人场景；画面风格另页',
    icon: <IconEdit2 />,
  },
  {
    key: 'storyboard', name: '分镜工作台', group: '内容',
    desc: '分集拆镜：画面提示词 + @资产绑定 → 批量出图 / 单镜重拍',
    icon: <IconGridSquare />,
  },
  {
    key: 'resources', name: '精品资源', group: '设定',
    desc: '优秀精品 LoRA 目录：预览 / 标签 / 强度建议，套用为风格 LoRA',
    icon: <IconFolder />,
  },
  {
    key: 'style', name: '画面风格', group: '设定',
    desc: '漫剧风格包（视觉）+ 画风串；与题材分开',
    icon: <IconColorPalette />,
  },
  {
    key: 'llm', name: '文本模型', group: '模型',
    desc: '剧本 → 分镜表 用的大模型',
    icon: <IconComment />,
  },
  {
    key: 'media', name: '生图生视频', group: '模型',
    desc: '云端 / 本地出图、引擎厂商与参数、云端 API Key',
    icon: <IconImage />,
  },
  {
    key: 'cloud', name: '云服务器', group: '模型',
    desc: '仙宫云 GPU 实例：填令牌即可看实例、开机 / 关机 / 销毁',
    icon: <IconServer />,
  },
  {
    key: 'tools', name: '实用工具', group: '产出',
    desc: '工作流自检、本步预览、打开目录、刷新与日志',
    icon: <IconSetting />,
  },
  {
    key: 'tutorials', name: '教程教学', group: '产出',
    desc: '小云雀对齐流水线：剧本→摘要→设置→定妆/场景→分镜→出图→导出',
    icon: <IconBook />,
  },
  {
    key: 'changelog', name: '更新记录', group: '产出',
    desc: '本地产品变更摘要（静态 curated，不含报告正文）',
    icon: <IconHistory />,
  },
  {
    key: 'output', name: '输出设定', group: '产出',
    desc: '输出根目录、成片尺寸、复用分镜表等非配音产出设定',
    icon: <IconDownload />,
  },
  {
    key: 'episode', name: '当前剧集', group: '产出',
    desc: '剧集信息、产物状态、日志与产物浏览器',
    icon: <IconVideo />,
  },
];

export const PAGE_MAP: Record<PageKey, PageDef> =
  PAGES.reduce((m, p) => { m[p.key] = p; return m; }, {} as Record<PageKey, PageDef>);

/** 侧栏分组顺序（首页不走分组标题，仅作 PAGE_MAP 元数据） */
export const GROUPS = ['创作', '内容', '设定', '模型', '产出'];

/* ══════════════════════════════════════════════════════════════════
   页面跳转通道 —— 让 store / 任意组件能请求切换左侧菜单的当前页。
   「开始原创」落地可用 from=original / session 启创客式分镜 chrome，
   其它入口保持漫剧流水线底栏，互不破坏。
   ══════════════════════════════════════════════════════════════════ */
let navListener: ((k: PageKey) => void) | null = null;

export type PageNavOpts = { from?: 'original'; openImport?: 'storyboard' | 'prompts' };
export type SbChrome = 'default' | 'maker';

const SB_CHROME_KEY = 'drama.sbChrome';
const OPEN_IMPORT_KEY = 'drama.openImport';
let pendingOpts: PageNavOpts | undefined;

/** 分镜台挂载后消费：打开导入分镜 / 导入提示词文件框 */
export function peekOpenImport(): 'storyboard' | 'prompts' | null {
  try {
    const v = sessionStorage.getItem(OPEN_IMPORT_KEY);
    if (v === 'storyboard' || v === 'prompts') return v;
  } catch { /* */ }
  return null;
}

export function takeOpenImport(): 'storyboard' | 'prompts' | null {
  const v = peekOpenImport();
  try { sessionStorage.removeItem(OPEN_IMPORT_KEY); } catch { /* */ }
  return v;
}

/** Survives React Strict Mode remount; sessionStorage alone is cleared too early. */
let stickyOpenImport: 'storyboard' | 'prompts' | null = null;

export function setOpenImport(kind: 'storyboard' | 'prompts' | null) {
  try {
    if (kind) sessionStorage.setItem(OPEN_IMPORT_KEY, kind);
    else sessionStorage.removeItem(OPEN_IMPORT_KEY);
  } catch { /* */ }
  if (kind) stickyOpenImport = kind;
  else stickyOpenImport = null;
}

/** Peek sessionStorage into sticky, clear storage; return sticky (do not clear sticky). */
export function consumeOpenImportSticky(): 'storyboard' | 'prompts' | null {
  const fromSs = peekOpenImport();
  if (fromSs) {
    stickyOpenImport = fromSs;
    try { sessionStorage.removeItem(OPEN_IMPORT_KEY); } catch { /* */ }
  }
  return stickyOpenImport;
}

export function clearOpenImportSticky() {
  stickyOpenImport = null;
  try { sessionStorage.removeItem(OPEN_IMPORT_KEY); } catch { /* */ }
}



/* ── 拆镜完成后：预览分镜提示词节点 ── */
const AWAIT_PREVIEW_KEY = 'drama.awaitShotPromptPreview';
const OPEN_PREVIEW_KEY = 'drama.openShotPromptPreview';
let stickyOpenPreview = false;

/** zone1 / 拆镜启动时置位；任务结束后若仍置位则弹出预览 */
export function setAwaitShotPromptPreview(on: boolean) {
  try {
    if (on) sessionStorage.setItem(AWAIT_PREVIEW_KEY, '1');
    else sessionStorage.removeItem(AWAIT_PREVIEW_KEY);
  } catch { /* */ }
}

export function takeAwaitShotPromptPreview(): boolean {
  try {
    const on = sessionStorage.getItem(AWAIT_PREVIEW_KEY) === '1';
    sessionStorage.removeItem(AWAIT_PREVIEW_KEY);
    return on;
  } catch {
    return false;
  }
}

export function peekAwaitShotPromptPreview(): boolean {
  try { return sessionStorage.getItem(AWAIT_PREVIEW_KEY) === '1'; }
  catch { return false; }
}

/** 手动或任务结束后：打开预览弹窗（sticky，防 StrictMode 丢） */
export function setOpenShotPromptPreview(on: boolean) {
  try {
    if (on) sessionStorage.setItem(OPEN_PREVIEW_KEY, '1');
    else sessionStorage.removeItem(OPEN_PREVIEW_KEY);
  } catch { /* */ }
  stickyOpenPreview = !!on;
  try {
    window.dispatchEvent(new CustomEvent('drama:shot-prompt-preview', { detail: { open: !!on } }));
  } catch { /* */ }
}

export function consumeOpenShotPromptPreviewSticky(): boolean {
  try {
    if (sessionStorage.getItem(OPEN_PREVIEW_KEY) === '1') {
      stickyOpenPreview = true;
      sessionStorage.removeItem(OPEN_PREVIEW_KEY);
    }
  } catch { /* */ }
  return stickyOpenPreview;
}

export function clearOpenShotPromptPreviewSticky() {
  stickyOpenPreview = false;
  try { sessionStorage.removeItem(OPEN_PREVIEW_KEY); } catch { /* */ }
}

/** 关掉「预览分镜提示词」并清 sticky。进入定妆/资产/设置时必须先调用，避免弹窗盖住定妆入口。 */
export function dismissShotPromptPreview(opts?: { clearAwait?: boolean }) {
  stickyOpenPreview = false;
  try { sessionStorage.removeItem(OPEN_PREVIEW_KEY); } catch { /* */ }
  if (opts?.clearAwait) {
    try { sessionStorage.removeItem(AWAIT_PREVIEW_KEY); } catch { /* */ }
  }
  try {
    window.dispatchEvent(new CustomEvent('drama:shot-prompt-preview', { detail: { open: false } }));
  } catch { /* */ }
}


/** AppShell 挂载时注册（同一时刻只允许一个） */
export function setPageNavigator(fn: ((k: PageKey) => void) | null) {
  navListener = fn;
}

export function setSbChrome(mode: SbChrome) {
  try {
    if (mode === 'maker') sessionStorage.setItem(SB_CHROME_KEY, 'maker');
    else sessionStorage.removeItem(SB_CHROME_KEY);
  } catch { /* private mode */ }
  try {
    window.dispatchEvent(new CustomEvent('drama:sb-chrome', { detail: mode }));
  } catch { /* SSR / tests */ }
}

export function getSbChrome(): SbChrome {
  try {
    if (sessionStorage.getItem(SB_CHROME_KEY) === 'maker') return 'maker';
  } catch { /* */ }
  try {
    const q = new URLSearchParams(window.location.search);
    if (q.get('from') === 'original') return 'maker';
  } catch { /* */ }
  return 'default';
}

/** 取出并清空 requestPage 挂起的导航选项（供 AppShell.go 消费） */
export function takePageNavOpts(): PageNavOpts | undefined {
  const o = pendingOpts;
  pendingOpts = undefined;
  return o;
}

/** 请求切换到某个页面（例如区一刚拆完镜时切到分镜工作台） */
export function requestPage(k: PageKey, opts?: PageNavOpts) {
  pendingOpts = opts;
  if (k === 'storyboard' && opts?.from === 'original') {
    setSbChrome('maker');
  }
  if (k === 'storyboard' && opts?.openImport) {
    setOpenImport(opts.openImport);
  }
  navListener?.(k);
}
