import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const root = join(__dirname);

function read(rel: string) {
  return readFileSync(join(root, rel), 'utf8');
}

function block(css: string, startMark: string, endMark: string): string {
  const i = css.indexOf(startMark);
  const j = css.indexOf(endMark, i);
  if (i < 0 || j < 0) return '';
  return css.slice(i, j);
}

describe('出图工作台单一主滚动（顶栏随右侧滚动条上移）', () => {
  it('StoryboardPage wraps chrome + shot table in drama-sb-pagescroll and keeps the batch bar outside', () => {
    const page = read('pages/StoryboardPage.tsx');
    const open = page.indexOf('<div className="drama-sb-pagescroll">');
    const close = page.indexOf('</div>{/* /.drama-sb-pagescroll */}');
    expect(open).toBeGreaterThan(-1);
    expect(close).toBeGreaterThan(open);

    const inner = page.slice(open, close);
    const after = page.slice(close);

    expect(inner).toContain('<PipelineStrip');
    expect(inner).toContain('className="drama-sb-top"');
    expect(inner).toContain('<ShotGlobalsPanel />');
    expect(inner).toContain('className="drama-sb-shotpane"');
    expect(inner).toContain('</div>{/* /.drama-sb-shotpane */}');

    // 顶栏不得写死 sticky/fixed，滚动由 pagescroll 承担
    expect(inner).not.toMatch(/drama-sb-top[^>]*(sticky|fixed)/);

    expect(after).toContain('drama-sb-batch');
    expect(after).toContain('drama-maker-batch');
    expect(after).not.toContain('className="drama-sb-shotpane"');
    expect(after).not.toContain('<ShotGlobalsPanel');
    expect(after).not.toContain('<PipelineStrip');
  });

  it('CSS uses one workbench scroller, unpins colhead, and leaves shotpane without inner vertical scroll', () => {
    const css = read('theme/skins.css');
    const b = block(css, 'WORKBENCH-PAGE-SCROLL 20261110', 'END-WORKBENCH-PAGE-SCROLL');
    expect(b.length).toBeGreaterThan(200);

    expect(b).toMatch(/\.drama-sb-pagescroll\s*\{/);
    expect(b).toMatch(/overflow-y:\s*auto\s*!important/);
    expect(b).toMatch(/overflow-x:\s*auto\s*!important/);

    expect(b).toMatch(/\.drama-sb-shotpane[\s\S]*overflow-y:\s*visible\s*!important/);
    expect(b).toMatch(/\.drama-sb-shotpane[\s\S]*overflow-x:\s*visible\s*!important/);
    expect(b).toMatch(/\.drama-sb-shotpane[\s\S]*flex:\s*0 0 auto\s*!important/);

    expect(b).toMatch(/\.drama-sb-shotpane \.drama-sb-colhead[\s\S]*position:\s*static\s*!important/);
    expect(b).toMatch(/\.drama-sb--workbench \.drama-sb-colhead[\s\S]*position:\s*static\s*!important/);
    expect(b).toMatch(/\.drama-sb--workbench \.drama-sb-top[\s\S]*position:\s*static\s*!important/);
    expect(b).toMatch(/\.drama-sb--workbench \.drama-sb-paramstrip[\s\S]*position:\s*static\s*!important/);

    // 新块不得把流水线/工具条/参数条再钉死
    expect(b).not.toMatch(/drama-sb-top[\s\S]{0,200}position:\s*sticky/);
    expect(b).not.toMatch(/drama-sb-paramstrip[\s\S]{0,200}position:\s*sticky/);
    expect(b).not.toMatch(/drama-sb-colhead[\s\S]{0,200}position:\s*sticky/);
  });
});
