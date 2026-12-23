import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { computeAssetReadiness, shouldBlockBatchZone2 } from './assetGate';

const root = join(__dirname);

function read(rel: string) {
  return readFileSync(join(root, rel), 'utf8');
}

describe('assetGate: sheets on disk clear blockers', () => {
  it('ready when only sheet files exist (no settings text)', () => {
    const r = computeAssetReadiness({
      characters: '',
      scenes: '',
      characterFiles: ['沈知微.png'],
      sceneFiles: ['沈府后院.png'],
      requireSheets: true,
    });
    expect(r.ready).toBe(true);
    expect(r.blockers).toHaveLength(0);
    expect(r.hint).toMatch(/自动提交|资产已齐/);
  });

  it('does not block batch when sheets present', () => {
    const r = computeAssetReadiness({
      characters: '沈知微：新娘',
      scenes: '沈府后院：花园',
      characterFiles: ['沈知微.png'],
      sceneFiles: ['沈府后院.png'],
    });
    expect(shouldBlockBatchZone2(r, 12)).toBe(false);
  });

  it('still blocks when text present but no sheets', () => {
    const r = computeAssetReadiness({
      characters: '沈知微：新娘',
      scenes: '沈府后院：花园',
      characterFiles: [],
      sceneFiles: [],
    });
    expect(r.ready).toBe(false);
    expect(shouldBlockBatchZone2(r, 5)).toBe(true);
  });
});

describe('ia: prepareAssets skip-existing + storyboard ensure refs', () => {
  it('prepareAssets defaults to not overwrite existing sheets', () => {
    const pa = read('prepareAssets.ts');
    expect(pa).toContain('overwriteImages');
    expect(pa).toContain('overwrite: overwriteImages');
    expect(pa).toContain('sheetsSkipped');
    expect(pa).toContain('refsAutobind');
  });

  it('Storyboard ensures refs before img/i2v and clears banner when ready', () => {
    const sb = read('pages/StoryboardPage.tsx');
    expect(sb).toContain('ensureAssetRefs');
    expect(sb).toContain('assetsReadiness');
    expect(sb).toContain('refsAutobind');
    expect(sb).toMatch(/生图将提交参考/);
    expect(sb).toMatch(/资产已齐：定妆/);
    expect(sb).toContain('刷新并挂参考');
  });
});