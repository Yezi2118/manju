/* 剧本 → 画面提示词草稿（调用后端 /api/script/draft_prompts）v6
   v6：预览打开时若已有合格提示词（落盘或本会话缓存）不再自动重写 */
import * as api from './api';
import type { ScriptDraftPromptRow } from './api';
import type { ShotPromptPreviewRow } from './shotPromptPreview';
import { isRawScriptCollagePrompt } from './scriptIngest';

export function makePlaceholderPreviewRows(count = 6): ShotPromptPreviewRow[] {
  const n = Math.max(1, Math.min(24, Number(count) || 6));
  return Array.from({ length: n }, (_, i) => ({
    sid: String(i + 1),
    shot_no: String(i + 1),
    prompt: '',
    dialogue: '',
    seconds: 4,
    camera: '推近',
    index: i + 1,
  }));
}

/** 与 scriptIngest 共用门闸（集号/△/对白拼贴/缺景别角度色调） */
export function looksLikeRawScriptPrompt(prompt: string): boolean {
  return isRawScriptCollagePrompt(prompt);
}

function rowPrompt(r: ScriptDraftPromptRow & Record<string, unknown>): string {
  const any = r as Record<string, unknown>;
  return String(
    r.prompt
    || any.visual_prompt
    || any.visualPrompt
    || any.画面提示词
    || '',
  ).trim();
}

function rowDialogue(r: ScriptDraftPromptRow & Record<string, unknown>): string {
  const any = r as Record<string, unknown>;
  return String(
    r.dialogue
    || any.line
    || any.台词
    || any.文案
    || '',
  ).trim();
}

export function apiRowsToPreviewRows(
  rows: ScriptDraftPromptRow[] | null | undefined,
): ShotPromptPreviewRow[] {
  const list = Array.isArray(rows) ? rows : [];
  const mapped = list.map((r, i) => {
    const raw = r as ScriptDraftPromptRow & Record<string, unknown>;
    const no = String(r.shot_no || r.sid || i + 1);
    return {
      sid: String(r.sid || no),
      shot_no: no,
      prompt: rowPrompt(raw),
      dialogue: rowDialogue(raw),
      seconds: Number(r.seconds) > 0 ? Number(r.seconds) : 4,
      camera: String(r.camera || '').trim() || '推近',
      index: typeof r.index === 'number' && r.index > 0 ? r.index : i + 1,
    };
  });
  // 只接受过门闸的行；不合格丢掉（但保留合格子集，避免整批写回变空）
  return mapped.filter((r) => r.prompt && !looksLikeRawScriptPrompt(r.prompt));
}

/** 单行是否已有合格画面提示词 */
export function previewRowPromptPasses(prompt: string): boolean {
  const p = String(prompt || '').trim();
  return !!p && !looksLikeRawScriptPrompt(p);
}

/** 全部行都有合格提示词 → 打开预览时不应自动重写 */
export function previewRowsAllPass(
  rows: ShotPromptPreviewRow[] | null | undefined,
): boolean {
  const list = Array.isArray(rows) ? rows : [];
  if (!list.length) return false;
  return list.every((r) => previewRowPromptPasses(r.prompt));
}

/** 现有分镜行：空或不合格都需要豆包重写（任一失败即 true） */
export function previewRowsNeedVisualRewrite(
  rows: ShotPromptPreviewRow[] | null | undefined,
): boolean {
  const list = Array.isArray(rows) ? rows : [];
  if (!list.length) return true;
  return list.some((r) => !previewRowPromptPasses(r.prompt));
}

/** 把拼贴/空行洗成空 prompt，保留已合格行与镜数/台词，供等待豆包时展示 */
export function sanitizePreviewRowsForRewrite(
  rows: ShotPromptPreviewRow[] | null | undefined,
): ShotPromptPreviewRow[] {
  const list = Array.isArray(rows) ? rows : [];
  if (!list.length) return makePlaceholderPreviewRows(6);
  return list.map((r, i) => {
    const p = String(r.prompt || '').trim();
    const bad = !previewRowPromptPasses(p);
    return {
      ...r,
      sid: String(r.sid || i + 1),
      shot_no: String(r.shot_no || i + 1),
      prompt: bad ? '' : p,
      dialogue: String(r.dialogue || '').trim(),
      seconds: Number(r.seconds) > 0 ? Number(r.seconds) : 4,
      camera: String(r.camera || '').trim() || '推近',
      index: i + 1,
    };
  });
}

/* ── 本会话预览草稿缓存：生成成功后即使尚未点「认可」，重开也不再重写 ── */
export type PreviewDraftCacheKey = {
  dramaName?: string;
  script?: string;
  shotCount: number;
};

type PreviewDraftCacheEntry = {
  key: string;
  rows: ShotPromptPreviewRow[];
  savedAt: number;
};

let previewDraftCache: PreviewDraftCacheEntry | null = null;

function cacheKeyOf(k: PreviewDraftCacheKey): string {
  const script = String(k.script || '').trim();
  const drama = String(k.dramaName || '').trim();
  // 剧本过长时只取头尾，避免巨型 key
  const head = script.slice(0, 240);
  const tail = script.length > 240 ? script.slice(-80) : '';
  return `${drama}::${k.shotCount}::${script.length}::${head}::${tail}`;
}

export function rememberPreviewDraft(
  key: PreviewDraftCacheKey,
  rows: ShotPromptPreviewRow[] | null | undefined,
): void {
  const list = Array.isArray(rows) ? rows : [];
  if (!previewRowsAllPass(list)) return;
  previewDraftCache = {
    key: cacheKeyOf(key),
    rows: list.map((r, i) => ({
      ...r,
      sid: String(r.sid || i + 1),
      shot_no: String(r.shot_no || i + 1),
      prompt: String(r.prompt || '').trim(),
      dialogue: String(r.dialogue || '').trim(),
      seconds: Number(r.seconds) > 0 ? Number(r.seconds) : 4,
      camera: String(r.camera || '').trim() || '推近',
      index: i + 1,
    })),
    savedAt: Date.now(),
  };
}

export function recallPreviewDraft(
  key: PreviewDraftCacheKey,
): ShotPromptPreviewRow[] | null {
  if (!previewDraftCache) return null;
  if (previewDraftCache.key !== cacheKeyOf(key)) return null;
  if (!previewRowsAllPass(previewDraftCache.rows)) return null;
  return previewDraftCache.rows.map((r) => ({ ...r }));
}

export function clearPreviewDraftCache(): void {
  previewDraftCache = null;
}

export type DraftVisualResult = {
  rows: ShotPromptPreviewRow[];
  source: 'llm' | 'failed';
  note: string;
  error?: string;
};

/**
 * 只接受豆包/文本通道合格画面提示词。
 * 失败时绝不回落剧本切块/集号标题拼贴。
 */
export async function generateDraftVisualRows(
  script: string,
  opts?: { targetShots?: number; dramaName?: string; characters?: string },
): Promise<DraftVisualResult> {
  const s = String(script || '').trim();
  if (!s) {
    return { rows: [], source: 'failed', note: '没有剧本文本', error: 'empty' };
  }
  try {
    const j = await api.scriptDraftPrompts({
      script: s,
      target_shots: opts?.targetShots,
      drama_name: opts?.dramaName,
      characters: opts?.characters,
    });
    if (j?.ok && Array.isArray(j.rows) && j.rows.length) {
      const rawCount = j.rows.length;
      const rows = apiRowsToPreviewRows(j.rows);
      if (rows.length >= 1) {
        const dropped = rawCount - rows.length;
        return {
          rows,
          source: 'llm',
          note: dropped > 0
            ? `已用文本模型生成 ${rows.length} 镜合格画面提示词（另有 ${dropped} 镜未过门闸已丢弃）。`
            : `已用文本模型生成 ${rows.length} 镜合格画面提示词（景别+角度+场景+外貌+色调；动作前定格）。`,
        };
      }
      return {
        rows: [],
        source: 'failed',
        note: `文本模型返回 ${rawCount} 行均未过本地生图门闸（仍像集号/△/对白拼贴或缺景别角度色调）。未回落剧本原文。`,
        error: 'frontend_gate',
      };
    }
    const err = String(j?.desc || j?.error || '文本模型未返回合格画面提示词');
    return {
      rows: [],
      source: 'failed',
      note: `文本模型草稿不合格：${err}。未回落剧本原文。请检查豆包文本通道后重试「按剧本重生成草稿行」。`,
      error: err,
    };
  } catch (e) {
    const err = e instanceof Error ? e.message : String(e || 'network');
    return {
      rows: [],
      source: 'failed',
      note: `调用草稿接口失败（${err}）。未回落剧本原文。`,
      error: err,
    };
  }
}