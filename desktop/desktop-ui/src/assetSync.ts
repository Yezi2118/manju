/* ══════════════════════════════════════════════════════════════════
   @引用 / 全剧同步（MVP）
   · 分镜提示词里写 @角色名 / @场景名；改全局设定后一键展开/刷新
   · 不做画布级实时绑定；最小可用：展开描述片段进 prompt
   ══════════════════════════════════════════════════════════════════ */

export type NamedDesc = { name: string; desc: string };

const AT_REF = /@([^\s@，,。.!！？?；;：:]{1,16})/g;

/** 解析「名字：描述」主行（跳过 ·妆造 子行） */
export function parseNamedDescs(text: string): NamedDesc[] {
  const out: NamedDesc[] = [];
  for (const raw of String(text || '').split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    if (/^[·•]\s*/.test(line) || /^\s*[-*]\s*\S+[:：]/.test(line)) continue;
    const m = line.match(/^([^：:]{1,16})\s*[：:]\s*(.+)$/);
    if (!m) continue;
    const name = m[1].trim();
    const desc = m[2].trim();
    if (!name || !desc) continue;
    out.push({ name, desc });
  }
  return out;
}

export function collectAtRefs(prompt: string): string[] {
  const names: string[] = [];
  const s = String(prompt || '');
  AT_REF.lastIndex = 0;
  let m: RegExpExecArray | null;
  while ((m = AT_REF.exec(s))) {
    const n = m[1].trim();
    if (n && !names.includes(n)) names.push(n);
  }
  return names;
}

function mapByName(list: NamedDesc[]): Map<string, string> {
  const map = new Map<string, string>();
  for (const it of list) map.set(it.name, it.desc);
  return map;
}

/**
 * 展开 @Name → Name（描述节选）
 * 已是「Name（…）」形态的不重复叠；找不到设定则保留 @Name
 */
export function expandAtRefs(
  prompt: string,
  charactersText: string,
  scenesText: string,
  opts?: { maxDesc?: number },
): { text: string; expanded: string[]; missing: string[] } {
  const maxDesc = opts?.maxDesc ?? 120;
  const cmap = mapByName(parseNamedDescs(charactersText));
  const smap = mapByName(parseNamedDescs(scenesText));
  const expanded: string[] = [];
  const missing: string[] = [];

  const text = String(prompt || '').replace(AT_REF, (_all, name: string) => {
    const n = String(name || '').trim();
    const desc = cmap.get(n) || smap.get(n);
    if (!desc) {
      if (n && !missing.includes(n)) missing.push(n);
      return `@${n}`;
    }
    if (!expanded.includes(n)) expanded.push(n);
    const snip = desc.length > maxDesc ? desc.slice(0, maxDesc) + '…' : desc;
    return `${n}（${snip}）`;
  });

  return { text, expanded, missing };
}

export type ShotLike = { prompt?: string };

/** 对分镜列表同步 @引用；返回新数组与变更数 */
export function syncAtRefsInShots<T extends ShotLike>(
  shots: T[],
  charactersText: string,
  scenesText: string,
): { shots: T[]; changed: number; expandedTotal: number; missing: string[] } {
  let changed = 0;
  let expandedTotal = 0;
  const missingAll: string[] = [];
  const next = shots.map((s) => {
    const prev = String(s.prompt || '');
    if (!prev.includes('@')) return s;
    const r = expandAtRefs(prev, charactersText, scenesText);
    expandedTotal += r.expanded.length;
    for (const m of r.missing) if (!missingAll.includes(m)) missingAll.push(m);
    if (r.text !== prev) {
      changed += 1;
      return { ...s, prompt: r.text };
    }
    return s;
  });
  return { shots: next, changed, expandedTotal, missing: missingAll };
}
