import { describe, expect, it } from 'vitest';
import {
  SCRIPT_ACCEPT_EXTS,
  extOf,
  isAcceptedScriptExt,
  parseSrtToText,
  scriptLinesToShots,
  stripPunctuation,
  coerceMisplacedPromptDialogue,
  splitChunkIntoPromptAndDialogue,
} from './scriptIngest';

describe('scriptIngest parity helpers', () => {
  it('accepts the same extensions for both entry points', () => {
    for (const e of ['.srt', '.txt', '.md', '.docx', '.pdf', '.markdown', '.text']) {
      expect(isAcceptedScriptExt(e)).toBe(true);
    }
    expect(isAcceptedScriptExt('.exe')).toBe(false);
    expect(SCRIPT_ACCEPT_EXTS).toContain('.srt');
    expect(SCRIPT_ACCEPT_EXTS).toContain('.docx');
  });

  it('extOf is case-insensitive', () => {
    expect(extOf('a.SRT')).toBe('.srt');
    expect(extOf('b.Docx')).toBe('.docx');
  });

  it('parseSrtToText drops index and timecode', () => {
    const raw = `1
00:00:01,000 --> 00:00:02,000
第一句

2
00:00:03,000 --> 00:00:04,500
第二句
`;
    expect(parseSrtToText(raw)).toBe('第一句\n第二句');
  });

  it('stripPunctuation removes CJK and ASCII punctuation', () => {
    expect(stripPunctuation('你好，世界！')).toBe('你好世界');
  });

  it('scriptLinesToShots merges same-scene lines instead of 1:1', () => {
    const script = Array.from({ length: 12 }, (_, i) => `台词${i + 1}`).join(String.fromCharCode(10));
    const rows = scriptLinesToShots(script, true);
    expect(rows.length).toBeLessThan(12);
    expect(rows.length).toBeGreaterThanOrEqual(4);
    // v4: non-visual narration left empty for Doubao rewrite
    expect(rows.every((r) => !String(r.prompt || '').trim())).toBe(true);
    expect(rows.every((r) => !String(r.dialogue || '').trim())).toBe(true);
  });

  it('scriptLinesToShots respects targetShots soft cap', () => {
    const script = Array.from({ length: 40 }, (_, i) => `角：句${i + 1}`).join('\n');
    const rows = scriptLinesToShots(script, true, { targetShots: 10 });
    expect(rows.length).toBeLessThanOrEqual(12);
    expect(rows.length).toBeGreaterThanOrEqual(8);
  });

  it('autoSplit false keeps one shot', () => {
    const rows = scriptLinesToShots('a\nb\nc', false);
    expect(rows.length).toBe(1);
  });
  it('scriptLinesToShots blanks non-visual scene prose (v4 gate) and keeps dialogue', () => {
    const script = [
      '小满糖铺门半开，白气升腾。',
      '小满在柜台里摆糕点。',
      '小满：阿秋，把门口的扫帚收一下。',
    ].join('\n');
    const rows = scriptLinesToShots(script, false);
    expect(rows.length).toBe(1);
    // 无景别/角度/色调 → 不当作可生图 prompt
    expect(String(rows[0].prompt || '')).toBe('');
    expect(String(rows[0].dialogue || '')).toContain('阿秋');
  });

  it('coerceMisplacedPromptDialogue clears collage / incomplete visual dumps', () => {
    const fixed = coerceMisplacedPromptDialogue('', '日景，南城街口糖铺门半开，白气升腾。');
    expect(fixed.prompt).toBe('');
    const keep = coerceMisplacedPromptDialogue(
      '近景，平视，南城街口糖铺门半开，暖黄日光，十六七岁杏眼圆亮水红襦裙的苏小满站在柜台后双手按着糕匾尚未挪动，构图居中',
      '小满：你好',
    );
    expect(keep.prompt).toContain('近景');
    const mixed = splitChunkIntoPromptAndDialogue('近景，平视，暖黄日光，小满抬头尚未开口。\n小满：谁？');
    // 缺完整色调词库命中也可能过；至少不应含对白
    expect(mixed.dialogue).toContain('小满');
    expect(mixed.prompt).not.toContain('谁？');
  });

});
