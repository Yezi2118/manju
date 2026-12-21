/* 角色 / 场景设定格式校验与轻量清洗（前端；与后端 scenesheet.sanitize 语义对齐） */
export type FormatIssue = { level: 'warn' | 'err'; msg: string };

const DIALOGUE_SEG = /^[\u4e00-\u9fffA-Za-z0-9_]{1,12}\s*[：:].+/;
const ENV_HINT = /(巷|门|院|屋|墙|砖|石|雨|夜|灯|轿|帘|桌|床|灶|窗|瓦|檐|缸|苔|光|影|陈设|空镜|无人)/;

/** 是否像「角色名：台词」对白段（非场景环境） */
export function looksLikeDialogueSegment(s: string): boolean {
  const t = String(s || '').trim();
  if (!t) return false;
  if (!DIALOGUE_SEG.test(t)) return false;
  const head = t.split(/[：:]/, 1)[0].trim();
  if (/^(场景|地点|环境|道具|场景名|布局|建筑|结构|材质|表面|光照|光线|时段|时间|陈设|氛围|色调|天气|空间)/.test(head)) return false;
  // 环境名很少是 2~4 字常见人名式且后跟口语
  if (ENV_HINT.test(t) && !/[。！？!?]$/.test(t) && t.length < 40) return false;
  return true;
}

/** 清洗场景描述：按 ；; 切段，丢掉对白段 */
export function sanitizeSceneDesc(desc: string): string {
  const parts = String(desc || '').split(/[；;]+/);
  const kept: string[] = [];
  for (let p of parts) {
    p = p.trim().replace(/^[。．.\s]+|[。．.\s]+$/g, '');
    if (!p) continue;
    if (looksLikeDialogueSegment(p)) continue;
    if (/[\u4e00-\u9fff]{2,8}\s*[：:][^：:]{2,}/.test(p)) {
      const head = p.split(/[：:]/, 1)[0].trim();
      if (head.length >= 1 && head.length <= 8 && !/(场景|地点|环境|道具|布局|建筑|结构|材质|表面|光照|光线|时段|时间|陈设|氛围|色调|天气|空间)/.test(head)) {
        continue;
      }
    }
    kept.push(p);
  }
  return kept.join('；').replace(/[；;]{2,}/g, '；').replace(/^[；;]+|[；;]+$/g, '');
}

/** 清洗整段场景设定文本 */
export function sanitizeScenesText(text: string): string {
  const out: string[] = [];
  for (const raw of String(text || '').split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    const idx = line.search(/[：:]/);
    if (idx < 0) {
      if (line.length <= 16) out.push(line);
      continue;
    }
    const name = line.slice(0, idx).trim().replace(/\s+/g, '');
    let rest = line.slice(idx + 1).trim();
    let propsTail = '';
    const pm = rest.match(/[｜|]\s*道具\s*[：:](.*)$/);
    if (pm) {
      propsTail = '｜道具：' + pm[1].trim();
      rest = rest.slice(0, pm.index).trim();
    }
    const desc = sanitizeSceneDesc(rest);
    if (!name || name.length > 16) continue;
    if (desc) out.push(`${name}：${desc}${propsTail}`);
    else if (propsTail) out.push(`${name}：${propsTail.replace(/^｜/, '')}`);
    else out.push(name);
  }
  return out.join('\n');
}



/** 角色描写是否像被截断（停在「眉」「发」等词根） */
export function isTruncatedCharacterDesc(desc: string): boolean {
  const s = String(desc || '').trim().replace(/[。．.;；,，、\s]+$/g, '');
  if (!s) return true;
  if (s.length < 12) return true;
  if (/(眉眼|眉毛|秀眉|长眉|凤眼|杏眼|黑发|发髻|嫁衣|盖头|布鞋|长袍)$/.test(s)) return false;
  if (/[，,、]\s*[\u4e00-\u9fff]{1,2}$/.test(s)) return true;
  if (/(?:眉|眼|发|髻|衣|裙|袍|脸|肩)$/.test(s) && s.length < 48) return true;
  return false;
}

export type CharacterFields = {
  age: string; body: string; face: string; hair: string; outfit: string;
};

/** 轻量结构化抽取（与后端 structure_look_fields 对齐，供 UI 提示） */
export function structureCharacterFields(desc: string): CharacterFields {
  const s = String(desc || '');
  const pick = (re: RegExp) => {
    const m = s.match(re);
    return m ? m[1].trim() : '';
  };
  return {
    age: pick(/((?:\d{1,2}|[一二三四五六七八九十两]{1,3})\s*岁(?:上下|左右)?|二十岁上下|年轻女子|少年|少女|中年|老年)/),
    body: pick(/((?:身形|体态|身材|体型)[^，,；;。]{2,24}|清瘦利落|肩背挺直)/),
    face: pick(/((?:面庞|五官|眉眼)[^，,；;。]{1,24})/),
    hair: pick(/((?:黑发|长发|短发|发髻|高髻|头饰|发饰)[^，,；;。]{0,20})/),
    outfit: pick(/([^，,；;。]{0,10}(?:嫁衣|盖头|斗篷|长袍|布裙|布鞋|汉服|袄裙|衣衫|粗布|布衣|短打|铠甲|战袍|披风|绣鞋|草鞋|鞋履|配饰|襦裙|短褐|装束|服装|袍|衫|裙|袄|褂|履|靴)[^，,；;。]{0,28})/),
  };
}


/** 角色描写是否含真实服装/装备（「未提及」不算） */
export function hasClothingSegment(desc: string): boolean {
  const s = String(desc || '').trim();
  if (!s) return false;
  if (/(服装|装备|鞋履|配饰|装束).{0,8}未提及|未提及.{0,6}(服装|装备|鞋履|配饰)/.test(s)) {
    const stripped = s.replace(/[^，,；;。]{0,12}未提及(?:（[^）]*）)?/g, '');
    if (!/(嫁衣|盖头|斗篷|长袍|布裙|布鞋|汉服|袄裙|衣衫|粗布|布衣|短打|铠甲|战袍|披风|绣鞋|草鞋|鞋履|配饰|襦裙|短褐|装束|着装|身着|袍|衫|裙|袄|褂|履|靴)/.test(stripped)) {
      return false;
    }
  }
  const f = structureCharacterFields(s);
  if (f.outfit && !/未提及/.test(f.outfit)) return true;
  if (/(嫁衣|盖头|斗篷|长袍|布裙|布鞋|汉服|袄裙|衣衫|粗布|布衣|短打|铠甲|战袍|披风|绣鞋|草鞋|鞋履|配饰|襦裙|短褐|装束|着装|身着|服装|装备|袍|衫|裙|袄|褂|履|靴)/.test(s)
      && !/(服装|装备).{0,8}未提及/.test(s)) {
    return true;
  }
  // 有具体服装词（非未提及占位）
  if (/(嫁衣|盖头|斗篷|长袍|布裙|布鞋|汉服|袄裙|衣衫|棉袄|长衫|粗布|布衣|短打|铠甲|战袍|披风|绣鞋|草鞋|襦裙|短褐)/.test(s)) {
    return true;
  }
  return false;
}

export function validateCharacters(text: string): FormatIssue[] {
  const issues: FormatIssue[] = [];
  const lines = String(text || '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  if (!lines.length) return issues;
  let bad = 0;
  for (const line of lines) {
    if (!/[：:]/.test(line)) {
      bad += 1;
      continue;
    }
    const name = line.split(/[：:]/, 1)[0].trim();
    if (!name || name.length > 16) bad += 1;
  }
  if (bad) {
    issues.push({
      level: 'warn',
      msg: `有 ${bad} 行不像「名字：外貌描述」。请每行一个角色，用中文冒号分隔。`,
    });
  }
  const truncNames: string[] = [];
  const thinNames: string[] = [];
  for (const line of lines) {
    if (/^[·\-\*]\s*/.test(line)) continue; // 妆造子行
    if (!/[：:]/.test(line)) continue;
    const name = line.split(/[：:]/, 1)[0].trim();
    const desc = line.slice(line.search(/[：:]/) + 1).trim();
    if (!name || !desc) continue;
    if (isTruncatedCharacterDesc(desc)) truncNames.push(name);
    else {
      const f = structureCharacterFields(desc);
      const filled = [f.age, f.body, f.face, f.hair, f.outfit].filter(Boolean).length;
      if (filled < 3 && desc.length < 36) thinNames.push(name);
    }
  }
  const noClothNames: string[] = [];
  for (const line of lines) {
    if (/^[·\-\*]\s*/.test(line)) {
      // era subline
      const m = line.match(/^[·\-\*]\s*([^：:]{1,16})\s*[：:]\s*(.+)$/);
      if (m && !hasClothingSegment(m[2])) {
        // attach to previous main name if any — show era tag
        noClothNames.push(`·${m[1].trim()}`);
      }
      continue;
    }
    if (!/[：:]/.test(line)) continue;
    const name = line.split(/[：:]/, 1)[0].trim();
    const desc = line.slice(line.search(/[：:]/) + 1).trim();
    if (!name || !desc) continue;
    if (isTruncatedCharacterDesc(desc)) continue;
    if (!hasClothingSegment(desc)) noClothNames.push(name);
  }
  if (truncNames.length) {
    issues.push({
      level: 'err',
      msg: `角色描写疑似截断（停在半句）：${truncNames.join('、')}。请补全「年龄/体态/五官/发型/服装装备」或重新「从剧本提取」。`,
    });
  }
  if (noClothNames.length) {
    issues.push({
      level: 'err',
      msg: `角色描写缺少服装/装备：${noClothNames.join('、')}。定妆照必须含服装；请补「服装装备…」或重新「从剧本提取」。`,
    });
  } else if (thinNames.length) {
    issues.push({
      level: 'warn',
      msg: `角色描写偏短，建议补五官/发型/服装装备：${thinNames.join('、')}。`,
    });
  }
  return issues;
}


/** 场景核心描述字数（去掉道具后缀，计汉字/字母数字） */
export function sceneDescCharCount(desc: string): number {
  let core = String(desc || '');
  const pm = core.match(/[｜|]\s*道具\s*[：:](.*)$/);
  if (pm && pm.index != null) core = core.slice(0, pm.index);
  core = sanitizeSceneDesc(core);
  return (core.match(/[\u4e00-\u9fffA-Za-z0-9]/g) || []).length;
}

const SCENE_ASPECT = /(布局|建筑|结构|材质|青砖|灰瓦|夯土|光照|月光|余火|夜|日|晨|昏|陈设|土灶|破缸|案几|花轿|氛围|色调|压抑|阴冷)/;

/** 场景描述是否过粗（<48 字或维度不足） */
export function isThinSceneDesc(desc: string, minChars = 48, minAspects = 3): boolean {
  const core = sanitizeSceneDesc(String(desc || '').replace(/[｜|]\s*道具\s*[：:].*$/, ''));
  if (!core) return true;
  if (sceneDescCharCount(core) < minChars) return true;
  const hits = SCENE_ASPECT.test(core)
    ? new Set((core.match(/(布局|建筑|结构|材质|青砖|灰瓦|夯土|光照|月光|余火|夜|日|晨|昏|陈设|土灶|破缸|案几|花轿|氛围|色调|压抑|阴冷)/g) || []).map((x) => {
        if (/布局|建筑|结构/.test(x)) return 'layout';
        if (/材质|青砖|灰瓦|夯土/.test(x)) return 'material';
        if (/光照|月光|余火/.test(x)) return 'light';
        if (/夜|日|晨|昏/.test(x)) return 'time';
        if (/陈设|土灶|破缸|案几|花轿/.test(x)) return 'props';
        return 'mood';
      }))
    : new Set<string>();
  // recount aspects more reliably
  const aspects = new Set<string>();
  if (/(布局|建筑|结构|排开|三间|厢房|屋檐|窗棂|廊|巷|院)/.test(core)) aspects.add('layout');
  if (/(材质|青砖|灰瓦|夯土|木|石|泥|漆|锈|苔|潮湿|剥落|斑驳)/.test(core)) aspects.add('material');
  if (/(光照|光线|月光|日光|烛|灯笼|余火|冷光|暖光|斜入|阴影)/.test(core)) aspects.add('light');
  if (/(夜|日|晨|昏|晚|凌晨|黄昏|清晨|傍晚|雨夜)/.test(core)) aspects.add('time');
  if (/(陈设|道具|土灶|灶台|破缸|案几|桌案|花轿|灯笼|草堆)/.test(core)) aspects.add('props');
  if (/(氛围|色调|压抑|阴冷|死气|清冷|破败|荒凉)/.test(core)) aspects.add('mood');
  void hits;
  return aspects.size < minAspects;
}

export function validateScenes(text: string): FormatIssue[] {
  const issues: FormatIssue[] = [];
  const raw = String(text || '').trim();
  if (!raw) return issues;
  const lines = raw.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  let dialogueHits = 0;
  let formatBad = 0;
  for (const line of lines) {
    const idx = line.search(/[：:]/);
    if (idx < 0) {
      if (line.length > 16) formatBad += 1;
      continue;
    }
    const rest = line.slice(idx + 1);
    const segs = rest.split(/[；;]+/);
    for (const seg of segs) {
      if (looksLikeDialogueSegment(seg.trim())) dialogueHits += 1;
    }
    // 整行塞了多段「人名：台词」
    const nameHits = (rest.match(/[\u4e00-\u9fff]{2,8}\s*[：:]/g) || []).length;
    if (nameHits >= 2) dialogueHits += nameHits - 1;
  }
  if (dialogueHits > 0) {
    issues.push({
      level: 'err',
      msg: `场景设定里混入了约 ${dialogueHits} 段对白/台词。场景只写环境与道具，请点「清掉对白」或重新「从剧本提取」。`,
    });
  }
  if (formatBad) {
    issues.push({
      level: 'warn',
      msg: `有 ${formatBad} 行缺少「场景名：环境描述」格式。`,
    });
  }
  const thinNames: string[] = [];
  for (const line of lines) {
    const idx = line.search(/[：:]/);
    if (idx < 0) continue;
    const name = line.slice(0, idx).trim().replace(/\s+/g, '');
    const rest = line.slice(idx + 1);
    if (name && isThinSceneDesc(rest)) thinNames.push(name);
  }
  if (thinNames.length) {
    issues.push({
      level: 'err',
      msg: `场景描述过粗（需布局/材质/光照时段/陈设/氛围，约 48 字以上）：${thinNames.join('、')}。请重提或手补后再生成无人场景图。`,
    });
  }
  return issues;
}



/* ── 多时空妆造（数据模型 / 解析钩子）──────────────────────────────
   主行：名字：基础外貌
   子行：·出嫁：红嫁衣… / - 逃亡：斗篷…
   提取/定妆仍以主 desc 为主；looks 留给后续一等公民 UI。
   ─────────────────────────────────────────────────────────────── */
export type CharacterLook = { era: string; desc: string };
export type CharacterWithLooks = { name: string; desc: string; looks: CharacterLook[] };

const LOOK_SUB = /^\s*[·•\-]\s*([^：:]{1,16})\s*[：:]\s*(.+?)\s*$/;

export function parseCharacterLooks(text: string): CharacterWithLooks[] {
  const out: CharacterWithLooks[] = [];
  let cur: CharacterWithLooks | null = null;
  for (const raw of String(text || '').split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    const sub = line.match(LOOK_SUB);
    if (sub && cur) {
      const era = sub[1].trim();
      const desc = sub[2].trim();
      if (era && desc) cur.looks.push({ era, desc });
      continue;
    }
    const m = line.match(/^([^：:]{1,16})\s*[：:]\s*(.+)$/);
    if (!m) continue;
    const name = m[1].trim();
    const desc = m[2].trim();
    if (!name || !desc) continue;
    cur = { name, desc, looks: [] };
    out.push(cur);
  }
  return out;
}

export function formatCharacterWithLooks(list: CharacterWithLooks[]): string {
  const lines: string[] = [];
  for (const c of list || []) {
    if (!c?.name) continue;
    lines.push(`${c.name}：${c.desc || ''}`.replace(/：\s*$/, '：'));
    for (const lk of c.looks || []) {
      if (!lk?.era) continue;
      lines.push(`·${lk.era}：${lk.desc || ''}`);
    }
  }
  return lines.join('\n');
}

export function scenesHaveDialogue(text: string): boolean {
  return validateScenes(text).some((i) => i.level === 'err');
}
