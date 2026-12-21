/* ══════════════════════════════════════════════════════════════════
   资产门闸（流水线）：角色/场景文本 → 定妆照 + 无人场景图 → 再批量出图
   · 与既有「每镜 asset_status=approved」门闸互补：本模块管「全局资产是否齐」
   · UI 在批量 zone2 前拦截；后端 /api/assets/readiness 可权威复核
   ══════════════════════════════════════════════════════════════════ */

export type AssetReadiness = {
  ready: boolean;
  charactersText: boolean;
  scenesText: boolean;
  charSheetCount: number;
  sceneSheetCount: number;
  charNames: number;
  sceneNames: number;
  blockers: string[];
  /** 建议下一步文案 */
  hint: string;
  /** 提示词直出：无角色/场景资产要求，批量出图可走纯画面提示词 */
  promptsOnly?: boolean;
};

function countSettingNames(raw: string): number {
  let n = 0;
  for (const line of String(raw || '').split(/\r?\n/)) {
    const t = line.trim();
    if (!t || t.startsWith('#') || t.startsWith('·') || t.startsWith('-') || t.startsWith('*')) continue;
    // 妆造子行跳过
    if (/^[·•\-]\s*\S+[:：]/.test(t)) continue;
    if (/[：:]/.test(t) || t.length <= 16) n += 1;
  }
  return n;
}


/** 无角色/场景文本且无定妆/场景图 → 提示词直出通道（用户直接导入分镜提示词） */
export function isPromptsOnlyMode(input: {
  characters?: string;
  scenes?: string;
  characterFiles?: string[];
  sceneFiles?: string[];
}): boolean {
  const chars = String(input.characters || '').trim();
  const scenes = String(input.scenes || '').trim();
  const cf = (input.characterFiles || []).filter(Boolean);
  const sf = (input.sceneFiles || []).filter(Boolean);
  return !chars && !scenes && cf.length === 0 && sf.length === 0;
}

export function computeAssetReadiness(input: {
  characters?: string;
  scenes?: string;
  characterFiles?: string[];
  sceneFiles?: string[];
  /** 若 false：只要求提取文本，不要求已出图（通道不可用时） */
  requireSheets?: boolean;
  /** 显式声明提示词直出（导入分镜提示词通道） */
  promptsOnly?: boolean;
}): AssetReadiness {
  const chars = String(input.characters || '').trim();
  const scenes = String(input.scenes || '').trim();
  const charFiles = (input.characterFiles || []).filter(Boolean);
  const sceneFiles = (input.sceneFiles || []).filter(Boolean);
  const requireSheets = input.requireSheets !== false;

  const charNames = countSettingNames(chars);
  const sceneNames = countSettingNames(scenes);
  const charactersText = charNames > 0;
  const scenesText = sceneNames > 0;
  const charSheetCount = charFiles.length;
  const sceneSheetCount = sceneFiles.length;

  // 磁盘已有定妆/场景图时，不因 settings 文本暂空误报「未提取」
  const charsOk = charactersText || charSheetCount > 0;
  const scenesOk = scenesText || sceneSheetCount > 0;

  const promptsOnly = input.promptsOnly === true || (
    !charactersText && !scenesText && charSheetCount === 0 && sceneSheetCount === 0
  );

  // 提示词直出：不要求角色/场景文本与定妆/场景图
  if (promptsOnly) {
    return {
      ready: true,
      charactersText: false,
      scenesText: false,
      charSheetCount: 0,
      sceneSheetCount: 0,
      charNames: 0,
      sceneNames: 0,
      blockers: [],
      promptsOnly: true,
      hint: '提示词直出通道：未配置角色/场景资产，批量出图仅按画面提示词（t2i）；有定妆/场景图时仍会自动挂参考',
    };
  }

  const blockers: string[] = [];
  if (!charsOk) blockers.push('尚未提取/填写角色设定');
  if (!scenesOk) blockers.push('尚未提取/填写场景设定');
  if (requireSheets) {
    if (charsOk && charSheetCount === 0) blockers.push('还没有定妆照（refs/character）');
    if (scenesOk && sceneSheetCount === 0) blockers.push('还没有无人场景图（refs/scene）');
  }

  const ready = blockers.length === 0;
  let hint = '资产已齐：可批量出图（仍须每镜「资产已批准」或单镜调试）';
  if (!ready) {
    hint = '请先：剧本确认 → 提取角色/场景 → 定妆照 + 无人场景图（设定页「一键」或开始原创开关）。若只导入了画面提示词、不需要定妆，请清空角色/场景设定以走直出通道。';
  } else if (charSheetCount > 0 || sceneSheetCount > 0) {
    hint = '资产已齐：生图/生视频将自动提交匹配的定妆照与无人场景图参考';
  }
  return {
    ready,
    charactersText: charsOk,
    scenesText: scenesOk,
    charSheetCount,
    sceneSheetCount,
    charNames: Math.max(charNames, charSheetCount),
    sceneNames: Math.max(sceneNames, sceneSheetCount),
    blockers,
    hint,
    promptsOnly: false,
  };
}

/** 批量出图前是否应拦截（2+ 镜）；提示词直出 / 单镜不拦 */
export function shouldBlockBatchZone2(
  ready: AssetReadiness,
  shotCount: number,
  opts?: { allowBypass?: boolean },
): boolean {
  if (shotCount <= 1) return false; // 单镜旁路，对齐后端 asset_approval_gate
  if (ready.promptsOnly) return false;
  if (opts?.allowBypass) return false;
  return !ready.ready;
}
