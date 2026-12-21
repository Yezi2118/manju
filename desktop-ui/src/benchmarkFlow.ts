/* 对标小云雀/即梦：镜级妆造选用 + 资产影响面 + 镜间首尾帧视频附加词 */
import { parseCharacterLooks, type CharacterWithLooks } from './scriptFormat';

export type LookOption = { era: string; desc: string; character: string };

export function listLookOptions(charactersText: string, people?: string[]): LookOption[] {
  const chars = parseCharacterLooks(charactersText);
  const names = (people || []).map(String).filter(Boolean);
  const ordered: CharacterWithLooks[] = [];
  if (names.length) {
    const by = new Map(chars.map((c) => [c.name, c]));
    for (const n of names) {
      const c = by.get(n);
      if (c) ordered.push(c);
    }
  }
  if (!ordered.length) ordered.push(...chars);
  const out: LookOption[] = [];
  for (const c of ordered) {
    for (const lk of c.looks || []) {
      if (!lk?.era) continue;
      out.push({ era: lk.era, desc: lk.desc || '', character: c.name });
    }
  }
  return out;
}

export function resolveLookDesc(
  charactersText: string,
  people: string[] | undefined,
  lookEra: string,
): string {
  const era = String(lookEra || '').trim();
  if (!era) return '';
  const opts = listLookOptions(charactersText, people);
  const hit = opts.find((o) => o.era === era);
  return hit?.desc || '';
}

export function injectLookIntoPrompt(prompt: string, lookDesc: string, era = ''): string {
  const p = String(prompt || '').trim();
  const d = String(lookDesc || '').trim();
  if (!d) return p;
  const key = d.slice(0, 24);
  if (key && p.includes(key)) return p;
  const tag = era ? `【妆造·${era}】` : '【妆造】';
  if (p.includes('【妆造')) {
    return p.replace(/【妆造[^】]*】[^【]*/, `${tag}${d}。`);
  }
  if (!p) return `${tag}${d}。`;
  return `${p.replace(/[。.;；]+$/, '')}。${tag}${d}。`;
}

export function applyLooksToShots<T extends { prompt?: string; people?: string[]; look_era?: string }>(
  shots: T[],
  charactersText: string,
): { shots: T[]; changed: number } {
  let changed = 0;
  const next = shots.map((s) => {
    const era = String(s.look_era || '').trim();
    if (!era) return s;
    const desc = resolveLookDesc(charactersText, s.people, era);
    if (!desc) return s;
    const prompt = injectLookIntoPrompt(String(s.prompt || ''), desc, era);
    if (prompt === String(s.prompt || '')) return s;
    changed += 1;
    return { ...s, prompt };
  });
  return { shots: next, changed };
}

export type ImpactShot = {
  prompt?: string;
  people?: string[];
  scene?: string;
  ref_scene?: string;
};

export function computeAssetImpact(
  charactersText: string,
  scenesText: string,
  shots: ImpactShot[],
): { count: number; shots: number[]; reasons: Record<string, string[]> } {
  const charNames = new Set(parseCharacterLooks(charactersText).map((c) => c.name));
  const sceneNames = new Set<string>();
  for (const raw of String(scenesText || '').split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('#') || /^[·•\-]\s*/.test(line)) continue;
    const m = line.match(/^([^：:]{1,16})\s*[：:]\s*(.+)$/);
    if (m) sceneNames.add(m[1].trim());
  }
  const impacted: number[] = [];
  const reasons: Record<string, string[]> = {};
  shots.forEach((s, idx) => {
    const hit: string[] = [];
    const people = (s.people || []).map(String);
    for (const n of people) {
      if (charNames.has(n)) hit.push(`角色:${n}`);
    }
    const prompt = String(s.prompt || '');
    for (const n of charNames) {
      if (n && (prompt.includes(`@${n}`) || prompt.includes(n))) {
        const lab = `角色:${n}`;
        if (!hit.includes(lab)) hit.push(lab);
      }
    }
    const scene = String(s.scene || s.ref_scene || '').trim();
    for (const n of sceneNames) {
      if (!n) continue;
      if (n === scene || prompt.includes(`@${n}`) || prompt.includes(n)) {
        const lab = `场景:${n}`;
        if (!hit.includes(lab)) hit.push(lab);
      }
    }
    if (hit.length) {
      impacted.push(idx + 1);
      reasons[String(idx + 1)] = hit.slice(0, 6);
    }
  });
  return { count: impacted.length, shots: impacted, reasons };
}

/** 可灵风格：视频提示词只写动作过渡 */
export function buildI2vMotionAddon(prevPrompt: string, curPrompt = ''): string {
  const prev = String(prevPrompt || '').replace(/\s+/g, ' ').trim();
  const cur = String(curPrompt || '').replace(/\s+/g, ' ').trim();
  const bits = ['保持角色与场景一致，承接上一镜尾态自然过渡'];
  if (prev) bits.push(`上一镜尾态参考：${prev.length > 60 ? `${prev.slice(0, 60)}…` : prev}`);
  if (cur) bits.push(`本镜动作目标：${cur.length > 60 ? `${cur.slice(0, 60)}…` : cur}`);
  return bits.join('；');
}

export function withContinuityMotionPrompt(
  prompt: string,
  prevPrompt: string,
  enabled: boolean,
): string {
  if (!enabled) return String(prompt || '');
  const addon = buildI2vMotionAddon(prevPrompt, prompt);
  const p = String(prompt || '').trim();
  if (!p) return addon;
  if (p.includes('承接上一镜尾态')) return p;
  return `${p}。${addon}`;
}
