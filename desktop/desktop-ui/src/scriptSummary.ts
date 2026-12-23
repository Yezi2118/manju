/* ══════════════════════════════════════════════════════════════════
   剧本摘要（导入后确认步 · 对齐小云雀「确认摘要」）
   · 本地启发式：不强制调 LLM；可编辑后写入 settings.script_summary
   · 粗估镜数按「主场景 × 镜头密度」，禁止正文行数 1:1 当镜数
   ══════════════════════════════════════════════════════════════════ */

export type ScriptSummaryDraft = {
  /** 可编辑剧名建议 */
  title: string;
  /** 可编辑摘要正文 */
  summary: string;
  /** 只读预览：前几行原文 */
  preview: string;
  chars: number;
  lines: number;
  /** 粗估镜数（主场景 × 密度，或用户目标镜数） */
  estShots: number;
  /** 识别到的主场景数 */
  mainScenes: number;
  /** 镜头密度（每主场景约几镜） */
  shotDensity: number;
  source: 'local' | 'llm';
};

/** 默认：每主场景约 3 镜（同场连续对白/动作合并） */
export const DEFAULT_SHOT_DENSITY = 3;

const SCENE_HEADER_RE =
  /^(?:场景|地点|环境|布景|场次|场景名)\s*[:：]|^(?:SCENE|INT\.|EXT\.)\b|^第?\s*\d+\s*场|^【[^】]{1,24}】/i;

/** 规范化换行并拆非空行 */
export function splitScriptLines(script: string): string[] {
  const text = String(script || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').trim();
  if (!text) return [];
  return text.split('\n').map((l) => l.trim()).filter(Boolean);
}

/** 是否像「主场景」标题行（宁缺毋滥，避免「台词」等含「台」字被误判） */
export function isSceneHeaderLine(line: string): boolean {
  const l = String(line || '').trim();
  if (!l) return false;
  if (SCENE_HEADER_RE.test(l)) return true;
  // 短地点行：无对白冒号、像场所标题（多字场所词 / 以方位或时态收尾）
  if (
    l.length <= 16
    && !/[：:]/.test(l)
    && !/^(旁白|解说|画外|字幕|台词)/.test(l)
    && (
      /(?:后巷|巷口|花轿|祠堂|厅堂|厢房|大殿|客栈|酒楼|闺房|书房|院子|庭院|街口|破庙|山洞|皇宫|卧室|厨房|战场|营地)/.test(l)
      || /(?:内|外|中|前|后|旁)$/.test(l)
      || /[·・].*(?:夜|晨|午|晚|日)/.test(l)
    )
  ) {
    return true;
  }
  return false;
}

/**
 * 统计主场景数：
 * 1) 显式场景标题优先；
 * 2) 否则按空行分段；
 * 3) 再否则按「约每 7 行一拍」推断（同场连续对白合并后的场次数）。
 */
export function countMainScenes(script: string): number {
  const text = String(script || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').trim();
  if (!text) return 0;
  const lines = splitScriptLines(text);
  if (!lines.length) return 0;

  let marked = 0;
  for (const l of lines) {
    if (isSceneHeaderLine(l)) marked += 1;
  }
  if (marked >= 1) return marked;

  const blocks = text.split(/\n\s*\n+/).map((b) => b.trim()).filter(Boolean);
  if (blocks.length >= 2) return blocks.length;

  // 纯对白/动作流：不按行当场，而按拍（约 7 行一主场景）
  return Math.max(1, Math.ceil(lines.length / 7));
}

export type ShotEstimate = {
  estShots: number;
  mainScenes: number;
  density: number;
  lines: number;
};

/**
 * 预计镜数 ≈ 主场景 × 镜头密度（软上限：约每 2.5 行最多一镜，避免回落到 1:1）
 */
export function estimateShotsFromScript(
  script: string,
  opts?: { density?: number; targetShots?: number },
): ShotEstimate {
  const lines = splitScriptLines(script);
  const densityRaw = Number(opts?.density);
  const density = Number.isFinite(densityRaw) && densityRaw > 0
    ? Math.min(6, Math.max(1.5, densityRaw))
    : DEFAULT_SHOT_DENSITY;
  const target = Number(opts?.targetShots) || 0;
  if (!lines.length) {
    return { estShots: target || 0, mainScenes: 0, density, lines: 0 };
  }

  const mainScenes = countMainScenes(script);
  if (target > 0) {
    return {
      estShots: Math.min(120, Math.max(4, Math.round(target))),
      mainScenes,
      density,
      lines: lines.length,
    };
  }

  let est = Math.round(mainScenes * density);
  // 台词很短的场不必硬凑满密度
  est = Math.min(est, lines.length);
  // 禁止接近 1 行 1 镜：至少平均约 2.5 行合 1 镜
  const mergeCap = Math.max(mainScenes, Math.ceil(lines.length / 2.5));
  est = Math.min(est, mergeCap);
  est = Math.min(120, Math.max(4, Math.max(mainScenes, est || 4)));
  return { estShots: est, mainScenes, density, lines: lines.length };
}

/**
 * 按主场景把行分组成镜：同场连续对白/动作合并进较少镜，台词挂在镜上。
 * targetTotal 可选（来自用户目标镜数）；否则用 estimate。
 */
export function groupLinesIntoSceneShots(
  script: string,
  opts?: { density?: number; targetShots?: number },
): string[] {
  const text = String(script || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').trim();
  if (!text) return [];
  const lines = splitScriptLines(text);
  if (!lines.length) return [];

  const { estShots, mainScenes, density } = estimateShotsFromScript(text, opts);
  const targetTotal = Math.max(1, Math.min(lines.length, estShots));

  type Group = { lines: string[] };
  const groups: Group[] = [];
  let cur: Group | null = null;
  const pushLine = (l: string, forceNew: boolean) => {
    if (forceNew || !cur) {
      cur = { lines: [l] };
      groups.push(cur);
    } else {
      cur.lines.push(l);
    }
  };

  const marked = lines.some(isSceneHeaderLine);
  if (marked) {
    for (const l of lines) {
      pushLine(l, isSceneHeaderLine(l));
    }
  } else {
    const blocks = text.split(/\n\s*\n+/).map((b) => b.trim()).filter(Boolean);
    if (blocks.length >= 2) {
      for (const b of blocks) {
        const bl = b.split('\n').map((x) => x.trim()).filter(Boolean);
        if (!bl.length) continue;
        groups.push({ lines: bl });
      }
    } else {
      const n = Math.max(1, mainScenes);
      const per = Math.ceil(lines.length / n);
      for (let i = 0; i < lines.length; i += per) {
        groups.push({ lines: lines.slice(i, i + per) });
      }
    }
  }

  if (!groups.length) return [text];

  const weights = groups.map((g) => Math.max(1, g.lines.length));
  const wsum = weights.reduce((a, b) => a + b, 0);
  const alloc = weights.map((w) => Math.max(1, Math.round((w / wsum) * targetTotal)));
  let sum = alloc.reduce((a, b) => a + b, 0);
  while (sum > targetTotal && alloc.some((n) => n > 1)) {
    for (let i = 0; i < alloc.length && sum > targetTotal; i++) {
      if (alloc[i] > 1) { alloc[i]--; sum--; }
    }
  }
  while (sum < targetTotal) {
    let bi = 0;
    for (let i = 1; i < weights.length; i++) if (weights[i] > weights[bi]) bi = i;
    if (alloc[bi] < groups[bi].lines.length) { alloc[bi]++; sum++; }
    else {
      let progressed = false;
      for (let i = 0; i < alloc.length; i++) {
        if (alloc[i] < groups[i].lines.length) { alloc[i]++; sum++; progressed = true; break; }
      }
      if (!progressed) break;
    }
  }

  const chunks: string[] = [];
  groups.forEach((g, gi) => {
    const nShot = Math.min(g.lines.length, Math.max(1, alloc[gi] || 1));
    const per = Math.ceil(g.lines.length / nShot);
    for (let i = 0; i < g.lines.length; i += per) {
      const part = g.lines.slice(i, i + per);
      if (part.length) chunks.push(part.join('\n'));
    }
  });

  if (chunks.length > targetTotal + Math.max(2, Math.ceil(density))) {
    const merged: string[] = [];
    const step = Math.ceil(chunks.length / targetTotal);
    for (let i = 0; i < chunks.length; i += step) {
      merged.push(chunks.slice(i, i + step).join('\n'));
    }
    return merged.length ? merged : chunks;
  }
  return chunks.length ? chunks : [text];
}

/** 从文件名 / 首行猜剧名 */
export function guessTitleFromScript(script: string, fallback = ''): string {
  const raw = String(script || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').trim();
  if (!raw) return fallback || '';
  const first = raw.split('\n').map((l) => l.trim()).find(Boolean) || '';
  if (first && first.length <= 24 && !/[。！？!?；;]$/.test(first) && !/[:：]/.test(first)) {
    return first.replace(/^[#*\-\s]+/, '').slice(0, 32);
  }
  return fallback || '';
}

/** 本地启发式摘要（不调网） */
export function buildLocalScriptSummary(
  script: string,
  opts?: { titleHint?: string; targetShots?: number; density?: number },
): ScriptSummaryDraft {
  const text = String(script || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').trim();
  const lines = splitScriptLines(text);
  const chars = text.length;
  const title = (opts?.titleHint || '').trim() || guessTitleFromScript(text) || '未命名漫剧';

  const est = estimateShotsFromScript(text, {
    targetShots: opts?.targetShots,
    density: opts?.density,
  });

  const head = lines.slice(0, 6).join('\n');
  const tailHint = lines.length > 8 ? `\n…（共 ${lines.length} 行）` : '';
  const who: string[] = [];
  for (const l of lines.slice(0, 40)) {
    const m = l.match(/^(.{1,8})[：:]/);
    if (m) {
      const n = m[1].trim();
      if (n && !who.includes(n) && !/(旁白|场景|地点|环境|道具)/.test(n)) who.push(n);
    }
    if (who.length >= 6) break;
  }

  const bits = [
    `字数约 ${chars.toLocaleString()}，正文 ${lines.length} 行，主场景约 ${est.mainScenes}，粗估 ${est.estShots} 镜（≈ 主场景×镜头密度 ${est.density}）。`,
    who.length ? `疑似出场：${who.join('、')}。` : '未从行首冒号解析到角色名（可稍后「从剧本提取」）。',
    head ? `开篇：${head.slice(0, 180)}${head.length > 180 ? '…' : ''}` : '',
  ].filter(Boolean);

  return {
    title,
    summary: bits.join('\n'),
    preview: (head + tailHint).slice(0, 800),
    chars,
    lines: lines.length,
    estShots: est.estShots,
    mainScenes: est.mainScenes,
    shotDensity: est.density,
    source: 'local',
  };
}

/** 把用户确认后的摘要规范化（去空白） */
export function normalizeConfirmedSummary(draft: Partial<ScriptSummaryDraft> | null | undefined): string {
  return String(draft?.summary || '').trim().slice(0, 4000);
}
