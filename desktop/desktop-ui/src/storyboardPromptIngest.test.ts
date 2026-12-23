import { describe, it, expect } from 'vitest';
import {
  parseStoryboardPrompts,
  importedRowsToShots,
  exportStoryboardCsv,
  parseNumberedLine,
} from './storyboardPromptIngest';
import { computeAssetReadiness, shouldBlockBatchZone2, isPromptsOnlyMode } from './assetGate';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

describe('parseStoryboardPrompts', () => {
  it('parses numbered txt lines', () => {
    const raw = `1. 中景，沈知微立于红烛下\n2. 特写，泪光\n3. 后院夜色`;
    const r = parseStoryboardPrompts(raw, 'a.txt');
    expect(r.format).toBe('lines');
    expect(r.rows).toHaveLength(3);
    expect(r.rows[0].prompt).toContain('沈知微');
  });

  it('parses csv with Chinese headers', () => {
    const raw = `镜号,画面提示词,台词,时长,运镜\n1,日景庭院全景,旁白一句,5,推近\n2,特写苏小满侧脸,,4,固定`;
    const r = parseStoryboardPrompts(raw, 'board.csv');
    expect(r.format).toBe('csv');
    expect(r.rows).toHaveLength(2);
    expect(r.rows[0].dialogue).toBe('旁白一句');
    expect(r.rows[0].seconds).toBe(5);
    expect(r.rows[1].camera).toBe('固定');
  });

  it('parses markdown table', () => {
    const raw = `| 镜号 | 画面提示词 | 台词 |\n| --- | --- | --- |\n| 1 | 灶房蒸汽升腾 | 苏小满：烧火 |\n| 2 | 院门落日 | |`;
    const r = parseStoryboardPrompts(raw, 'x.md');
    expect(r.format).toBe('md-table');
    expect(r.rows).toHaveLength(2);
    expect(r.rows[0].prompt).toContain('灶房');
  });

  it('parses tsv', () => {
    const raw = `画面提示词\t台词\n红嫁衣特写\t\n庭院远景\t风声`;
    const r = parseStoryboardPrompts(raw, 'a.tsv');
    expect(r.format).toBe('tsv');
    expect(r.rows).toHaveLength(2);
  });

  it('importedRowsToShots fills t2i defaults', () => {
    const shots = importedRowsToShots([{ prompt: 'A' }, { prompt: 'B', dialogue: 'hi', seconds: 3 }]);
    expect(shots).toHaveLength(2);
    expect(shots[0].gen_mode).toBe('t2i');
    expect(shots[0].prompt).toBe('A');
    expect(shots[1].seconds).toBe(3);
  });

  it('exportStoryboardCsv roundtrips headers', () => {
    const csv = exportStoryboardCsv([{ prompt: 'p,1', dialogue: 'd', seconds: 4, camera: '推近' }]);
    expect(csv).toContain('镜号,画面提示词');
    expect(csv).toContain('"p,1"');
    const again = parseStoryboardPrompts(csv, 'out.csv');
    expect(again.rows[0].prompt).toBe('p,1');
  });

  it('parseNumberedLine supports 镜N：', () => {
    expect(parseNumberedLine('镜3：夜色庭院')?.prompt).toBe('夜色庭院');
  });
});

describe('assetGate prompts-only soft path', () => {
  it('isPromptsOnlyMode when no chars/scenes/sheets', () => {
    expect(isPromptsOnlyMode({ characters: '', scenes: '', characterFiles: [], sceneFiles: [] })).toBe(true);
    expect(isPromptsOnlyMode({ characters: '沈：人', scenes: '', characterFiles: [], sceneFiles: [] })).toBe(false);
  });

  it('ready without sheets in prompts-only', () => {
    const r = computeAssetReadiness({
      characters: '',
      scenes: '',
      characterFiles: [],
      sceneFiles: [],
      requireSheets: true,
    });
    expect(r.promptsOnly).toBe(true);
    expect(r.ready).toBe(true);
    expect(r.blockers).toHaveLength(0);
    expect(shouldBlockBatchZone2(r, 12)).toBe(false);
  });

  it('still blocks when characters text present but no sheets', () => {
    const r = computeAssetReadiness({
      characters: '沈知微：新娘',
      scenes: '后院：夜',
      characterFiles: [],
      sceneFiles: [],
      requireSheets: true,
    });
    expect(r.promptsOnly).toBe(false);
    expect(r.ready).toBe(false);
    expect(shouldBlockBatchZone2(r, 5)).toBe(true);
  });
});

describe('ia: StoryboardPage import channel', () => {
  it('wires 导入分镜 and soft prompts-only gate', () => {
    const sb = readFileSync(join(__dirname, 'pages/StoryboardPage.tsx'), 'utf8');
    expect(sb).toContain('parseStoryboardPrompts');
    expect(sb).toContain('importedRowsToShots');
    expect(sb).toContain('importStoryboardBoard');
    expect(sb).toContain('isPromptsOnlyMode');
    expect(sb).not.toMatch(/im-sb['"].*stubToast\('导入分镜'\)/);
    expect(sb).toMatch(/导入分镜/);
  });
});
