/* ══════════════════════════════════════════════════════════════════
   全局快捷键 —— localStorage: drama.hotkeys
   与「系统设置 → 快捷设置」共用；AppShell 注册 keydown，TopBar 听 open-settings。
   ══════════════════════════════════════════════════════════════════ */

export const HOTKEYS_LS_KEY = 'drama.hotkeys';

export type HotkeyAction =
  | 'openSettings'
  | 'openHome'
  | 'newT2i'
  | 'newI2i'
  | 'openPreview';

export const HOTKEY_DEFS: ReadonlyArray<{
  action: HotkeyAction;
  label: string;
  defaultChord: string;
}> = [
  { action: 'openSettings', label: '打开设置界面', defaultChord: 'ALT+S' },
  { action: 'openHome', label: '打开个人中心', defaultChord: 'ALT+P' },
  { action: 'newT2i', label: '新增文生图', defaultChord: 'CTRL+Q' },
  { action: 'newI2i', label: '新增图生图', defaultChord: 'ALT+Q' },
  { action: 'openPreview', label: '打开出图预览', defaultChord: 'ALT+V' },
];

export type HotkeyMap = Record<HotkeyAction, string>;

export const DEFAULT_HOTKEYS: HotkeyMap = HOTKEY_DEFS.reduce((acc, d) => {
  acc[d.action] = d.defaultChord;
  return acc;
}, {} as HotkeyMap);

/** 规范化用户输入：去空格、大写、合并修饰键顺序 CTRL/ALT/SHIFT + KEY */
export function normalizeChord(raw: string): string {
  const parts = String(raw || '')
    .trim()
    .toUpperCase()
    .replace(/\s+/g, '')
    .split('+')
    .filter(Boolean);
  if (!parts.length) return '';
  const mods = new Set<string>();
  let key = '';
  for (const p of parts) {
    if (p === 'CTRL' || p === 'CONTROL' || p === 'CMD' || p === 'META' || p === 'COMMAND') {
      mods.add('CTRL');
    } else if (p === 'ALT' || p === 'OPTION') {
      mods.add('ALT');
    } else if (p === 'SHIFT') {
      mods.add('SHIFT');
    } else {
      key = p;
    }
  }
  if (!key) return '';
  const ordered: string[] = [];
  if (mods.has('CTRL')) ordered.push('CTRL');
  if (mods.has('ALT')) ordered.push('ALT');
  if (mods.has('SHIFT')) ordered.push('SHIFT');
  ordered.push(key);
  return ordered.join('+');
}

export function readHotkeys(): HotkeyMap {
  const out: HotkeyMap = { ...DEFAULT_HOTKEYS };
  try {
    const raw = localStorage.getItem(HOTKEYS_LS_KEY);
    if (!raw) return out;
    const parsed = JSON.parse(raw) as Partial<Record<string, string>>;
    for (const d of HOTKEY_DEFS) {
      const v = normalizeChord(String(parsed[d.action] ?? ''));
      if (v) out[d.action] = v;
    }
  } catch { /* ignore */ }
  return out;
}

export function writeHotkeys(map: HotkeyMap) {
  const cleaned: HotkeyMap = { ...DEFAULT_HOTKEYS };
  for (const d of HOTKEY_DEFS) {
    const v = normalizeChord(map[d.action] || d.defaultChord);
    cleaned[d.action] = v || d.defaultChord;
  }
  try {
    localStorage.setItem(HOTKEYS_LS_KEY, JSON.stringify(cleaned));
  } catch { /* ignore */ }
  return cleaned;
}

export function chordFromKeyboardEvent(e: KeyboardEvent): string {
  if (!e.key || e.key === 'Control' || e.key === 'Alt' || e.key === 'Shift' || e.key === 'Meta') {
    return '';
  }
  const parts: string[] = [];
  if (e.ctrlKey || e.metaKey) parts.push('CTRL');
  if (e.altKey) parts.push('ALT');
  if (e.shiftKey) parts.push('SHIFT');
  let key = e.key.toUpperCase();
  if (key === ' ') key = 'SPACE';
  if (key.length === 1 || /^F\d{1,2}$/.test(key) || ['ENTER', 'ESCAPE', 'TAB', 'BACKSPACE', 'DELETE', 'ARROWUP', 'ARROWDOWN', 'ARROWLEFT', 'ARROWRIGHT', 'HOME', 'END', 'PAGEUP', 'PAGEDOWN', 'SPACE'].includes(key)) {
    if (key.startsWith('ARROW')) key = key.replace('ARROW', '');
    parts.push(key);
  } else {
    parts.push(key);
  }
  return parts.join('+');
}

export function isTypingTarget(el: EventTarget | null): boolean {
  if (!(el instanceof HTMLElement)) return false;
  const tag = el.tagName;
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
  if (el.isContentEditable) return true;
  return !!el.closest('[contenteditable="true"]');
}

import { dismissShotPromptPreview } from './layout/pages';

export const OPEN_SETTINGS_EVENT = 'drama:open-settings';
export const CLOSE_SETTINGS_EVENT = 'drama:close-settings';

/** 打开系统设置；tab=itemKey（sys/models/quick/script/style/cloud；兼容 txt/media/img/vid/llm）
 *  section=模型配置子区 txt|img|vid（亦可 tab='models:vid'） */
export type OpenSettingsDetail = { tab?: string; section?: 'txt' | 'img' | 'vid' };

export function dispatchOpenSettings(detail?: OpenSettingsDetail) {
  // 去全局资产 / 系统设置 打开时先关掉预览，避免「预览分镜提示词」盖住定妆入口
  try { dismissShotPromptPreview(); } catch { /* */ }
  window.dispatchEvent(new CustomEvent(OPEN_SETTINGS_EVENT, { detail: detail || {} }));
}

/** 关闭系统设置弹窗。认可导入分镜台后必须关掉，否则会盖住出图工作台，看起来像「没有跳转」。 */
export function dispatchCloseSettings() {
  try {
    window.dispatchEvent(new CustomEvent(CLOSE_SETTINGS_EVENT));
  } catch { /* */ }
}

export type HotkeyHandlers = Partial<Record<HotkeyAction, () => void>>;

/** 在 window 上注册全局快捷键；返回卸载函数。 */
export function installHotkeyListener(getMap: () => HotkeyMap, handlers: HotkeyHandlers): () => void {
  const onKey = (e: KeyboardEvent) => {
    if (e.repeat) return;
    if (isTypingTarget(e.target)) return;
    const chord = chordFromKeyboardEvent(e);
    if (!chord) return;
    const map = getMap();
    for (const d of HOTKEY_DEFS) {
      if (normalizeChord(map[d.action]) === chord) {
        const fn = handlers[d.action];
        if (fn) {
          e.preventDefault();
          e.stopPropagation();
          fn();
        }
        break;
      }
    }
  };
  window.addEventListener('keydown', onKey, true);
  return () => window.removeEventListener('keydown', onKey, true);
}
