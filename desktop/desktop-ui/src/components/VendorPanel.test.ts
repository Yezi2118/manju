/* ══════════════════════════════════════════════════════════════════
   厂商面板纯逻辑单测
   ⭐ 为什么值得测：这三条逻辑各自对应一个**真实修过的 bug**：
      · resolveTier —— 存的值不在档位列表里时，界面显示档位 A、参数却按
        「不存在的档位」过滤 ⇒ 参数区整段消失（上一轮审查抓到的 🟡-1）。
      · fieldVisible —— 用「选项列表为空」判断会让数值型参数（Flux 的
        width/height）被误藏，必须看后端给的 models_with。
      · fieldOptions —— 档位专属选项要优先于通用选项。
   ══════════════════════════════════════════════════════════════════ */
import { describe, expect, it } from 'vitest';
import { fieldOptions, fieldVisible, resolveTier } from './VendorPanel';
import type { VendorField } from '../api/types';

const f = (p: Partial<VendorField>): VendorField => ({ name: 'x', label: 'X', key: 'k', ...p } as VendorField);

describe('resolveTier（档位回落）', () => {
  const models = ['A', 'B', 'C'];

  it('存的值合法时原样返回', () => {
    expect(resolveTier('B', models)).toBe('B');
  });

  it('⭐ 存的值不合法时回落到 models[0]（防参数区整段消失）', () => {
    expect(resolveTier('已下架的档位', models)).toBe('A');
    expect(resolveTier(undefined, models)).toBe('A');
    expect(resolveTier(null, models)).toBe('A');
    expect(resolveTier('', models)).toBe('A');
  });

  it('数字型存值按字符串比对（后端可能回传数字）', () => {
    expect(resolveTier(42, ['42', '43'])).toBe('42');
  });

  it('models 为空时返回空串（不抛）', () => {
    expect(resolveTier('whatever', [])).toBe('');
  });
});

describe('fieldVisible（该档位是否声明了此参数）', () => {
  it('没有 models_with 时视为顶层参数，永远可见', () => {
    expect(fieldVisible(f({ name: 'prompt', models_with: undefined }), '任意档位')).toBe(true);
    expect(fieldVisible(f({ name: 'prompt', models_with: [] }), '任意档位')).toBe(true);
  });

  it('⭐ 数值型参数（options 为空）不会被误藏 —— 关键回归点', () => {
    // Flux 的 width：options 为空，但 models_with 声明了它
    const width = f({ name: 'width', options: [], models_with: ['flux-pro'] });
    expect(fieldVisible(width, 'flux-pro')).toBe(true);
    expect(fieldVisible(width, 'flux-dev')).toBe(false);
  });

  it('只在声明的档位可见', () => {
    const aspect = f({ name: 'aspect_ratio', models_with: ['kling-v2'] });
    expect(fieldVisible(aspect, 'kling-v2')).toBe(true);
    expect(fieldVisible(aspect, 'kling-v1')).toBe(false);
  });
});

describe('fieldOptions（档位专属选项优先）', () => {
  it('有该档位的专属选项时用它', () => {
    const d = f({
      options: ['通用1', '通用2'],
      options_by_model: { 'kling-v2': ['pro', 'std'] },
    });
    expect(fieldOptions(d, 'kling-v2')).toEqual(['pro', 'std']);
  });

  it('该档位没有专属选项时回落到通用选项', () => {
    const d = f({
      options: ['通用1', '通用2'],
      options_by_model: { 'kling-v2': ['pro', 'std'] },
    });
    expect(fieldOptions(d, 'kling-v1')).toEqual(['通用1', '通用2']);
  });

  it('两者都没有时返回空数组（不返回 undefined）', () => {
    expect(fieldOptions(f({}), '任意')).toEqual([]);
  });
});
