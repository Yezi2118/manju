import { describe, expect, it } from 'vitest';
import {
  apiRowsToPreviewRows,
  clearPreviewDraftCache,
  looksLikeRawScriptPrompt,
  makePlaceholderPreviewRows,
  previewRowsAllPass,
  previewRowsNeedVisualRewrite,
  recallPreviewDraft,
  rememberPreviewDraft,
  sanitizePreviewRowsForRewrite,
} from './scriptDraftVisual';
import {
  isRawScriptCollagePrompt,
  scriptLinesToShots,
  splitChunkIntoPromptAndDialogue,
  coerceMisplacedPromptDialogue,
} from './scriptIngest';

const GOOD =
  '近景，平视，日色沈府后院后巷豁口旁，暖黄日光，十六七岁杏眼圆亮水红襦裙的苏小满双手扶着竹匾尚未摆稳，柳婶扁担刚落到地上，构图中景偏左';

const COLLAGE =
  '第14集 柳字141 日外 沈府后院 后巷 豁口△苏小满摆竹匾 柳婶挑着担子过来把担子放下 柳婶:苏娘子我跟你说个事 苏小满:您说 柳婶:你这糕卖三文卖得便宜 苏小满:便宜才好卖';

function row(prompt: string, i = 1) {
  return { sid: String(i), shot_no: String(i), prompt, dialogue: '', seconds: 4, camera: '推近', index: i };
}

describe('scriptDraftVisual v6', () => {
  it('rejects episode title / △ collage / dialogue dump / missing angle-tone', () => {
    expect(looksLikeRawScriptPrompt('第04集 二钱碎银')).toBe(true);
    expect(looksLikeRawScriptPrompt(COLLAGE)).toBe(true);
    expect(isRawScriptCollagePrompt(COLLAGE)).toBe(true);
    expect(looksLikeRawScriptPrompt('51 夜内 沈府后院\n苏小满OS这件嫁衣')).toBe(true);
    expect(looksLikeRawScriptPrompt('近景，苏小满坐在床边展开红嫁衣，油灯侧光')).toBe(true);
    expect(looksLikeRawScriptPrompt(GOOD)).toBe(false);
  });

  it('maps api rows and drops collage entirely (no fallback)', () => {
    const rows = apiRowsToPreviewRows([
      { prompt: '第04集 二钱碎银', dialogue: '' },
      { prompt: COLLAGE, dialogue: '柳婶：便宜' },
      { prompt: GOOD, dialogue: '柳婶：苏娘子', seconds: 5, camera: '推近' },
      { prompt: '', dialogue: 'x' },
    ]);
    expect(rows).toHaveLength(1);
    expect(rows[0].prompt).toContain('近景');
    expect(rows[0].prompt).not.toContain('△');
    expect(rows[0].prompt).not.toMatch(/第\d+集/);
  });

  it('returns empty when all api rows fail gate (never keep collage)', () => {
    const rows = apiRowsToPreviewRows([
      { prompt: '第04集 二钱碎银', dialogue: 'a' },
      { prompt: COLLAGE, dialogue: 'b' },
    ]);
    expect(rows).toHaveLength(0);
  });

  it('flags rewrite when any row is bad; allPass only when every row good', () => {
    const mixed = [row(GOOD, 1), row(COLLAGE, 2)];
    expect(previewRowsNeedVisualRewrite(mixed)).toBe(true);
    expect(previewRowsAllPass(mixed)).toBe(false);
    const good = [row(GOOD, 1), row(GOOD, 2)];
    expect(previewRowsNeedVisualRewrite(good)).toBe(false);
    expect(previewRowsAllPass(good)).toBe(true);
    expect(previewRowsNeedVisualRewrite([row('', 1)])).toBe(true);
    expect(previewRowsAllPass([])).toBe(false);
  });

  it('sanitize blanks collage but keeps shot count / dialogue / good prompts', () => {
    const cleaned = sanitizePreviewRowsForRewrite([
      row(COLLAGE, 1),
      { ...row(GOOD, 2), dialogue: '' },
    ]);
    cleaned[0] = { ...cleaned[0], dialogue: '柳婶：苏娘子' };
    const again = sanitizePreviewRowsForRewrite([
      { sid: '1', shot_no: '1', prompt: COLLAGE, dialogue: '柳婶：苏娘子', seconds: 4, camera: '推近', index: 1 },
      { sid: '2', shot_no: '2', prompt: GOOD, dialogue: '', seconds: 4, camera: '推近', index: 2 },
    ]);
    expect(again).toHaveLength(2);
    expect(again[0].prompt).toBe('');
    expect(again[0].dialogue).toContain('柳婶');
    expect(again[1].prompt).toContain('近景');
  });

  it('placeholder rows are never empty list', () => {
    const rows = makePlaceholderPreviewRows(6);
    expect(rows).toHaveLength(6);
    expect(rows[0].prompt).toBe('');
  });

  it('session cache: remember good rows and recall; skip rewrite path', () => {
    clearPreviewDraftCache();
    const good = [row(GOOD, 1), row(GOOD, 2)];
    const key = { dramaName: '测', script: '剧本ABC', shotCount: 2 };
    rememberPreviewDraft(key, good);
    const hit = recallPreviewDraft(key);
    expect(hit).not.toBeNull();
    expect(hit!).toHaveLength(2);
    expect(previewRowsAllPass(hit!)).toBe(true);
    // 镜数不同 → 不命中
    expect(recallPreviewDraft({ ...key, shotCount: 9 })).toBeNull();
    // 不合格不进缓存
    clearPreviewDraftCache();
    rememberPreviewDraft(key, [row(COLLAGE, 1)]);
    expect(recallPreviewDraft(key)).toBeNull();
  });
});

describe('scriptIngest v4 collage gate', () => {
  it('scriptLinesToShots leaves collage prompt empty and keeps dialogue', () => {
    const script = [
      '第14集 柳字141 日外 沈府后院 后巷 豁口',
      '△苏小满摆竹匾',
      '柳婶:苏娘子我跟你说个事',
      '苏小满:您说',
    ].join('\n');
    const rows = scriptLinesToShots(script, false);
    expect(rows).toHaveLength(1);
    expect(String(rows[0].prompt || '')).toBe('');
    expect(String(rows[0].dialogue || '')).toMatch(/柳婶|苏小满/);
  });

  it('splitChunk blanks raw scene head without shot size', () => {
    const mixed = splitChunkIntoPromptAndDialogue('日外 沈府后院\n小满摆匾。\n小满：谁？');
    expect(mixed.prompt).toBe('');
    expect(mixed.dialogue).toContain('小满');
  });

  it('coerce clears collage prompt', () => {
    const fixed = coerceMisplacedPromptDialogue(COLLAGE, '');
    expect(fixed.prompt).toBe('');
  });
});