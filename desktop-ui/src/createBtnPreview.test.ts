import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const root = join(__dirname);

function read(rel: string) {
  return readFileSync(join(root, rel), 'utf8');
}

describe('create-btn + asset preview + import IA', () => {
  it('CreateOriginal keeps sticky footer CTA outside scroll body', () => {
    const co = read('components/CreateOriginalModal.tsx');
    const css = read('theme/skins.css');
    expect(co).toContain('drama-orig-body');
    expect(co).toContain('立即创建');
    expect(co.indexOf('drama-orig-body')).toBeLessThan(co.indexOf('drama-orig-footer'));
    expect(co.indexOf('{/* /.drama-orig-body */}')).toBeLessThan(co.indexOf('drama-orig-footer'));
    expect(css).toMatch(/\.drama-orig-body/);
    expect(css).toMatch(/\.drama-orig-footer[\s\S]*position:\s*sticky/);
  });

  it('ScriptSetup has char/scene sheet thumbs + lightbox gallery', () => {
    const sp = read('pages/ScriptSetupPage.tsx');
    const gal = read('components/AssetSheetGallery.tsx');
    expect(sp).toContain('AssetSheetGallery');
    expect(sp).toContain('定妆照预览');
    expect(sp).toContain('无人场景图预览');
    expect(gal).toContain('artifactUrl');
    expect(gal).toContain('refs');
    expect(gal).toContain('drama-asset-lightbox');
    expect(gal).toContain("kind === 'character'");
    expect(gal).toContain('buildSheetPreviewUrl');
    expect(gal).toContain('refLib?.episode_dir');
    expect(gal).toContain('character_urls');
    expect(gal).toContain('zIndex={1200}');
    expect(gal).not.toContain('loading="lazy"');
  });

  it('import to storyboard closes settings modal', () => {
    const as = read('layout/AppShell.tsx');
    const tb = read('layout/TopBar.tsx');
    const hk = read('hotkeys.ts');
    expect(hk).toContain('CLOSE_SETTINGS_EVENT');
    expect(hk).toContain('dispatchCloseSettings');
    expect(as).toContain('dispatchCloseSettings');
    expect(as).toContain("go('storyboard')");
    expect(tb).toContain('CLOSE_SETTINGS_EVENT');
    expect(tb).toContain('setGlobalOpen(false)');
  });

  it('ScriptSetup import is secondary replace path', () => {
    const sp = read('pages/ScriptSetupPage.tsx');
    expect(sp).toContain('替换当前集剧本');
    expect(sp).toContain('replaceOpen');
    expect(sp).toMatch(/次入口/);
    expect(sp).toContain('不新建');
  });
});