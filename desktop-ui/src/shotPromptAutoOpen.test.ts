import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { shouldAutoOpenShotPromptPreview, jobIncludesZone1 } from './shotPromptAutoOpen';

const root = join(__dirname);

function read(rel: string) {
  return readFileSync(join(root, rel), 'utf8');
}

describe('shouldAutoOpenShotPromptPreview', () => {
  it('does not open without await flag', () => {
    expect(shouldAutoOpenShotPromptPreview(false, {
      current_step: { stage: 'zone1', stage_name: '拆镜', shot: null },
      step_results: [{ stage: 'zone1', shot: null, status: 'ok' }],
      failed_steps: [],
      pipeline_log: [],
      job: null,
    })).toBe(false);
  });

  it('opens after zone1 when flag set', () => {
    expect(shouldAutoOpenShotPromptPreview(true, {
      current_step: { stage: 'zone1', stage_name: '拆镜', shot: null },
      step_results: [{ stage: 'zone1', shot: null, status: 'ok' }],
      failed_steps: [],
      pipeline_log: [],
      job: null,
    })).toBe(true);
    expect(jobIncludesZone1({
      current_step: null,
      step_results: [{ stage: 'zone1', shot: null, status: 'done' }],
      failed_steps: [],
      pipeline_log: [],
      job: { current_label: '拆镜完成' },
    })).toBe(true);
  });

  it('does not open after zone2 / other jobs even if flag leaked', () => {
    expect(shouldAutoOpenShotPromptPreview(true, {
      current_step: { stage: 'zone2', stage_name: '出图', shot: 1 },
      step_results: [{ stage: 'zone2', shot: 1, status: 'ok' }],
      failed_steps: [],
      pipeline_log: [{ text: '定妆或出图完成' }],
      job: { current_label: '区二' },
    })).toBe(false);
  });

  it('does not open when logs look like charsheet / scene sheet', () => {
    expect(shouldAutoOpenShotPromptPreview(true, {
      current_step: null,
      step_results: [],
      failed_steps: [],
      pipeline_log: [{ text: '定妆照已生成' }],
      job: { current_label: 'charsheet' },
    })).toBe(false);
  });

  it('does not open when the finished job has no zone1 evidence', () => {
    expect(shouldAutoOpenShotPromptPreview(true, {
      current_step: null,
      step_results: [],
      failed_steps: [],
      pipeline_log: [],
      job: null,
    })).toBe(false);
  });
});

describe('charsheet button stays on look-sheet flow', () => {
  it('生成定妆照 calls handleGenerateSheets, not preview open', () => {
    const sp = read('pages/ScriptSetupPage.tsx');
    const btnIdx = sp.indexOf('>生成定妆照<');
    expect(btnIdx).toBeGreaterThan(-1);
    // The section-card button (first 生成定妆照 after handleGenerateSheets) uses handleGenerateSheets
    expect(sp).toMatch(/onClick=\{\(\) => void handleGenerateSheets\(\)\}[\s\S]{0,80}生成定妆照/);
    const fnStart = sp.indexOf('const handleGenerateSheets = useCallback');
    const fnEnd = sp.indexOf('const handleGenerateMultiview', fnStart);
    const body = sp.slice(fnStart, fnEnd);
    expect(body).toContain('generateCharacterSheets');
    expect(body).not.toContain('setOpenShotPromptPreview(true)');
    expect(body).not.toContain('setAwaitShotPromptPreview(true)');
    expect(body).toContain('dismissPreviewForAssetGen()');
    expect(sp).toContain('dismissShotPromptPreview');
  });

  it('assets intent scrolls to character section and keeps preview reachable', () => {
    const sp = read('pages/ScriptSetupPage.tsx');
    expect(sp).toContain("intent?: 'default' | 'assets'");
    expect(sp).toContain('drama-setup-characters');
    expect(sp).toContain("intent === 'assets'");
    expect(sp).toContain('setOpenShotPromptPreview(true)');
    expect(sp).toContain('drama-assets-dingzhuang-bar');
    expect(sp).toMatch(/intent !== 'assets'[\s\S]{0,80}dismissPreviewForAssetGen\(\)/);
    const gs = read('components/GlobalSettingsModal.tsx');
    expect(gs).toContain('intent="assets"');
    const hk = read('hotkeys.ts');
    expect(hk).toContain('dismissShotPromptPreview');
    const tb = read('layout/TopBar.tsx');
    expect(tb).toContain('dismissShotPromptPreview');
    const pages = read('layout/pages.tsx');
    expect(pages).toContain('export function dismissShotPromptPreview');
  });

  it('AppContext only auto-opens preview via shouldAutoOpenShotPromptPreview', () => {
    const ac = read('store/AppContext.tsx');
    expect(ac).toContain('shouldAutoOpenShotPromptPreview');
    expect(ac).toContain('takeAwaitShotPromptPreview');
  });

  it('preview modal offers an escape to character sheets', () => {
    const modal = read('components/ShotPromptPreviewModal.tsx');
    expect(modal).toContain('先去生成定妆照');
    expect(modal).toContain("dispatchOpenSettings({ tab: 'script' })");
  });
});
