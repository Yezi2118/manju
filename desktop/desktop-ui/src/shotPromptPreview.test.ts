import { describe, expect, it } from 'vitest';
import {
  applyPreviewRowsToShots,
  countFilledPrompts,
  normalizePreviewRows,
  previewRowsReady,
  previewRowsToShots,
  previewStats,
  shotsToPreviewRows,
} from './shotPromptPreview';

const GOOD =
  '近景，平视，日色沈府后院后巷豁口旁，暖黄日光，十六七岁杏眼圆亮水红襦裙的苏小满双手扶着竹匾尚未摆稳，构图居中';
const COLLAGE =
  '第14集 柳字141 日外 沈府后院 后巷 豁口△苏小满摆竹匾 柳婶:苏娘子我跟你说个事 苏小满:您说';

describe('shotPromptPreview', () => {
  it('maps shots to editable rows and blanks collage', () => {
    const rows = shotsToPreviewRows([
      { sid: '1', prompt: GOOD, dialogue: '旁白', seconds: 5, camera: '推近' },
      { shot_no: 2, prompt: COLLAGE, dialogue: '谁？' },
      { shot_no: 3, prompt: '', dialogue: '谁？' },
    ]);
    expect(rows).toHaveLength(3);
    expect(rows[0].prompt).toContain('近景');
    expect(rows[1].prompt).toBe(''); // collage wiped
    expect(rows[1].shot_no).toBe('2');
    expect(rows[1].camera).toBe('推近');
  });

  it('ready requires at least one gate-passing prompt', () => {
    expect(previewRowsReady([])).toBe(false);
    expect(previewRowsReady([{ sid: '1', shot_no: '1', prompt: '', dialogue: 'a', seconds: 4, camera: '推近', index: 1 }])).toBe(false);
    expect(previewRowsReady([{ sid: '1', shot_no: '1', prompt: COLLAGE, dialogue: '', seconds: 4, camera: '推近', index: 1 }])).toBe(false);
    expect(previewRowsReady([{ sid: '1', shot_no: '1', prompt: GOOD, dialogue: '', seconds: 4, camera: '推近', index: 1 }])).toBe(true);
    expect(countFilledPrompts([
      { sid: '1', shot_no: '1', prompt: GOOD, dialogue: '', seconds: 4, camera: '推近', index: 1 },
      { sid: '2', shot_no: '2', prompt: '  ', dialogue: '', seconds: 4, camera: '推近', index: 2 },
      { sid: '3', shot_no: '3', prompt: COLLAGE, dialogue: '', seconds: 4, camera: '推近', index: 3 },
    ])).toBe(1);
  });

  it('applies edits back onto base shots preserving refs', () => {
    const next = applyPreviewRowsToShots(
      [{ sid: '1', prompt: 'old', ref_image: 'refs/a.png', gen_mode: 'i2i', status: 'done' }],
      [{ sid: '1', shot_no: '1', prompt: GOOD, dialogue: '台词', seconds: 6, camera: '拉远', index: 1 }],
    );
    expect(next[0].prompt).toBe(GOOD);
    expect(next[0].ref_image).toBe('refs/a.png');
    expect(next[0].gen_mode).toBe('i2i');
    expect(next[0].dialogue).toBe('台词');
    expect(next[0].seconds).toBe(6);
  });

  it('builds fresh shots from preview rows (collage normalized away)', () => {
    const shots = previewRowsToShots([
      { sid: '1', shot_no: '1', prompt: GOOD, dialogue: '', seconds: 4, camera: '固定', index: 1 },
      { sid: '2', shot_no: '2', prompt: '日景', dialogue: '', seconds: 4, camera: '固定', index: 2 },
    ]);
    expect(shots[0].prompt).toBe(GOOD);
    expect(shots[1].prompt).toBe(''); // 日景 alone fails gate
    expect(shots[0].gen_mode).toBe('t2i');
    expect(shots[0].status).toBe('empty');
  });

  it('normalize trims, clamps seconds, blanks collage', () => {
    const n = normalizePreviewRows([
      { sid: '', shot_no: '', prompt: `  ${GOOD}  `, dialogue: ' y ', seconds: 999, camera: '', index: 0 },
      { sid: '', shot_no: '', prompt: '  x  ', dialogue: ' y ', seconds: 3, camera: '', index: 0 },
    ]);
    expect(n[0].prompt).toBe(GOOD);
    expect(n[0].dialogue).toBe('y');
    expect(n[0].seconds).toBe(60);
    expect(n[0].camera).toBe('推近');
    expect(n[0].shot_no).toBe('1');
    expect(n[1].prompt).toBe('');
  });

  it('previewStats summary ignores collage as filled', () => {
    const s = previewStats([
      { sid: '1', shot_no: '1', prompt: GOOD, dialogue: '', seconds: 4, camera: '推近', index: 1 },
      { sid: '2', shot_no: '2', prompt: COLLAGE, dialogue: 'b', seconds: 4, camera: '推近', index: 2 },
      { sid: '3', shot_no: '3', prompt: '', dialogue: 'b', seconds: 4, camera: '推近', index: 3 },
    ]);
    expect(s).toEqual({ total: 3, filled: 1, empty: 2, ready: true });
  });

  it('does not lift episode/scene collage from dialogue into prompt', () => {
    const rows = shotsToPreviewRows([
      { sid: '1', prompt: '', dialogue: '第17集 白天 南城街口 · 小满糖铺\n铺门半开，白气升腾。', seconds: 4, camera: '推近' },
    ]);
    expect(rows[0].prompt).toBe('');
  });
});
