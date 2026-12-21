import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const root = join(__dirname);

function read(rel: string) {
  return readFileSync(join(root, rel), 'utf8');
}

/** Pull a CSS rule body by selector (first simple block). */
function ruleBody(css: string, selector: string): string {
  const needle = selector + ' {';
  const i = css.indexOf(needle);
  if (i < 0) return '';
  const start = i + needle.length;
  const end = css.indexOf('}', start);
  return end < 0 ? '' : css.slice(start, end);
}

describe('settings 剧本与设定 dingzhuang bar must not ghost over looks text', () => {
  it('assets toolbar is a sibling above a dedicated scroll body that holds 角色设定', () => {
    const sp = read('pages/ScriptSetupPage.tsx');
    expect(sp).toContain('drama-script-setup--assets');
    expect(sp).toContain('drama-script-setup-body');
    expect(sp).toContain('drama-assets-dingzhuang-bar');

    const barStart = sp.indexOf('className="drama-assets-dingzhuang-bar"');
    expect(barStart).toBeGreaterThan(-1);
    const barBlock = sp.slice(barStart, sp.indexOf('</div>', barStart));
    // Must not use the 12%-alpha token as the only background (causes 重影).
    expect(barBlock).not.toMatch(/background:\s*'var\(--semi-color-primary-light-default\)'/);
    expect(barBlock).not.toMatch(/zIndex:\s*2/);

    const bodyOpen = sp.indexOf("intent === 'assets' ? 'drama-script-setup-body'");
    const charJsx = sp.lastIndexOf('id="drama-setup-characters"');
    const modalJsx = sp.lastIndexOf('<ScriptSummaryModal');
    const bodyClose = sp.lastIndexOf('</div>', modalJsx);
    expect(bodyOpen).toBeGreaterThan(-1);
    expect(charJsx).toBeGreaterThan(bodyOpen);
    expect(bodyClose).toBeGreaterThan(charJsx);
    expect(modalJsx).toBeGreaterThan(bodyClose);
    expect(sp.slice(bodyClose, modalJsx)).toMatch(/<\/div>\s*$/);

    // 生成定妆照 / 生成场景图 / 预览分镜提示词 stay independent entries on the bar.
    const barAndHint = sp.slice(barStart, sp.indexOf(') : null}', barStart) + 20);
    expect(barAndHint).toContain('>生成定妆照<');
    expect(barAndHint).toContain('>生成场景图<');
    expect(barAndHint).toContain('>预览分镜提示词<');
    expect(barAndHint).toContain('进入本页不会自动弹出');
    expect(barAndHint).toContain('setOpenShotPromptPreview(true)');
    expect(barAndHint).toMatch(/onClick=\{\(\) => void handleGenerateSheets\(\)\}/);
    expect(barAndHint).toMatch(/onClick=\{\(\) => void handleGenerateScenes\(\)\}/);
  });

  it('CSS gives the bar an opaque base and clips the script embed so looks cannot show through', () => {
    const css = read('theme/skins.css');
    const bar = ruleBody(css, '.drama-assets-dingzhuang-bar');
    expect(bar).toMatch(/background-color:\s*var\(--semi-color-bg-0\)/);
    expect(bar).toMatch(/z-index:\s*20/);
    expect(bar).toMatch(/isolation:\s*isolate/);

    const embed = ruleBody(css, '.drama-gs-embed--script');
    expect(embed).toMatch(/overflow:\s*hidden/);
    expect(embed).toMatch(/display:\s*flex/);

    const body = ruleBody(css, '.drama-script-setup--assets .drama-script-setup-body');
    expect(body).toMatch(/overflow:\s*auto/);
    expect(body).toMatch(/min-height:\s*0/);

    // Other settings tabs keep the original embed scroller.
    const plain = ruleBody(css, '.drama-gs-embed');
    expect(plain).toMatch(/overflow:\s*auto/);
  });

  it('系统设置「剧本与设定」uses the script embed class and assets intent', () => {
    const gs = read('components/GlobalSettingsModal.tsx');
    expect(gs).toContain('intent="assets"');
    expect(gs).toMatch(/className="drama-gs-embed drama-gs-embed--script"/);
    // Entering the page still must not auto-open shot-prompt preview.
    const pane = gs.slice(gs.indexOf('itemKey="script"'), gs.indexOf('itemKey="models"'));
    expect(pane).not.toContain('setOpenShotPromptPreview');
  });

  it('skin tokens that caused the ghost remain alpha — the bar must not rely on them alone', () => {
    const css = read('theme/skins.css');
    expect(css).toMatch(/--semi-color-primary-light-default:\s*rgba\(\s*169,\s*116,\s*58,\s*0\.12\s*\)/);
    expect(css).toMatch(/--semi-color-primary-light-default:\s*rgba\(\s*47,\s*125,\s*107,\s*0\.12\s*\)/);
  });
});
