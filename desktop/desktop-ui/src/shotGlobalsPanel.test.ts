import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const root = join(__dirname);

function read(rel: string) {
  return readFileSync(join(root, rel), 'utf8');
}

function ruleBody(css: string, selector: string): string {
  const needle = selector + ' {';
  const i = css.indexOf(needle);
  if (i < 0) return '';
  const start = i + needle.length;
  const end = css.indexOf('}', start);
  return end < 0 ? '' : css.slice(start, end);
}

const ADVANCED_LABELS = [
  '推理设定',
  '翻译反推',
  '采样',
  '去噪',
  '步数',
  'CFG',
  '张数',
  '工作流',
  '正向词节点',
  '反向词节点',
  '图生图节点',
  'CKPT模型',
  '其它参数',
  '翻译',
];

describe('出图工作台参数条默认收起引擎细节', () => {
  it('defaults advanced engine options to collapsed and keeps 全部选项 as settings entry', () => {
    const src = read('components/ShotGlobalsPanel.tsx');
    expect(src).toMatch(/const \[advancedOpen,\s*setAdvancedOpen\] = useState\(false\)/);
    expect(src).toContain('drama-sb-paramstrip-row--daily');
    expect(src).toContain('drama-sb-paramstrip-row--advanced');
    expect(src).toContain("data-drama-sb-advanced={advancedOpen ? '1' : '0'}");

    const dailyStart = src.indexOf('drama-sb-paramstrip-row--daily');
    const advStart = src.indexOf('drama-sb-paramstrip-row--advanced');
    expect(dailyStart).toBeGreaterThan(-1);
    expect(advStart).toBeGreaterThan(dailyStart);
    const daily = src.slice(dailyStart, advStart);
    const advanced = src.slice(advStart);

    expect(daily).toContain('>画幅<');
    expect(daily).toContain('>画面风格<');
    expect(daily).toContain("advancedOpen ? '收起高级' : '高级'");
    expect(daily).toContain('setAdvancedOpen');
    expect(daily).toContain('>全部选项<');
    expect(daily).toContain("dispatchOpenSettings({ tab: 'media' })");
    expect(daily).toContain('>应用到全部镜<');
    expect(daily).toContain('>仅未单独设置<');
    expect(daily).toContain("apply('all')");
    expect(daily).toContain("apply('unset_only')");

    for (const label of ADVANCED_LABELS) {
      expect(daily, `${label} should not be in the daily row`).not.toContain(`>${label}<`);
      expect(advanced, `${label} must remain in the advanced row`).toContain(`>${label}<`);
    }
    // 模型 is an engine detail (ckpt / API model), also folded.
    expect(daily).not.toContain('>模型<');
    expect(advanced).toContain('>模型<');

    // Advanced row is gated; controls are not deleted.
    const gate = src.indexOf('{advancedOpen && (');
    expect(gate).toBeGreaterThan(-1);
    expect(gate).toBeLessThan(advStart);
    expect(src).toContain("Toast.info('工作流切换暂未接入')");
    expect(src).toContain('api.applyShotGlobals');
  });

  it('StoryboardPage still mounts the panel and keeps the daily channel select in the top bar', () => {
    const page = read('pages/StoryboardPage.tsx');
    expect(page).toContain('<ShotGlobalsPanel />');
    expect(page).toContain("setSetting('img_channel', next)");
    expect(page).toContain('drama-sb-engine-select');
  });

  it('CSS styles the advanced row as a secondary wrapped strip', () => {
    const css = read('theme/skins.css');
    const adv = ruleBody(css, '.drama-sb-paramstrip-row--advanced');
    expect(adv).toMatch(/border-top:/);
    expect(adv).toMatch(/padding-top:/);
    const daily = ruleBody(css, '.drama-sb-paramstrip-row--daily');
    // daily may share the base row rule; class must at least exist or be unused safely.
    expect(css).toContain('.drama-sb-paramstrip-row--advanced');
    void daily;
  });
  it('top-bar engine select labels direct as 直连中转站 and writes via resolveImgChannelSelect', () => {
    const page = read('pages/StoryboardPage.tsx');
    expect(page).toContain('IMG_CHANNEL_LABELS');
    expect(page).toContain('IMG_CHANNEL_ORDER');
    expect(page).toContain('resolveImgChannelSelect');
    expect(page).toContain('buildChannelReady');
    expect(page).not.toMatch(/value:\s*'direct',\s*label:\s*'ComfyUI'/);
    const hygiene = read('channelHygiene.ts');
    expect(hygiene).toContain("direct: '直连中转站'");
    expect(hygiene).toContain('direct: IMG_CHANNEL_LABELS.direct');
  });
});
