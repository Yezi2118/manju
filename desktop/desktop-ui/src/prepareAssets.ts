/* ══════════════════════════════════════════════════════════════════
   导入后资产准备：提取角色/场景 → 定妆照 + 无人场景图
   · 分镜画面提示词由 zone1（四轮 1+2+4）产出，本模块不重复拆镜
   · 场景图走后端 scenesheet（EMPTY / NO people）
   ══════════════════════════════════════════════════════════════════ */
import * as api from './api';

export type PrepareAssetsDeps = {
  script: string;
  drama_name?: string;
  genre?: string;
  custom_genre?: string;
  /** 是否覆盖已有 characters / scenes 文本（有旧内容时需调用方确认） */
  overwriteText?: boolean;
  /** 是否真的调出图（定妆/场景图）；false 时只提取文本设定 */
  generateImages?: boolean;
  /** 已有定妆/场景图时是否覆盖；默认 false（已生成则跳过，不阻挡后续绑定） */
  overwriteImages?: boolean;
  say?: (msg: string, level?: 'ok' | 'warn' | 'err' | 'info', ms?: number) => void;
  setSetting?: (k: string, v: unknown) => void;
  saveSettings?: () => Promise<void>;
  reloadRefLib?: () => Promise<void>;
};

export type PrepareAssetsResult = {
  ok: boolean;
  characters?: string;
  charCount?: number;
  scenes?: string;
  sceneCount?: number;
  sheetsMade?: number;
  sceneSheetsMade?: number;
  sheetsSkipped?: number;
  sceneSheetsSkipped?: number;
  autobound?: number;
  errors: string[];
};

export async function prepareAssetsAfterScript(deps: PrepareAssetsDeps): Promise<PrepareAssetsResult> {
  const errors: string[] = [];
  const say = deps.say || (() => undefined);
  const script = String(deps.script || '').trim();
  if (!script) {
    return { ok: false, errors: ['剧本为空'] };
  }

  let characters = '';
  let charCount = 0;
  let scenes = '';
  let sceneCount = 0;
  let sheetsMade = 0;
  let sceneSheetsMade = 0;
  let sheetsSkipped = 0;
  let sceneSheetsSkipped = 0;
  let autobound = 0;
  const overwriteImages = deps.overwriteImages === true;

  try {
    const r = await api.extractCharacters({
      script,
      drama_name: deps.drama_name || '',
      genre: deps.genre || '',
      custom_genre: deps.custom_genre || '',
    });
    if (r.ok && r.characters) {
      characters = r.characters;
      charCount = r.count || 0;
      deps.setSetting?.('characters', characters);
    } else {
      errors.push(r.error || '角色提取失败');
    }
  } catch (e) {
    errors.push('角色提取：' + ((e as Error).message || '未知错误'));
  }

  try {
    const r = await api.extractScenes({
      script,
      drama_name: deps.drama_name || '',
      genre: deps.genre || '',
      custom_genre: deps.custom_genre || '',
      apply_meta: true,
    });
    if (r.ok && r.scenes) {
      scenes = r.scenes;
      sceneCount = r.count || 0;
      deps.setSetting?.('scenes', scenes);
    } else {
      errors.push(r.error || '场景提取失败');
    }
  } catch (e) {
    errors.push('场景提取：' + ((e as Error).message || '未知错误'));
  }

  if (deps.generateImages) {
    try { await deps.saveSettings?.(); } catch { /* continue */ }

    if (characters.trim()) {
      try {
        const r = await api.generateCharacterSheets({ characters, overwrite: overwriteImages });
        const items = r.items || [];
        sheetsMade = items.filter((it) => !it.skipped).length;
        sheetsSkipped = items.filter((it) => it.skipped).length;
        for (const e of r.errors || []) {
          if (e.error) errors.push(`定妆 ${e.name || ''}: ${e.error.slice(0, 80)}`);
        }
        // 已有文件被跳过也算就绪，不因「未新生成」报失败
        if (!r.ok && sheetsMade === 0 && sheetsSkipped === 0) errors.push(r.error || '定妆照生成失败');
      } catch (e) {
        errors.push('定妆照：' + ((e as Error).message || '未知错误'));
      }
    }

    if (scenes.trim()) {
      try {
        const r = await api.generateSceneSheets({ scenes, overwrite: overwriteImages });
        const items = r.items || [];
        sceneSheetsMade = items.filter((it) => !it.skipped).length;
        sceneSheetsSkipped = items.filter((it) => it.skipped).length;
        for (const e of r.errors || []) {
          if (e.error) errors.push(`场景图 ${e.name || ''}: ${e.error.slice(0, 80)}`);
        }
        if (!r.ok && sceneSheetsMade === 0 && sceneSheetsSkipped === 0) errors.push(r.error || '场景图生成失败');
      } catch (e) {
        errors.push('场景图：' + ((e as Error).message || '未知错误'));
      }
    }

    try { await deps.reloadRefLib?.(); } catch { /* ignore */ }

    // 串行：定妆/场景图落盘后自动绑定到分镜 meta（有表才有意义）
    try {
      const ab = await api.refsAutobind({ overwrite: true });
      const b = ab?.bind;
      if (ab?.ok && b) {
        autobound = Number(b.bound_char || 0) + Number(b.bound_scene || 0);
      }
    } catch (e) {
      errors.push('自动绑定参考：' + ((e as Error).message || '未知错误'));
    }
  }

  const ok = charCount > 0 || sceneCount > 0 || sheetsMade > 0 || sceneSheetsMade > 0
    || sheetsSkipped > 0 || sceneSheetsSkipped > 0 || autobound > 0;
  const bits = [
    charCount ? `角色 ${charCount}` : '',
    sceneCount ? `场景 ${sceneCount}` : '',
    deps.generateImages
      ? (`定妆 ${sheetsMade}` + (sheetsSkipped ? `（跳过已有 ${sheetsSkipped}）` : ''))
      : '',
    deps.generateImages
      ? (`无人场景图 ${sceneSheetsMade}` + (sceneSheetsSkipped ? `（跳过已有 ${sceneSheetsSkipped}）` : ''))
      : '',
    autobound ? `绑定 ${autobound}` : '',
  ].filter(Boolean);
  say(
    bits.length
      ? `资产准备：${bits.join(' · ')}${errors.length ? `（部分失败 ${errors.length}）` : ''}`
      : (errors[0] || '资产准备无产出'),
    errors.length && !ok ? 'err' : (errors.length ? 'warn' : 'ok'),
    10000,
  );

  return {
    ok: ok || errors.length === 0,
    characters, charCount, scenes, sceneCount,
    sheetsMade, sceneSheetsMade, sheetsSkipped, sceneSheetsSkipped, autobound, errors,
  };
}
