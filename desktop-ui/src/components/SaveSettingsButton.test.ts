import { describe, expect, it } from 'vitest';
import { fingerprint } from './SaveSettingsButton';

/* ══════════════════════════════════════════════════════════════════
   SaveSettingsButton 的核心是「指纹比较」——判断界面上这组字段
   相对上次手动保存是否变了。这里单独测算法，不挂 DOM。
   ⭐ 为什么值得测：写错就会表现为「按钮一直显示保存 ●」或
      「明明改了却显示已保存」，用户会以为保存坏了。
   ⚠️ 不能用「界面值 vs 后端值」判断：自动保存会在 600ms 后把后端
      刷成界面值，导致「未保存」永远为 false（实测踩过）。
   ══════════════════════════════════════════════════════════════════ */

const FIELDS = ['img_api_base', 'img_api_key', 'img_api_model'] as const;

describe('settings fingerprint', () => {
  it('字段值不变 → 指纹相同（不算未保存）', () => {
    const a = { img_api_base: 'https://x/v1', img_api_key: 'sk-1', img_api_model: 'm' };
    const b = { ...a };
    expect(fingerprint(a, FIELDS)).toBe(fingerprint(b, FIELDS));
  });

  it('任一字段变化 → 指纹不同（显示未保存）', () => {
    const a = { img_api_base: 'https://x/v1', img_api_key: 'sk-1', img_api_model: 'm' };
    expect(fingerprint(a, FIELDS)).not.toBe(
      fingerprint({ ...a, img_api_key: 'sk-2' }, FIELDS));
  });

  it('清空字段也算变化（不能因为空值被忽略）', () => {
    const a = { img_api_base: 'https://x/v1', img_api_key: 'sk-1', img_api_model: 'm' };
    const cleared = { ...a, img_api_key: '' };
    expect(fingerprint(a, FIELDS)).not.toBe(fingerprint(cleared, FIELDS));
  });

  it('undefined 与 null 视为同一状态（首屏未加载完不误报）', () => {
    const a = { img_api_base: undefined, img_api_key: null };
    const b = { img_api_base: null, img_api_key: undefined };
    expect(fingerprint(a, FIELDS)).toBe(fingerprint(b, FIELDS));
  });

  it('不相关字段变化不影响指纹（改别的页不该点亮保存）', () => {
    const a = { ...{ img_api_base: 'x', img_api_key: 'y', img_api_model: 'z' }, drama_name: 'A' };
    const b = { ...a, drama_name: 'B' };
    expect(fingerprint(a, FIELDS)).toBe(fingerprint(b, FIELDS));
  });

  it('字段顺序固定 → 值相同但键顺序不同的对象指纹一致', () => {
    const a = { img_api_model: 'm', img_api_base: 'b', img_api_key: 'k' };
    const b = { img_api_base: 'b', img_api_key: 'k', img_api_model: 'm' };
    expect(fingerprint(a, FIELDS)).toBe(fingerprint(b, FIELDS));
  });
});
