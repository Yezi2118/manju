import { describe, expect, it } from 'vitest';
import {
  applyLooksToShots,
  buildI2vMotionAddon,
  computeAssetImpact,
  injectLookIntoPrompt,
  listLookOptions,
  resolveLookDesc,
  withContinuityMotionPrompt,
} from './benchmarkFlow';

const CHARS = `苏小满：长发少女
·出嫁：红嫁衣金钗绣鞋
·逃亡：灰斗篷布鞋
沈宴：冷峻公子
·朝堂：玄色官服`;

describe('benchmarkFlow looks', () => {
  it('lists look options for people', () => {
    const opts = listLookOptions(CHARS, ['苏小满']);
    expect(opts.map((o) => o.era)).toEqual(['出嫁', '逃亡']);
  });

  it('resolves look desc', () => {
    expect(resolveLookDesc(CHARS, ['苏小满'], '出嫁')).toContain('红嫁衣');
  });

  it('injects look idempotently', () => {
    const once = injectLookIntoPrompt('灶房对峙', '红嫁衣金钗绣鞋', '出嫁');
    expect(once).toContain('【妆造·出嫁】');
    const twice = injectLookIntoPrompt(once, '红嫁衣金钗绣鞋', '出嫁');
    expect(twice).toBe(once);
  });

  it('applies looks to shots', () => {
    const { shots, changed } = applyLooksToShots(
      [{ prompt: '对峙', people: ['苏小满'], look_era: '出嫁' }],
      CHARS,
    );
    expect(changed).toBe(1);
    expect(shots[0].prompt).toContain('红嫁衣');
  });
});

describe('benchmarkFlow impact + continuity', () => {
  it('computes asset impact', () => {
    const r = computeAssetImpact(
      CHARS,
      '灶房：锅灶青砖',
      [{ prompt: '@苏小满 在灶房', people: ['苏小满'] }],
    );
    expect(r.count).toBe(1);
    expect(r.shots).toEqual([1]);
  });

  it('builds i2v motion addon', () => {
    const a = buildI2vMotionAddon('上一镜关门', '本镜转身');
    expect(a).toContain('承接上一镜尾态');
    expect(withContinuityMotionPrompt('本镜转身', '上一镜关门', true)).toContain('承接上一镜尾态');
    expect(withContinuityMotionPrompt('x', 'y', false)).toBe('x');
  });
});
