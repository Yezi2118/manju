import { describe, it, expect } from 'vitest';
import { injectAtRefsForShot, injectAtRefsInShots, expandAtRefsForGeneration } from './shotAtBind';
import { buildContinuityHints } from './continuity';
import { sizeToImgAspect, PIPELINE_STEPS, pipelineCompactLabel } from './pipelineFlow';

describe('pipelineFlow', () => {
  it('maps size to img aspect', () => {
    expect(sizeToImgAspect('竖屏 1080x1920')).toBe('9:16');
    expect(sizeToImgAspect('横屏 1920x1080')).toBe('16:9');
    expect(sizeToImgAspect('方屏 1080x1080')).toBe('1:1');
    expect(sizeToImgAspect('')).toBe('');
  });

  it('has xiaoyunque-ordered steps', () => {
    expect(PIPELINE_STEPS.map((s) => s.id)).toEqual([
      'script', 'summary', 'project', 'characters', 'scenes', 'prompt_preview', 'storyboard', 'generate', 'export',
    ]);
    expect(pipelineCompactLabel('scenes')).toContain('定妆');
  });
});

describe('shotAtBind', () => {
  const chars = '沈知微：冲喜的新娘\n青禾：贴身丫鬟';
  const scenes = '沈府后巷小门：雨夜青石巷';

  it('injects @ from people and name hits', () => {
    const r = injectAtRefsForShot(
      { prompt: '沈知微推开沈府后巷小门，青禾跟在身后', people: ['沈知微'] },
      chars,
      scenes,
    );
    expect(r.added).toContain('沈知微');
    expect(r.prompt.startsWith('@')).toBe(true);
    expect(r.prompt).toContain('@沈知微');
    expect(r.prompt).toContain('@沈府后巷小门');
  });

  it('does not duplicate existing @', () => {
    const r = injectAtRefsForShot(
      { prompt: '@沈知微 站在门前' },
      chars,
      scenes,
    );
    expect(r.added.includes('沈知微')).toBe(false);
  });

  it('expands @ before generation', () => {
    const { shots, changed } = expandAtRefsForGeneration(
      [{ prompt: '@沈知微 推门' }],
      chars,
      scenes,
    );
    expect(changed).toBe(1);
    expect(shots[0].prompt).toContain('沈知微（');
    expect(shots[0].prompt).not.toContain('@沈知微');
  });

  it('batch inject counts changed shots', () => {
    const { changed, addedTotal } = injectAtRefsInShots(
      [
        { prompt: '沈知微抬头' },
        { prompt: '空镜雨巷', scene: '沈府后巷小门' },
      ],
      chars,
      scenes,
    );
    expect(changed).toBeGreaterThanOrEqual(1);
    expect(addedTotal).toBeGreaterThanOrEqual(1);
  });
});

describe('continuity', () => {
  it('builds first/last frame notes', () => {
    const hints = buildContinuityHints([
      { prompt: '开场推门', dialogue: '谁？', shot_no: '1' },
      { prompt: '对峙', dialogue: '是我', camera: '近景', shot_no: '2' },
    ]);
    expect(hints).toHaveLength(2);
    expect(hints[0].firstFrame).toMatch(/开场/);
    expect(hints[1].firstFrame).toMatch(/承接/);
    expect(hints[0].lastFrame).toMatch(/留给下镜|收束/);
    expect(hints[1].lastFrame).toMatch(/收束/);
  });
});
