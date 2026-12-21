import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import {
  setOpenImport,
  peekOpenImport,
  takeOpenImport,
  consumeOpenImportSticky,
  clearOpenImportSticky,
} from './layout/pages';

describe('openImport sticky flag', () => {
  beforeEach(() => {
    clearOpenImportSticky();
    try { sessionStorage.clear(); } catch { /* */ }
  });
  afterEach(() => {
    clearOpenImportSticky();
    try { sessionStorage.clear(); } catch { /* */ }
  });

  it('setOpenImport writes sessionStorage and sticky', () => {
    setOpenImport('storyboard');
    expect(peekOpenImport()).toBe('storyboard');
    expect(consumeOpenImportSticky()).toBe('storyboard');
    // session cleared by consume, sticky kept
    expect(peekOpenImport()).toBe(null);
    expect(consumeOpenImportSticky()).toBe('storyboard');
  });

  it('consume survives second call (Strict Mode remount)', () => {
    setOpenImport('prompts');
    expect(consumeOpenImportSticky()).toBe('prompts');
    expect(consumeOpenImportSticky()).toBe('prompts');
    clearOpenImportSticky();
    expect(consumeOpenImportSticky()).toBe(null);
  });

  it('takeOpenImport still clears storage only', () => {
    setOpenImport('storyboard');
    expect(takeOpenImport()).toBe('storyboard');
    expect(peekOpenImport()).toBe(null);
    // sticky still set by setOpenImport
    expect(consumeOpenImportSticky()).toBe('storyboard');
  });
});

describe('ia: import entry UX', () => {
  const read = (rel: string) => readFileSync(join(__dirname, rel), 'utf8');

  it('StoryboardPage uses sticky banner + toolbar import (not buried auto-picker)', () => {
    const sb = read('pages/StoryboardPage.tsx');
    expect(sb).toContain('consumeOpenImportSticky');
    expect(sb).toContain('pendingImport');
    expect(sb).toContain('选择文件导入分镜');
    expect(sb).toContain('导入分镜提示词');
    expect(sb).toContain('runPendingImport');
    expect(sb).not.toMatch(/takeOpenImport\(\)/);
    expect(sb).not.toContain('takeOpenImport');
    expect(sb).toContain('clearOpenImportSticky');
  });

  it('ScriptSetup CTAs still set openImport and navigate', () => {
    const sp = read('pages/ScriptSetupPage.tsx');
    expect(sp).toContain("goStoryboard('prompts')");
    expect(sp).toContain("goStoryboard('storyboard')");
    expect(sp).toContain('setOpenImport');
    expect(sp).toContain('导入画面提示词');
    expect(sp).toContain('导入分镜表');
  });

  it('sidebar storyboard stays hidden', () => {
    const shell = read('layout/AppShell.tsx');
    expect(shell).toMatch(/HIDDEN_SIDEBAR[\s\S]*'storyboard'/);
  });
});


describe('shot prompt preview sticky', () => {
  it('await and open sticky helpers exist in pages', () => {
    const src = readFileSync(join(__dirname, 'layout/pages.tsx'), 'utf8');
    expect(src).toContain('setAwaitShotPromptPreview');
    expect(src).toContain('takeAwaitShotPromptPreview');
    expect(src).toContain('setOpenShotPromptPreview');
    expect(src).toContain('consumeOpenShotPromptPreviewSticky');
    expect(src).toContain('clearOpenShotPromptPreviewSticky');
  });
});
