/* ══════════════════════════════════════════════════════════════════
   设置字段与题材判定单测
   ⭐ 为什么值得测：这里全是**前后端契约**（字段名 / 语义），
      写错一处就是静默失效 —— 上一轮那个「自定义题材输入框永不出现」
      就是典型：判定值写错，界面不报错，功能直接没了。
   ══════════════════════════════════════════════════════════════════ */
import { describe, expect, it } from 'vitest';
import {
  CHECK_FIELDS, GEN_MODES, GEN_MODE_LABEL, NUMBER_FIELDS, PACE_PRESETS,
  SECRET_FIELDS, TEXT_FIELDS, genreSettingPatch, isCustomGenre, stageOfMode,
} from './fields';

describe('isCustomGenre（题材「自定义」判定）', () => {
  it('⭐ 后端真实选项值 `✎ 自定义（用下面的自定义题材）` 必须命中', () => {
    expect(isCustomGenre('✎ 自定义（用下面的自定义题材）')).toBe(true);
  });

  it('兼容历史值 `自定义`', () => {
    expect(isCustomGenre('自定义')).toBe(true);
  });

  it('空值也算自定义（还没选题材时允许直接填）', () => {
    expect(isCustomGenre('')).toBe(true);
    expect(isCustomGenre(null)).toBe(true);
    expect(isCustomGenre(undefined)).toBe(true);
  });

  it('普通题材不算自定义', () => {
    for (const g of ['都市逆袭', '都市日常', '古言宫廷', '仙侠玄幻', '赛博朋克']) {
      expect(isCustomGenre(g)).toBe(false);
    }
  });

  it('⚠️ 回归：只比 `自定义` 会漏掉真实值（这就是那个 bug）', () => {
    const realValue: string = '✎ 自定义（用下面的自定义题材）';
    // 旧写法（用 string 变量避免 TS 把它当「无意义比较」拦下）
    const oldWay = (g: string) => g === '自定义';
    expect(oldWay(realValue)).toBe(false);
    // 现写法
    expect(isCustomGenre(realValue)).toBe(true);
  });
});

describe('genreSettingPatch（题材可输入 → 映射到 genre/custom_genre）', () => {
  const presets = ['都市日常', '古言宫廷', '✎ 自定义（用下面的自定义题材）'];

  it('⭐ 选已有预设：genre 用预设，custom_genre 必须清空', () => {
    expect(genreSettingPatch('都市日常', presets, '民国谍战'))
      .toEqual({ genre: '都市日常', custom_genre: '' });
  });

  it('⭐ 手打新题材：落到 custom_genre，genre 用枚举里的自定义值', () => {
    // 关键：不能把「民国谍战」塞进 genre —— ComfyUI 枚举校验会直接失败
    expect(genreSettingPatch('民国谍战', presets, ''))
      .toEqual({ genre: '✎ 自定义（用下面的自定义题材）', custom_genre: '民国谍战' });
  });

  it('手打值必须是预设里没有的才算自定义', () => {
    expect(genreSettingPatch('都市日常', presets, '').custom_genre).toBe('');
    expect(genreSettingPatch('都市日常2', presets, '').custom_genre).toBe('都市日常2');
  });

  it('选「✎ 自定义」项本身：保留已填的自定义值', () => {
    expect(genreSettingPatch('✎ 自定义（用下面的自定义题材）', presets, '民国谍战'))
      .toEqual({ genre: '✎ 自定义（用下面的自定义题材）', custom_genre: '民国谍战' });
  });

  it('空输入：两项都清空（后端会回落默认题材）', () => {
    expect(genreSettingPatch('', presets, '旧值')).toEqual({ genre: '', custom_genre: '' });
    expect(genreSettingPatch('   ', presets, '旧值')).toEqual({ genre: '', custom_genre: '' });
  });

  it('去掉首尾空格', () => {
    expect(genreSettingPatch('  民国谍战  ', presets, '')).toEqual({
      genre: '✎ 自定义（用下面的自定义题材）', custom_genre: '民国谍战',
    });
  });

  it('预设列表里没有自定义项时，用标准常量兜底', () => {
    const p = genreSettingPatch('民国谍战', ['都市日常'], '');
    expect(p.genre).toBe('✎ 自定义（用下面的自定义题材）');
    expect(isCustomGenre(p.genre)).toBe(true);
  });

  it('⭐ 产物必须能被 isCustomGenre 识别（否则输入框不出现）', () => {
    for (const input of ['民国谍战', '赛博修仙', '随便什么']) {
      const p = genreSettingPatch(input, presets, '');
      expect(isCustomGenre(p.genre)).toBe(true);
      expect(p.custom_genre).toBe(input);
    }
  });
});

describe('字段清单契约', () => {
  it('TEXT_FIELDS 无重复', () => {
    expect(new Set(TEXT_FIELDS).size).toBe(TEXT_FIELDS.length);
  });

  it('NUMBER_FIELDS 必须是 TEXT_FIELDS 的子集（否则提交时转换不到）', () => {
    for (const k of NUMBER_FIELDS) {
      expect(TEXT_FIELDS as readonly string[]).toContain(k);
    }
  });

  it('SECRET_FIELDS 必须都在 TEXT_FIELDS 里（否则密码框渲染不到）', () => {
    for (const k of SECRET_FIELDS) {
      expect(TEXT_FIELDS as readonly string[]).toContain(k);
    }
  });

  it('开关字段不与非开关字段重名', () => {
    for (const k of CHECK_FIELDS) {
      expect(TEXT_FIELDS as readonly string[]).not.toContain(k);
    }
  });

  it('⚠️ 关键契约字段必须在清单里（漏了界面就读不到/存不了）', () => {
    for (const k of [
      'drama_name', 'genre', 'custom_genre', 'platform', 'shots', 'characters',
      'style_preset', 'style', 'root', 'size', 'voice_backend', 'voice',
    ]) {
      expect(TEXT_FIELDS as readonly string[]).toContain(k);
    }
  });

  it('⭐⭐ 出图通道必须在清单里（否则选了中转仍跑本地）', () => {
    /* 真实事故：界面切到「直连中转站」、标签也变了，但 collect() 只发
       白名单字段，`img_channel` 被当成未知字段丢掉 ⇒ 后端始终读到旧值
       local，于是**选了中转却还在跑本地 SD**（十几分钟一张）。
       这种「界面说一套、实际跑一套」比直接报错难查得多。 */
    expect(TEXT_FIELDS as readonly string[]).toContain('img_channel');
  });
});

describe('生成方式', () => {
  it('5 种生成方式都有中文标签', () => {
    expect(GEN_MODES).toHaveLength(5);
    for (const m of GEN_MODES) {
      expect(GEN_MODE_LABEL[m.v]).toBe(m.label);
    }
  });

  it('视频类走 i2v 阶段，图像类走 zone2', () => {
    expect(stageOfMode('t2v')).toBe('t2v');
    expect(stageOfMode('i2v')).toBe('i2v');
    expect(stageOfMode('t2i')).toBe('zone2');
    expect(stageOfMode('i2i')).toBe('zone2');
  });

  it('未知/空值默认 zone2', () => {
    expect(stageOfMode(undefined)).toBe('zone2');
    expect(stageOfMode('')).toBe('zone2');
  });
});

describe('节奏档', () => {
  it('3 档都是 60 秒（镜数 × 每镜秒数 ≈ 60）', () => {
    expect(PACE_PRESETS).toHaveLength(3);
    for (const p of PACE_PRESETS) {
      expect(Math.abs(p.n * p.per - 60)).toBeLessThanOrEqual(1);
    }
  });

  it('镜数递增、每镜时长递减', () => {
    const ns = PACE_PRESETS.map((p) => p.n);
    const pers = PACE_PRESETS.map((p) => p.per);
    expect([...ns]).toEqual([...ns].sort((a, b) => a - b));
    expect([...pers]).toEqual([...pers].sort((a, b) => b - a));
  });
});
