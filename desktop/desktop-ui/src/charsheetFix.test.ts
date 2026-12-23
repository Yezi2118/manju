import { describe, expect, it } from 'vitest';
import {
  isTruncatedCharacterDesc,
  structureCharacterFields,
  validateCharacters,
  hasClothingSegment,
  isThinSceneDesc,
  sceneDescCharCount,
  validateScenes,
} from './scriptFormat';
import { expandAtRefs } from './assetSync';

describe('character LOOK truncate / structure', () => {
  it('detects mid-sentence truncate at 眉', () => {
    expect(isTruncatedCharacterDesc('二十岁上下年轻女子，身形清瘦利落，肩背挺直，面庞清秀，眉')).toBe(true);
  });

  it('accepts full look line', () => {
    expect(isTruncatedCharacterDesc(
      '二十岁上下年轻女子，身形清瘦利落，肩背挺直，面庞清秀，眉眼细长，黑发高髻，暗红嫁衣',
    )).toBe(false);
  });

  it('validateCharacters flags truncated as err', () => {
    const issues = validateCharacters('苏小满：二十岁上下年轻女子，身形清瘦利落，肩背挺直，面庞清秀，眉');
    expect(issues.some((i) => i.level === 'err' && /截断/.test(i.msg))).toBe(true);
  });

  it('structureCharacterFields picks age/body/face/hair/outfit', () => {
    const f = structureCharacterFields(
      '二十岁上下年轻女子，身形清瘦利落，面庞清秀，眉眼细长，黑发高髻，暗红嫁衣',
    );
    expect(f.age).toMatch(/二十岁|年轻/);
    expect(f.body).toMatch(/身形|清瘦/);
    expect(f.face).toMatch(/面庞|眉眼/);
    expect(f.hair).toMatch(/发/);
    expect(f.outfit).toMatch(/嫁衣/);
  });

  it('expandAtRefs keeps longer desc (maxDesc 120 default path)', () => {
    const chars = '苏小满：二十岁上下年轻女子，身形清瘦利落，肩背挺直，面庞清秀，眉眼细长含倔，黑发高髻，暗红嫁衣湿边，手握红盖头';
    const r = expandAtRefs('@苏小满 站直身子', chars, '');
    expect(r.expanded).toContain('苏小满');
    expect(r.text.includes('眉眼细长')).toBe(true);
    expect(r.text.includes('@苏小满')).toBe(false);
  });
});


describe('character LOOK clothing required', () => {
  it('flags hair-only look as missing clothing', () => {
    const desc =
      '年龄感约十八至二十岁，体态清瘦挺拔，肩背利落，五官清秀，眉眼灵动，鼻梁小巧，唇形自然，发型发饰为黑发挽简易低髻，几缕碎发';
    expect(hasClothingSegment(desc)).toBe(false);
    const issues = validateCharacters(`苏小满：${desc}`);
    expect(issues.some((i) => i.level === 'err' && /服装/.test(i.msg))).toBe(true);
  });

  it('accepts look with outfit', () => {
    const desc =
      '二十岁上下，体态清瘦，五官清秀，黑发低髻，青布袄裙配布鞋';
    expect(hasClothingSegment(desc)).toBe(true);
    const issues = validateCharacters(`苏小满：${desc}`);
    expect(issues.some((i) => /缺少服装/.test(i.msg))).toBe(false);
  });

  it('rejects 服装装备未提及 placeholder (must invent real clothes)', () => {
    expect(hasClothingSegment('二十岁，清瘦，五官清秀，黑发，服装装备未提及')).toBe(false);
  });

  it('era subline without clothes is flagged', () => {
    const text = '苏小满：二十岁，清瘦，五官清秀，黑发低髻，青布袄裙\n·逃亡：面容憔悴鬓发散乱';
    const issues = validateCharacters(text);
    expect(issues.some((i) => /服装/.test(i.msg))).toBe(true);
  });
});


describe('scene desc richness', () => {
  const SHORT = '青砖地面，土灶余火。氛围：压抑阴冷，死气沉沉。';
  const RICH =
    '布局：三间正房一字排开、两侧厢房围院；材质：青砖地面、灰瓦屋檐、夯土墙；光照：雨夜冷月光与土灶余火；陈设：土灶余烬、破缸堵墙角、空案几；氛围：压抑阴冷死气沉沉';

  it('flags short courtyard desc as thin', () => {
    expect(isThinSceneDesc(SHORT)).toBe(true);
    expect(sceneDescCharCount(SHORT)).toBeLessThan(48);
  });

  it('accepts multi-aspect empty scene desc', () => {
    expect(isThinSceneDesc(RICH)).toBe(false);
    expect(sceneDescCharCount(RICH)).toBeGreaterThanOrEqual(48);
  });

  it('validateScenes errors on thin rows', () => {
    const issues = validateScenes(`沈府后院三间屋：${SHORT}`);
    expect(issues.some((i) => i.level === 'err' && /过粗/.test(i.msg))).toBe(true);
  });

  it('validateScenes accepts rich rows', () => {
    const issues = validateScenes(`沈府后院三间屋：${RICH}｜道具：土灶、破缸`);
    expect(issues.some((i) => /过粗/.test(i.msg))).toBe(false);
  });
});


describe('scene polish overwrite contract', () => {
  it('auto-polish note: thin rows still flagged until overwritten', () => {
    // 前端仍标红；后端 /api/scenes/polish 与 extract 会覆写为富描述
    const issues = validateScenes('沈府后院三间屋·外间灶房：夜内，青砖地面，土灶余火微红｜道具：青砖');
    expect(issues.some((i) => /过粗/.test(i.msg))).toBe(true);
  });
});
