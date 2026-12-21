import { describe, it, expect } from 'vitest';
import {
  buildLocalScriptSummary,
  countMainScenes,
  estimateShotsFromScript,
  groupLinesIntoSceneShots,
  guessTitleFromScript,
  normalizeConfirmedSummary,
} from './scriptSummary';
import { computeAssetReadiness, shouldBlockBatchZone2 } from './assetGate';
import { collectAtRefs, expandAtRefs, parseNamedDescs, syncAtRefsInShots } from './assetSync';
import { parseCharacterLooks, formatCharacterWithLooks } from './scriptFormat';

describe('scriptSummary', () => {
  it('guesses short first line as title', () => {
    expect(guessTitleFromScript('旧花轿\n沈知微：……')).toBe('旧花轿');
  });

  it('builds local draft with counts', () => {
    const d = buildLocalScriptSummary('旧花轿\n沈知微：抱着包袱。\n青禾：替她拂雪。', { targetShots: 24 });
    expect(d.title).toBe('旧花轿');
    expect(d.chars).toBeGreaterThan(10);
    expect(d.estShots).toBe(24);
    expect(d.mainScenes).toBeGreaterThanOrEqual(1);
    expect(d.summary).toMatch(/字数/);
    expect(d.summary).toMatch(/主场景/);
    expect(normalizeConfirmedSummary(d).length).toBeGreaterThan(0);
  });

  it('estimates by main scenes not 1:1 lines', () => {
    const lines = Array.from({ length: 73 }, (_, i) => `角色${(i % 3) + 1}：这是第${i + 1}句对白。`);
    const script = lines.join('\n');
    const est = estimateShotsFromScript(script);
    expect(est.lines).toBe(73);
    expect(est.estShots).toBeLessThan(73);
    expect(est.estShots).toBeGreaterThanOrEqual(4);
    expect(est.estShots).toBe(Math.min(est.estShots, Math.ceil(73 / 2.5)));
    // ≈ 主场景 × 密度
    expect(est.mainScenes).toBe(Math.ceil(73 / 7));
    expect(est.estShots).toBeLessThanOrEqual(Math.round(est.mainScenes * est.density) + 1);
  });

  it('counts explicit scene headers', () => {
    const script = [
      '【后巷·夜】',
      '苏小满：雨好大。',
      '青禾：快点进轿。',
      '【花轿内】',
      '苏小满：盖头湿了。',
      '【祠堂】',
      '沈知微：迎亲的来了。',
    ].join('\n');
    expect(countMainScenes(script)).toBe(3);
    const est = estimateShotsFromScript(script);
    expect(est.mainScenes).toBe(3);
    expect(est.estShots).toBeLessThanOrEqual(12);
    expect(est.estShots).toBeGreaterThanOrEqual(3);
  });

  it('groups same-scene lines into fewer shots with dialogue kept', () => {
    const script = [
      '【后巷】',
      '甲：一',
      '乙：二',
      '甲：三',
      '乙：四',
      '【厅堂】',
      '丙：五',
      '丁：六',
    ].join('\n');
    const chunks = groupLinesIntoSceneShots(script);
    expect(chunks.length).toBeLessThan(8);
    expect(chunks.length).toBeGreaterThanOrEqual(2);
    const joined = chunks.join('\n');
    expect(joined).toContain('甲：一');
    expect(joined).toContain('丁：六');
  });
});

describe('assetGate', () => {
  it('blocks when missing sheets', () => {
    const r = computeAssetReadiness({
      characters: '沈知微：新娘',
      scenes: '后巷：雨夜',
      characterFiles: [],
      sceneFiles: [],
      requireSheets: true,
    });
    expect(r.ready).toBe(false);
    expect(r.blockers.some((b) => b.includes('定妆'))).toBe(true);
    expect(shouldBlockBatchZone2(r, 5)).toBe(true);
    expect(shouldBlockBatchZone2(r, 1)).toBe(false);
  });

  it('ready when text+sheets present', () => {
    const r = computeAssetReadiness({
      characters: '沈知微：新娘',
      scenes: '后巷：雨夜',
      characterFiles: ['沈知微.png'],
      sceneFiles: ['后巷.png'],
    });
    expect(r.ready).toBe(true);
    expect(r.blockers).toHaveLength(0);
  });
});

describe('assetSync @refs', () => {
  it('parses named descs and expands @', () => {
    const chars = parseNamedDescs('沈知微：冲喜新娘，抱小包袱\n青禾：丫鬟');
    expect(chars.map((c) => c.name)).toEqual(['沈知微', '青禾']);
    const r = expandAtRefs('画面里 @沈知微 站在门口', '沈知微：冲喜新娘，抱小包袱', '');
    expect(r.expanded).toContain('沈知微');
    expect(r.text).toContain('沈知微（');
    expect(r.text).not.toContain('@沈知微');
  });

  it('syncs shots and reports missing', () => {
    const { shots, changed, missing } = syncAtRefsInShots(
      [{ prompt: '@沈知微 回头' }, { prompt: '空镜' }, { prompt: '@路人甲 跑' }],
      '沈知微：新娘',
      '',
    );
    expect(changed).toBe(1);
    expect(shots[0].prompt).toContain('沈知微（');
    expect(missing).toContain('路人甲');
    expect(collectAtRefs('@A @B @A')).toEqual(['A', 'B']);
  });
});

describe('character looks (multi-era)', () => {
  it('parses look sublines', () => {
    const raw = '沈知微：冲喜新娘\n·出嫁：红嫁衣盖头\n·逃亡：青布斗篷\n青禾：丫鬟';
    const list = parseCharacterLooks(raw);
    expect(list).toHaveLength(2);
    expect(list[0].name).toBe('沈知微');
    expect(list[0].looks).toHaveLength(2);
    expect(list[0].looks[0].era).toBe('出嫁');
    const round = formatCharacterWithLooks(list);
    expect(round).toContain('沈知微：');
    expect(round).toContain('青禾：');
  });
});
