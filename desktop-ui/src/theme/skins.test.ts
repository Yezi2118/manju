/* ══════════════════════════════════════════════════════════════════
   皮肤系统单测
   ⭐ 为什么值得测：皮肤是**首帧防白闪**的关键路径（index.html 内联脚本 +
      applySkin 两处必须一致），而且「深色必须走 theme-mode='dark'」
      这条约束踩过坑（自己涂黑会白底白字）。
   ══════════════════════════════════════════════════════════════════ */
import { beforeEach, describe, expect, it } from 'vitest';
import {
  SKINS, SKIN_LABEL, SKIN_SWATCH, applySkin, isDarkSkin, readStoredSkin, skinFromUrl,
} from './skins';

/** 把 location.search 换成指定值（jsdom 下可直接 replaceState） */
function setSearch(q: string) {
  window.history.replaceState(null, '', q ? `/?${q}` : '/');
}

describe('皮肤常量', () => {
  it('4 套皮肤都有标签与色卡（漏一个界面会显示 undefined）', () => {
    expect(SKINS).toHaveLength(4);
    for (const s of SKINS) {
      expect(SKIN_LABEL[s]).toBeTruthy();
      expect(SKIN_SWATCH[s]).toHaveLength(3);
    }
  });

  it('只有 dark 是深色模式', () => {
    expect(isDarkSkin('dark')).toBe(true);
    for (const s of ['light', 'sepia', 'celadon'] as const) {
      expect(isDarkSkin(s)).toBe(false);
    }
  });
});

describe('skinFromUrl', () => {
  beforeEach(() => setSearch(''));

  it('识别 ?skin=dark', () => {
    setSearch('skin=dark');
    expect(skinFromUrl()).toBe('dark');
  });

  it('大小写不敏感', () => {
    setSearch('skin=SePiA');
    expect(skinFromUrl()).toBe('sepia');
  });

  it('非法值返回 null（不能返回一个不存在的皮肤名）', () => {
    setSearch('skin=rainbow');
    expect(skinFromUrl()).toBeNull();
  });

  it('没有参数返回 null', () => {
    expect(skinFromUrl()).toBeNull();
  });
});

describe('readStoredSkin', () => {
  beforeEach(() => {
    localStorage.clear();
    setSearch('');
  });

  it('无任何存储时默认 light', () => {
    expect(readStoredSkin()).toBe('light');
  });

  it('读 localStorage', () => {
    localStorage.setItem('drama.skin', 'celadon');
    expect(readStoredSkin()).toBe('celadon');
  });

  it('⭐ URL 参数优先于 localStorage（?skin= 是临时预览）', () => {
    localStorage.setItem('drama.skin', 'celadon');
    setSearch('skin=dark');
    expect(readStoredSkin()).toBe('dark');
  });

  it('localStorage 里是脏数据时降级为 light', () => {
    localStorage.setItem('drama.skin', 'nonsense');
    expect(readStoredSkin()).toBe('light');
  });
});

describe('applySkin', () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.removeAttribute('data-skin');
    document.documentElement.removeAttribute('theme-mode');
    document.body.removeAttribute('theme-mode');
  });

  it('同时写 html 与 body 的 theme-mode（防首帧白闪）', () => {
    applySkin('dark');
    expect(document.documentElement.getAttribute('data-skin')).toBe('dark');
    expect(document.documentElement.getAttribute('theme-mode')).toBe('dark');
    expect(document.body.getAttribute('theme-mode')).toBe('dark');
  });

  it('sepia / celadon 走 light 模式', () => {
    applySkin('sepia');
    expect(document.documentElement.getAttribute('theme-mode')).toBe('light');
  });

  it('默认落盘', () => {
    applySkin('dark');
    expect(localStorage.getItem('drama.skin')).toBe('dark');
  });

  it('persist=false 时不落盘（首帧对齐用）', () => {
    applySkin('dark', false);
    expect(localStorage.getItem('drama.skin')).toBeNull();
  });
});
