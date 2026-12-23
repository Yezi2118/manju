/* ══════════════════════════════════════════════════════════════════
   分镜 @角色 / @场景 自动写入 + 出图前展开
   - inject：把设定/people/撞名写成 @Name（保留 @，供资产绑定）
   - expand：出图前把 @Name 展开成「Name（描述节选）」
   ══════════════════════════════════════════════════════════════════ */
import {
  collectAtRefs,
  expandAtRefs,
  parseNamedDescs,
  type NamedDesc,
  type ShotLike,
} from './assetSync';

export type ShotAtBindable = ShotLike & {
  people?: string[] | string | null;
  scene?: string | null;
  dialogue?: string | null;
};

function asPeople(v: unknown): string[] {
  if (Array.isArray(v)) return v.map((x) => String(x || '').trim()).filter(Boolean);
  const s = String(v || '').trim();
  if (!s) return [];
  return s.split(/[,，、|/]+/).map((x) => x.trim()).filter(Boolean);
}

function namesFromText(text: string): string[] {
  return parseNamedDescs(text).map((x) => x.name);
}

/** 在正文中按较长名字优先撞名，避免短名误伤 */
function hitNames(haystack: string, names: string[]): string[] {
  const h = String(haystack || '');
  if (!h || !names.length) return [];
  const sorted = [...names].sort((a, b) => b.length - a.length);
  const hit: string[] = [];
  for (const n of sorted) {
    if (!n || n.length < 2) continue;
    if (h.includes(n) && !hit.includes(n)) hit.push(n);
  }
  return hit;
}

function alreadyHasRef(prompt: string, name: string): boolean {
  const p = String(prompt || '');
  if (!name) return true;
  if (p.includes(`@${name}`)) return true;
  // 已展开形态 Name（…）
  if (new RegExp(`${escapeReg(name)}（`).test(p)) return true;
  if (new RegExp(`${escapeReg(name)}\\(`).test(p)) return true;
  return false;
}

function escapeReg(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/**
 * 为单镜补齐 @角色/@场景：
 * 优先 people / scene meta，其次提示词+对白撞名。
 */
export function injectAtRefsForShot(
  shot: ShotAtBindable,
  charactersText: string,
  scenesText: string,
): { prompt: string; added: string[] } {
  const charNames = namesFromText(charactersText);
  const sceneNames = namesFromText(scenesText);
  const prompt0 = String(shot.prompt || '');
  const dialogue = String(shot.dialogue || '');
  const hay = `${prompt0}\n${dialogue}`;

  const people = asPeople(shot.people);
  const sceneMeta = String(shot.scene || '').trim();

  const roles = [
    ...people.filter((n) => charNames.includes(n)),
    ...hitNames(hay, charNames),
  ].filter((n, i, arr) => n && arr.indexOf(n) === i);

  const scenes = [
    ...(sceneMeta && sceneNames.includes(sceneMeta) ? [sceneMeta] : []),
    ...hitNames(hay, sceneNames),
  ].filter((n, i, arr) => n && arr.indexOf(n) === i);

  const added: string[] = [];
  const tokens: string[] = [];
  for (const n of [...roles, ...scenes]) {
    if (alreadyHasRef(prompt0, n)) continue;
    tokens.push(`@${n}`);
    added.push(n);
  }
  if (!tokens.length) return { prompt: prompt0, added: [] };
  const prompt = `${tokens.join(' ')} ${prompt0}`.trim();
  return { prompt, added };
}

export function injectAtRefsInShots<T extends ShotAtBindable>(
  shots: T[],
  charactersText: string,
  scenesText: string,
): { shots: T[]; changed: number; addedTotal: number } {
  let changed = 0;
  let addedTotal = 0;
  const next = shots.map((s) => {
    const r = injectAtRefsForShot(s, charactersText, scenesText);
    addedTotal += r.added.length;
    if (r.prompt !== String(s.prompt || '')) {
      changed += 1;
      return { ...s, prompt: r.prompt };
    }
    return s;
  });
  return { shots: next, changed, addedTotal };
}

/** 出图前：若有 @ 则展开描述；返回新分镜与变更数 */
export function expandAtRefsForGeneration<T extends ShotLike>(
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

export function listDeclaredNames(charactersText: string, scenesText: string): {
  characters: NamedDesc[];
  scenes: NamedDesc[];
} {
  return {
    characters: parseNamedDescs(charactersText),
    scenes: parseNamedDescs(scenesText),
  };
}

export { collectAtRefs };
