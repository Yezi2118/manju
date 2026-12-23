/* ══════════════════════════════════════════════════════════════════
   分镜画面提示词预览节点（剧本/小说 → 拆镜之后、进分镜台之前）
   · 拆镜（zone1 / 本地分组）产出提示词后，先可预览、可改
   · 认可 → 落盘并一键进入分镜工作台
   ══════════════════════════════════════════════════════════════════ */

import { coerceMisplacedPromptDialogue, isRawScriptCollagePrompt } from './scriptIngest';

export type ShotPromptPreviewRow = {
  sid: string;
  shot_no: string;
  prompt: string;
  dialogue: string;
  seconds: number;
  camera: string;
  /** 原始索引，便于写回 */
  index: number;
};


export type ShotLike = {
  sid?: string | number;
  shot_no?: string | number;
  index?: number;
  prompt?: string;
  dialogue?: string;
  seconds?: number;
  camera?: string;
  gen_mode?: string;
  status?: string;
  ref_image?: string | string[];
  ref_scene?: string;
  ref_video?: string;
};

function asStr(v: unknown): string {
  return String(v ?? '').trim();
}

export function shotsToPreviewRows(shots: ShotLike[] | null | undefined): ShotPromptPreviewRow[] {
  const list = Array.isArray(shots) ? shots : [];
  return list.map((s, i) => {
    const no = asStr(s.shot_no) || asStr(s.sid) || String(i + 1);
    const fixed = coerceMisplacedPromptDialogue(String(s.prompt ?? ''), String(s.dialogue ?? ''));
    const prompt = fixed.prompt && !isRawScriptCollagePrompt(fixed.prompt) ? fixed.prompt : '';
    return {
      sid: asStr(s.sid) || no,
      shot_no: no,
      prompt,
      dialogue: fixed.dialogue,
      seconds: Number(s.seconds) > 0 ? Number(s.seconds) : 4,
      camera: asStr(s.camera) || '推近',
      index: typeof s.index === 'number' && s.index > 0 ? s.index : i + 1,
    };
  });
}

/** 至少一镜有非空画面提示词才算可导入 */
export function previewRowsReady(rows: ShotPromptPreviewRow[] | null | undefined): boolean {
  return countFilledPrompts(rows) > 0;
}

export function countFilledPrompts(rows: ShotPromptPreviewRow[] | null | undefined): number {
  return (rows || []).filter((r) => asStr(r.prompt) && !isRawScriptCollagePrompt(r.prompt)).length;
}

export function normalizePreviewRows(rows: ShotPromptPreviewRow[]): ShotPromptPreviewRow[] {
  return (rows || []).map((r, i) => ({
    ...r,
    sid: asStr(r.sid) || String(i + 1),
    shot_no: asStr(r.shot_no) || String(i + 1),
    prompt: (() => {
      const p = String(r.prompt ?? '').trim();
      return p && !isRawScriptCollagePrompt(p) ? p : '';
    })(),
    dialogue: String(r.dialogue ?? '').trim(),
    seconds: Number(r.seconds) > 0 ? Math.min(60, Math.max(0.5, Number(r.seconds))) : 4,
    camera: asStr(r.camera) || '推近',
    index: i + 1,
  }));
}

/** 把预览行写回分镜对象（保留其它字段：ref / gen_mode / status…） */
export function applyPreviewRowsToShots(
  baseShots: ShotLike[] | null | undefined,
  rows: ShotPromptPreviewRow[],
): Array<Record<string, unknown>> {
  const base = Array.isArray(baseShots) ? baseShots : [];
  const norm = normalizePreviewRows(rows);
  if (!norm.length) return [];
  return norm.map((r, i) => {
    const prev = { ...(base[i] as object || {}) } as Record<string, unknown>;
    return {
      ...prev,
      sid: r.sid,
      shot_no: r.shot_no,
      index: r.index,
      prompt: r.prompt,
      dialogue: r.dialogue,
      seconds: r.seconds,
      camera: r.camera,
      gen_mode: (prev.gen_mode as string) || 't2i',
      status: (prev.status as string) || 'empty',
    };
  });
}

/** 预览行 → 全新建板（无 base 时，如本地草稿） */
export function previewRowsToShots(
  rows: ShotPromptPreviewRow[],
  opts?: { genMode?: string },
): Array<Record<string, unknown>> {
  const mode = opts?.genMode || 't2i';
  return normalizePreviewRows(rows).map((r) => ({
    sid: r.sid,
    shot_no: r.shot_no,
    index: r.index,
    prompt: r.prompt,
    dialogue: r.dialogue,
    seconds: r.seconds,
    camera: r.camera,
    gen_mode: mode,
    engine: '',
    ref_image: '',
    ref_scene: '',
    ref_video: '',
    status: 'empty',
    asset_status: '',
  }));
}

export type PreviewStats = {
  total: number;
  filled: number;
  empty: number;
  ready: boolean;
};

export function previewStats(rows: ShotPromptPreviewRow[] | null | undefined): PreviewStats {
  const total = (rows || []).length;
  const filled = countFilledPrompts(rows);
  return { total, filled, empty: Math.max(0, total - filled), ready: filled > 0 };
}

