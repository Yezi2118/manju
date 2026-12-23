/* ══════════════════════════════════════════════════════════════════
   皮肤系统 —— 4 套皮肤全部通过 **Semi Design Token 覆盖** 实现。
   ⚠️ 硬性约束：本项目**禁止硬编码颜色**。所有颜色都写成
      `var(--semi-color-*)`，皮肤 = 一组 token 覆盖。
      原因（现有代码的教训）：写死颜色在深色皮肤下会白底白字。
   ──────────────────────────────────────────────────────────────────
   落地方式：
     · 浅色  → Semi 默认 light token，零覆盖
     · 深色  → `body[theme-mode='dark']`，用 Semi 官方 dark token
     · 护眼米黄 / 青瓷 → 仍是 light 模式，只覆盖 bg / text / border / primary
   ⚠️ 深色必须走 `theme-mode='dark'` 而不是「自己把 bg 涂黑」——
      Semi 的组件（表格斑马纹、抽屉遮罩、Tag 底色…）都读这一套 token，
      自己涂只会涂到一半，出现「白底白字」。
   ══════════════════════════════════════════════════════════════════ */

export const SKINS = ['light', 'dark', 'sepia', 'celadon'] as const;
export type SkinName = (typeof SKINS)[number];

export const SKIN_LABEL: Record<SkinName, string> = {
  light: '浅色',
  dark: '深色',
  sepia: '护眼米黄',
  celadon: '青瓷',
};

export const SKIN_DESC: Record<SkinName, string> = {
  light: '默认，白天使用',
  dark: '夜间，或嫌白底刺眼',
  sepia: '长时间读 / 改剧本',
  celadon: '浅底 + 青绿主色',
};

/** 每套皮肤用于色卡预览的 swatch（不是实际颜色源，只是给用户看的示意） */
export const SKIN_SWATCH: Record<SkinName, string[]> = {
  light: ['#ffffff', '#f6f7f9', '#0064fa'],
  dark: ['#1c1f23', '#16181c', '#3c7eff'],
  sepia: ['#fbf6ea', '#f3ecda', '#a9743a'],
  celadon: ['#f4f8f6', '#e6f0eb', '#2f7d6b'],
};

const SKIN_KEY = 'drama.skin';

/** ?skin=dark —— 临时预览，不写入 localStorage */
export function skinFromUrl(): SkinName | null {
  const m = /[?&]skin=([a-zA-Z]+)/.exec(location.search);
  const s = m && (m[1].toLowerCase() as SkinName);
  return s && (SKINS as readonly string[]).includes(s) ? s : null;
}

export function readStoredSkin(): SkinName {
  const fromUrl = skinFromUrl();
  if (fromUrl) return fromUrl;
  try {
    const s = localStorage.getItem(SKIN_KEY) as SkinName | null;
    if (s && (SKINS as readonly string[]).includes(s)) return s;
  } catch { /* 忽略 */ }
  return 'light';
}

/** 深色皮肤 = 用 Semi 官方 dark token；其余三套都是 light 模式。 */
export const isDarkSkin = (s: SkinName) => s === 'dark';

/** 把皮肤写到 <html data-skin> + <body/html theme-mode>，并落盘。
 *  ⚠️ 切换只改几个属性 —— 不重建 DOM、不重排，所以是瞬间的。
 *  ⚠️ theme-mode 同时挂 <html> 与 <body>：Semi 官方读 body，但首帧内联脚本
 *     在 <head> 里跑时 body 还不存在，只能挂 <html>；两处都写才不会出现
 *     「首帧按浅色渲染、挂载后才发现是深色」的白闪。 */
export function applySkin(name: SkinName, persist = true) {
  const html = document.documentElement;
  const mode = isDarkSkin(name) ? 'dark' : 'light';
  html.setAttribute('data-skin', name);
  html.setAttribute('theme-mode', mode);
  if (document.body) document.body.setAttribute('theme-mode', mode);
  if (persist) {
    try { localStorage.setItem(SKIN_KEY, name); } catch { /* 忽略 */ }
  }
}
