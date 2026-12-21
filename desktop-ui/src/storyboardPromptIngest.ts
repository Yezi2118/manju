import { isScriptCollageText } from './scriptIngest';
/* ══════════════════════════════════════════════════════════════════
   画面分镜提示词导入（旁路通道）
   用户已有分镜画面提示词时：直接建板 / 替换分镜表 → 批量出图，
   不必先走 剧本→拆镜→定妆。支持 csv / tsv / txt / md / markdown 表。
   ══════════════════════════════════════════════════════════════════ */

export const STORYBOARD_PROMPT_ACCEPT =
  '.csv,.tsv,.txt,.text,.md,.markdown,text/plain,text/csv,text/tab-separated-values,text/markdown';

export type ImportedShotRow = {
  prompt: string;
  dialogue?: string;
  seconds?: number;
  camera?: string;
};

export type ParseStoryboardPromptsResult = {
  rows: ImportedShotRow[];
  format: 'csv' | 'tsv' | 'md-table' | 'lines' | 'empty';
  skipped: number;
  warnings: string[];
};

const PROMPT_KEYS = [
  '画面提示词', '提示词', '生图提示词', '画面', '描述', 'prompt', 'image_prompt', 'img_prompt',
];
const DIALOGUE_KEYS = ['台词', '对白', '字幕', '文案', 'dialogue', 'line', 'lines'];
const SEC_KEYS = ['时长', '秒数', '秒', 'duration', 'seconds', 'sec'];
const CAM_KEYS = ['运镜', '镜头运动', '镜头', 'camera', 'cam', 'move'];
const IDX_KEYS = ['镜号', '镜头号', '编号', '序号', 'shot', 'shot_no', 'id', 'no', 'index'];

function normKey(k: string): string {
  return String(k || '').trim().toLowerCase().replace(/\s+/g, '_');
}

function pickField(obj: Record<string, string>, keys: string[], loosePrompt = false): string {
  const map: Record<string, string> = {};
  for (const [k, v] of Object.entries(obj)) map[normKey(k)] = v;
  for (const want of keys) {
    const hit = map[normKey(want)];
    if (hit != null && String(hit).trim()) return String(hit).trim();
  }
  if (loosePrompt) {
    for (const [k, v] of Object.entries(map)) {
      if ((k.includes('提示') || k.includes('prompt')) && v.trim()) return v.trim();
    }
  }
  return '';
}

function toSec(v: string, fallback = 4): number {
  const n = Number(String(v || '').replace(/[^\d.]/g, ''));
  if (!Number.isFinite(n) || n <= 0) return fallback;
  return Math.min(60, Math.max(0.5, Math.round(n * 10) / 10));
}

function splitCsvLine(line: string, delim: string): string[] {
  const out: string[] = [];
  let cur = '';
  let inQ = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      if (inQ && line[i + 1] === '"') { cur += '"'; i++; }
      else inQ = !inQ;
      continue;
    }
    if (!inQ && ch === delim) { out.push(cur); cur = ''; continue; }
    cur += ch;
  }
  out.push(cur);
  return out.map((s) => s.trim());
}

function detectDelim(headerLine: string): ',' | '\t' | '|' | null {
  const t = headerLine.trim();
  if (!t) return null;
  if (t.includes('\t') && t.split('\t').length >= 2) return '\t';
  if (t.includes('|') && t.split('|').filter((x) => x.trim()).length >= 2) return '|';
  if (t.includes(',') && t.split(',').length >= 2) return ',';
  return null;
}

function looksLikeHeader(cells: string[]): boolean {
  const joined = cells.map(normKey).join(' ');
  return PROMPT_KEYS.some((k) => joined.includes(normKey(k)))
    || IDX_KEYS.some((k) => joined.includes(normKey(k)))
    || DIALOGUE_KEYS.some((k) => joined.includes(normKey(k)));
}

function rowsFromTable(lines: string[], delim: ',' | '\t' | '|'): ImportedShotRow[] {
  const nonEmpty = lines.map((l) => l.trim()).filter(Boolean)
    .filter((l) => !/^\|?\s*:?-{2,}/.test(l)); // skip md separator
  if (!nonEmpty.length) return [];
  let start = 0;
  let headers: string[] | null = null;
  let firstCells: string[];
  if (delim === '|') {
    firstCells = nonEmpty[0].replace(/^\|/, '').replace(/\|$/, '').split('|').map((s) => s.trim());
  } else {
    firstCells = splitCsvLine(nonEmpty[0], delim);
  }
  if (looksLikeHeader(firstCells)) {
    headers = firstCells;
    start = 1;
  }
  const out: ImportedShotRow[] = [];
  for (let i = start; i < nonEmpty.length; i++) {
    const raw = nonEmpty[i];
    if (delim === '|' && /^\|?\s*:?-{2,}/.test(raw)) continue;
    const cells = delim === '|'
      ? raw.replace(/^\|/, '').replace(/\|$/, '').split('|').map((s) => s.trim())
      : splitCsvLine(raw, delim);
    if (!cells.some((c) => c.trim())) continue;
    if (headers) {
      const obj: Record<string, string> = {};
      headers.forEach((h, idx) => { obj[h] = cells[idx] ?? ''; });
      const prompt = pickField(obj, PROMPT_KEYS, true);
      const dialogue = pickField(obj, DIALOGUE_KEYS);
      const camera = pickField(obj, CAM_KEYS);
      const secRaw = pickField(obj, SEC_KEYS);
      // 无提示词列时：若只有一列有效文本且无表头命中台词，则整行当提示词
      let p = prompt;
      if (!p) {
        const vals = cells.map((c) => c.trim()).filter(Boolean);
        const rest = vals.filter((v) => !/^(?:镜\s*)?\d+$/.test(v));
        if (rest.length >= 1) p = rest[0];
      }
      if (!p) continue;
      out.push({
        prompt: p,
        dialogue: dialogue || undefined,
        seconds: secRaw ? toSec(secRaw) : undefined,
        camera: camera || undefined,
      });
    } else {
      // 无表头：镜号 + 提示词，或纯提示词
      const line = cells.join(delim === '\t' ? '\t' : ',').trim();
      const parsed = parseNumberedLine(line);
      if (parsed) out.push(parsed);
    }
  }
  return out;
}

/** `1. xxx` / `镜1：xxx` / `01、xxx` */
export function parseNumberedLine(line: string): ImportedShotRow | null {
  const t = String(line || '').trim();
  if (!t) return null;
  if (/^#{1,6}\s/.test(t)) {
    // md heading: ## 镜1 标题  or ## 1. prompt
    const body = t.replace(/^#{1,6}\s+/, '').trim();
    const m = /^(?:镜\s*)?(\d+)\s*[.、|:：)）\s-]*\s*(.*)$/.exec(body);
    if (m && m[2].trim()) return { prompt: m[2].trim() };
    if (m) return null;
    return body ? { prompt: body } : null;
  }
  const m = /^(?:镜\s*)?(\d+)\s*[.、|:：)）]\s*(.+)$/.exec(t);
  if (m) return { prompt: m[2].trim() };
  // 纯提示词行（排除分隔线）
  if (/^-{3,}$/.test(t) || /^\*{3,}$/.test(t)) return null;
  return { prompt: t };
}

function parseLineBlocks(text: string): ImportedShotRow[] {
  const lines = String(text || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').split('\n');
  const out: ImportedShotRow[] = [];
  let buf: string[] = [];
  const flush = () => {
    const p = buf.join('\n').trim();
    buf = [];
    if (p) out.push({ prompt: p });
  };
  for (const raw of lines) {
    const t = raw.trimEnd();
    if (!t.trim()) {
      if (buf.length) flush();
      continue;
    }
    // 新镜号开头 → 冲刷上一镜
    if (/^(?:镜\s*)?\d+\s*[.、|:：)）]/.test(t.trim()) || /^#{1,6}\s+(?:镜\s*)?\d+/.test(t.trim())) {
      if (buf.length) flush();
      const one = parseNumberedLine(t.trim());
      if (one?.prompt) out.push(one);
      continue;
    }
    buf.push(t);
  }
  if (buf.length) flush();
  return out;
}

/** 主入口：任意文本 → 分镜提示词行 */
export function parseStoryboardPrompts(raw: string, filename?: string): ParseStoryboardPromptsResult {
  const text = String(raw || '').replace(/^\uFEFF/, '');
  const warnings: string[] = [];
  if (!text.trim()) {
    return { rows: [], format: 'empty', skipped: 0, warnings: ['内容为空'] };
  }
  const ext = String(filename || '').toLowerCase().match(/\.[^.]+$/)?.[0] || '';
  const lines = text.replace(/\r\n/g, '\n').replace(/\r/g, '\n').split('\n');
  const firstNonEmpty = lines.find((l) => l.trim()) || '';

  // markdown table
  if (firstNonEmpty.includes('|') && (ext === '.md' || ext === '.markdown' || lines.some((l) => /^\|.+\|$/.test(l.trim())))) {
    const rows = rowsFromTable(lines, '|');
    if (rows.length) return { rows, format: 'md-table', skipped: 0, warnings };
  }

  // csv / tsv by ext or delimiter
  const delim = ext === '.tsv' ? '\t' as const
    : ext === '.csv' ? ',' as const
    : detectDelim(firstNonEmpty);
  if (delim === ',' || delim === '\t') {
    const rows = rowsFromTable(lines, delim);
    if (rows.length) {
      return { rows, format: delim === '\t' ? 'tsv' : 'csv', skipped: 0, warnings };
    }
  }
  if (delim === '|' ) {
    const rows = rowsFromTable(lines, '|');
    if (rows.length) return { rows, format: 'md-table', skipped: 0, warnings };
  }

  // line / numbered
  const lineRows = parseLineBlocks(text);
  const kept = lineRows.filter((r) => r.prompt && r.prompt.trim());
  const skipped = lineRows.length - kept.length;
  if (!kept.length) warnings.push('未能解析出任何画面提示词');
  return { rows: kept, format: 'lines', skipped, warnings };
}

/** 解析结果 → 可 replaceShots / saveShots 的镜对象（前端形态） */
export function importedRowsToShots(
  rows: ImportedShotRow[],
  opts?: { defaultCamera?: string; defaultSeconds?: number; genMode?: string },
): Array<Record<string, unknown>> {
  const cam = opts?.defaultCamera || '推近';
  const sec = opts?.defaultSeconds ?? 4;
  const mode = opts?.genMode || 't2i';
  return (rows || []).map((r, i) => ({
    sid: String(i + 1),
    shot_no: String(i + 1),
    index: i + 1,
    prompt: (() => {
      const p = String(r.prompt || '').trim();
      /* 导入通道里这列本来就是提示词：只要不是剧本结构就原样保留，
         不再用「景别/角度/影调」三件套筛，否则短句会被静默清空。 */
      return p && !isScriptCollageText(p) ? p : '';
    })(),
    dialogue: String(r.dialogue || '').trim(),
    seconds: r.seconds != null ? r.seconds : sec,
    camera: (r.camera || cam).trim() || cam,
    gen_mode: mode,
    engine: '',
    ref_image: '',
    ref_scene: '',
    ref_video: '',
    status: 'empty',
    asset_status: '',
  }));
}

/** 导出权威 5 列 CSV（utf-8 BOM 友好） */
export function exportStoryboardCsv(shots: Array<{ prompt?: string; dialogue?: string; seconds?: number; camera?: string }>): string {
  const esc = (v: string) => {
    const s = String(v ?? '');
    if (/[",\n\r]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
    return s;
  };
  const lines = ['镜号,画面提示词,台词,时长,运镜'];
  shots.forEach((s, i) => {
    lines.push([
      String(i + 1),
      esc(s.prompt || ''),
      esc(s.dialogue || ''),
      String(Number(s.seconds) || 4),
      esc(s.camera || '推近'),
    ].join(','));
  });
  return `\uFEFF${lines.join('\r\n')}\r\n`;
}

export function pickStoryboardPromptFile(): Promise<{ name: string; text: string }> {
  return new Promise((resolve, reject) => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = STORYBOARD_PROMPT_ACCEPT;
    input.onchange = () => {
      const f = input.files?.[0];
      if (!f) { reject(new Error('cancelled')); return; }
      const fr = new FileReader();
      fr.onload = () => resolve({ name: f.name, text: String(fr.result || '') });
      fr.onerror = () => reject(fr.error || new Error('read failed'));
      fr.readAsText(f, 'UTF-8');
    };
    input.click();
  });
}

