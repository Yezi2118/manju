import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const root = join(__dirname);

function read(rel: string) {
  return readFileSync(join(root, rel), 'utf8');
}

describe('IA sidebar + settings copy', () => {
  it('sidebar hides storyboard and settings-merged pages', () => {
    const as = read('layout/AppShell.tsx');
    expect(as).toMatch(/HIDDEN_SIDEBAR = new Set\(\[/);
    for (const k of ['storyboard', 'script', 'style', 'llm', 'media', 'cloud', 'changelog', 'output', 'episode']) {
      expect(as).toContain(`'${k}'`);
    }
  });

  it('GlobalSettings has merged models tab', () => {
    const gs = read('components/GlobalSettingsModal.tsx');
    expect(gs).toContain('tab="模型配置"');
    expect(gs).toContain('itemKey="models"');
    expect(gs).toMatch(/media:\s*'img'/);
  });

  it('tutorials use 模型配置 labels for media/llm entry points', () => {
    const tp = read('pages/TutorialsPage.tsx');
    expect(tp).toContain('模型配置（生图）');
    expect(tp).toContain('模型配置（文本）');
    expect(tp).not.toMatch(/btn: '打开系统设置 · 生图生视频'/);
    expect(tp).not.toMatch(/title: '4b\. 系统设置 · 生图生视频'/);
  });

  it('resources page is curated LoRA not stylepack list', () => {
    const rp = read('pages/ResourcesPage.tsx');
    expect(rp).toMatch(/非风格包/);
    expect(rp).toContain('优秀精品 LoRA');
  });
});


describe('import parity + style≠genre', () => {
  it('CreateOriginal and ScriptSetup share scriptIngest', () => {
    const co = read('components/CreateOriginalModal.tsx');
    const sp = read('pages/ScriptSetupPage.tsx');
    expect(co).toMatch(/from ['"]\.\.\/scriptIngest['"]/);
    expect(sp).toMatch(/from ['"]\.\.\/scriptIngest['"]/);
    expect(co).toContain('prepareAssetsAfterScript');
    expect(sp).toContain('prepareAssetsAfterScript');
    expect(sp).toContain('一键：定妆照 + 无人场景图');
  });

  it('StylePage is visual stylepacks, not genre', () => {
    const st = read('pages/StylePage.tsx');
    expect(st).toContain('漫剧风格包');
    expect(st).toMatch(/与「题材」严格分开|二者不要混选/);
    expect(st).toContain('style_pack');
    expect(st).not.toMatch(/label=\{?["']题材["']/);
  });

  it('CreateOriginal separates 题材 and 画面风格', () => {
    const co = read('components/CreateOriginalModal.tsx');
    expect(co).toContain('题材（故事类型，可选）');
    expect(co).toContain('画面风格（漫剧风格包，可选）');
    expect(co).toContain('genreSettingPatch');
  });

  it('style pack dropdowns have no genre-like pack names', () => {
    const co = read('components/CreateOriginalModal.tsx');
    const mp = read('pages/MediaPage.tsx');
    const st = read('pages/StylePage.tsx');
    const sc = read('components/ShotCard.tsx');
    for (const bad of ['古言甜宠', '宫廷权谋', '仙侠奇幻', '红妆花嫁', '古风清冷']) {
      expect(co).not.toContain(bad);
      expect(mp).not.toContain(bad);
      expect(st).not.toContain(bad);
      expect(sc).not.toContain(bad);
    }
    expect(mp).toContain('日系赛璐璐');
    expect(mp).toContain('胶片复古风');
    expect(sc).toContain('日系赛璐璐');
  });

  it('MediaPage and StylePage sync free style field when switching pack', () => {
    const mp = read('pages/MediaPage.tsx');
    const st = read('pages/StylePage.tsx');
    expect(mp).toMatch(/setSetting\('style',\s*trig\)/);
    expect(st).toMatch(/setSetting\('style',\s*trig\)/);
  });

});

describe('continue-opt: summary + asset gate + @sync', () => {
  it('CreateOriginal and ScriptSetup mount ScriptSummaryModal', () => {
    const co = read('components/CreateOriginalModal.tsx');
    const sp = read('pages/ScriptSetupPage.tsx');
    expect(co).toContain('ScriptSummaryModal');
    expect(sp).toContain('ScriptSummaryModal');
    expect(co).toContain('确认摘要并创建');
    expect(sp).toContain('确认摘要并写入');
  });

  it('Storyboard gates batch zone2 on asset readiness', () => {
    const sb = read('pages/StoryboardPage.tsx');
    expect(sb).toContain('computeAssetReadiness');
    expect(sb).toContain('shouldBlockBatchZone2');
    /* 断言的是「拦截时给用户的那句解释」。
       ⚠️ 文案在 2026-11-10 改过一次（原「资产流水线未就绪，批量出图已拦截」
       → 现「资产未齐，已阻止全部生图」），旧断言从此必红。
       这里钉住的是**当前文案**，不是放宽成模糊匹配。 */
    expect(sb).toContain('资产未齐，已阻止全部生图');
  });

  it('ScriptSetup can sync @ refs', () => {
    const sp = read('pages/ScriptSetupPage.tsx');
    expect(sp).toContain('syncAtRefsInShots');
    expect(sp).toContain('展开 @引用到分镜');
  });

  it('prepareAssets autobinds after sheets', () => {
    const pa = read('prepareAssets.ts');
    expect(pa).toContain('refsAutobind');
  });
});


describe('xyq-flow: asset-first + create shell', () => {
  it('CreateOriginal asks style + aspect before start', () => {
    const co = read('components/CreateOriginalModal.tsx');
    expect(co).toContain('成片比例（开始前必选）');
    expect(co).toContain('SIZE_OPTIONS');
    expect(co).toContain('sizeToImgAspect');
    expect(co).toContain('dispatchOpenSettings');
    expect(co).toMatch(/tab:\s*'script'/);
  });

  it('ScriptSetup is asset library first', () => {
    const sp = read('pages/ScriptSetupPage.tsx');
    expect(sp).toContain('全局角色库 · 定妆');
    expect(sp).toContain('全局场景库 · 无人场景图');
    expect(sp).toContain('PipelineStrip');
    expect(sp).toContain('写入 @角色/@场景');
    expect(sp).toContain('成片比例');
  });

  it('Storyboard auto-binds @ and expands on gen', () => {
    const sb = read('pages/StoryboardPage.tsx');
    expect(sb).toContain('自动绑定 @与参考');
    expect(sb).toContain('expandAtsBeforeGen');
    expect(sb).toContain('buildContinuityHints');
    expect(sb).toContain('PipelineStrip');
  });
});

describe('asset-ref-submit', () => {
  it('Storyboard ensureAssetRefs before gen', () => {
    const sb = read('pages/StoryboardPage.tsx');
    expect(sb).toContain('ensureAssetRefs');
    expect(sb).toContain('assetsReadiness');
  });
  it('prepareAssets skip existing by default', () => {
    const pa = read('prepareAssets.ts');
    expect(pa).toContain('overwriteImages');
    expect(pa).toMatch(/overwrite:\s*overwriteImages/);
  });
});

describe('shot-prompt-preview-node', () => {
  it('pipeline has prompt_preview step', () => {
    const pf = read('pipelineFlow.ts');
    expect(pf).toContain("'prompt_preview'");
    expect(pf).toContain('预览分镜提示词');
    expect(pf).toMatch(/kind:\s*'prompt_preview'/);
  });

  it('AppShell mounts ShotPromptPreviewModal and confirms into storyboard', () => {
    const as = read('layout/AppShell.tsx');
    expect(as).toContain('ShotPromptPreviewModal');
    expect(as).toContain('applyPreviewRowsToShots');
    expect(as).toContain("go('storyboard')");
    expect(as).toContain('dispatchCloseSettings');
    expect(as).toContain('consumeOpenShotPromptPreviewSticky');
    // 弹窗必须在壳层：不能包在 visible={logOpen} 的 SideSheet 里（否则点击无反应）
    const modalIdx = as.indexOf('<ShotPromptPreviewModal');
    const sheetIdx = as.indexOf('title="进度 / 日志"');
    expect(modalIdx).toBeGreaterThan(-1);
    expect(sheetIdx).toBeGreaterThan(-1);
    expect(modalIdx).toBeLessThan(sheetIdx);
  });

  it('preview button opens even without shots (no hard return)', () => {
    const sp = read('pages/ScriptSetupPage.tsx');
    expect(sp).toContain('setOpenShotPromptPreview(true)');
    expect(sp).not.toMatch(/if \(!shots\.length\) \{[\s\S]*?return;[\s\S]*?\}\s*setOpenShotPromptPreview\(true\)/);
    const modal = read('components/ShotPromptPreviewModal.tsx');
    expect(modal).toContain('generateDraftVisualRows');
    expect(modal).toContain('按剧本');
  });

  it('zone1 sets await preview flag', () => {
    const sp = read('pages/ScriptSetupPage.tsx');
    const co = read('components/CreateOriginalModal.tsx');
    const sb = read('pages/StoryboardPage.tsx');
    expect(sp).toContain('setAwaitShotPromptPreview(true)');
    expect(sp).toContain('预览分镜提示词');
    expect(co).toContain('setAwaitShotPromptPreview(true)');
    expect(sb).toContain('setAwaitShotPromptPreview(true)');
    expect(sb).toContain('预览提示词');
  });

  it('AppContext opens preview after zone1 when flag set', () => {
    const ac = read('store/AppContext.tsx');
    expect(ac).toContain('takeAwaitShotPromptPreview');
    expect(ac).toContain('setOpenShotPromptPreview(true)');
  });

  it('pages expose preview sticky helpers', () => {
    const p = read('layout/pages.tsx');
    expect(p).toContain('setAwaitShotPromptPreview');
    expect(p).toContain('setOpenShotPromptPreview');
    expect(p).toContain('consumeOpenShotPromptPreviewSticky');
  });
});
