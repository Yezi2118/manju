/* ══════════════════════════════════════════════════════════════════
   剧本与设定（原「剧本」页 + 原「基本设定」页 合并）
   · 上：剧本 / 小说（粘贴 或 拖拽 .txt/.md/.docx/.pdf，字数统计，执行「剧本 → 分镜表」）
   · 中：基本设定（剧名 / 题材 / 平台 / 目标镜数 / 60 秒节奏档）
   · 下：角色设定
   ⭐ 合并理由：这三块是**同一个动作的前后步** —— 先定好剧名题材角色，
      再粘剧本、点拆镜。拆开成两页会逼用户在两个菜单间来回跳。
   ⭐ 节奏档把「镜数」与「每镜时长」绑在一起 —— 但真正的时长杠杆是**台词字数**
      （成片每镜时长 = 该镜配音音频长度），所以这里同时给出按当前台词估算的秒数。
   ⚠️ 输出根目录**不在这里** —— 它归「输出设定」页，避免两处重复编辑同一字段。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Banner, Button, Card, Input, InputNumber, Select, Tag, TextArea, Typography,
} from '@douyinfe/semi-ui';
import { IconDelete, IconFile, IconPlay } from '@douyinfe/semi-icons';
import * as api from '../api';
import { useApp } from '../store/AppContext';
import { useRunner } from '../hooks/useRunner';
import { Field, FieldGrid, SectionCard } from '../components/Field';
import { PACE_PRESETS, genreSettingPatch, isCustomGenre } from '../store/fields';
import {
  sanitizeScenesText, validateCharacters, validateScenes, scenesHaveDialogue, isThinSceneDesc,
  parseCharacterLooks,
} from '../scriptFormat';
import {
  SCRIPT_FILE_ACCEPT,
  ingestScriptFiles,
  isAcceptedScriptExt,
  extOf,
} from '../scriptIngest';
import { prepareAssetsAfterScript } from '../prepareAssets';
import { ScriptSummaryModal } from '../components/ScriptSummaryModal';

/* ══════════════════════════════════════════════════════════════════
   提取结果合并（修复「从剧本提取整字段覆盖」的数据丢失）：
   · 同名角色的行**保留用户手改版**（性别前缀、妆造 ·时空 子行都在）
   · 剧本里已不存在的角色 → 移除（换剧本时清掉旧剧残留）
   · 提取出而当前没有的 → 新增
   ══════════════════════════════════════════════════════════════════ */
function mergeSettingBlocks(oldText: string, freshText: string): {
  text: string; kept: number; added: number; dropped: string[];
} {
  const nameOf = (line: string): string => {
    const m = /^([^：:]{1,24})[：:]/.exec(line.trim());
    return (m ? m[1] : line.trim().split(/\s+/)[0] || '').trim();
  };
  const toBlocks = (text: string): { name: string; lines: string[] }[] => {
    const out: { name: string; lines: string[] }[] = [];
    for (const raw of String(text || '').split(/\r?\n/)) {
      const line = raw.trim();
      if (!line) continue;
      if (/^[·•]/.test(line) && out.length) out[out.length - 1].lines.push(line);
      else out.push({ name: nameOf(line), lines: [line] });
    }
    return out;
  };
  const oldBlocks = toBlocks(oldText);
  const freshBlocks = toBlocks(freshText);
  const oldByName = new Map(oldBlocks.map((b) => [b.name, b]));
  const freshNames = new Set(freshBlocks.map((b) => b.name));
  const kept: string[] = [];
  let nKept = 0;
  for (const b of freshBlocks) {
    const o = oldByName.get(b.name);
    if (o && o.lines.join('\n').trim()) {
      kept.push(o.lines.join('\n'));
      nKept += 1;
    } else {
      kept.push(b.lines.join('\n'));
    }
  }
  const dropped = oldBlocks
    .filter((b) => !freshNames.has(b.name))
    .map((b) => b.name);
  return { text: kept.join('\n'), kept: nKept, added: freshBlocks.length - nKept, dropped };
}
import { syncAtRefsInShots } from '../assetSync';
import { injectAtRefsInShots } from '../shotAtBind';
import { computeAssetReadiness } from '../assetGate';
import { PipelineStrip } from '../components/PipelineStrip';
import { pipelineStepNavTarget, sizeToImgAspect, type PipelineStepId } from '../pipelineFlow';
import { requestPage, setOpenImport, setAwaitShotPromptPreview, setOpenShotPromptPreview, dismissShotPromptPreview } from '../layout/pages';
import { AssetSheetGallery } from '../components/AssetSheetGallery';
import { SIZE_OPTIONS } from '../store/fields';

const { Text } = Typography;

export function ScriptSetupPage({ onGotoStoryboard, intent = 'default' }: {
  onGotoStoryboard: () => void;
  /** assets: settings global-assets focuses character/scene, not shot preview */
  intent?: 'default' | 'assets';
}) {
  const {
    boot, settings, setSetting, patchSettings, say,
    shots, shotsDirty, persistShots, busy, episodeDir,
    saveSettings, reloadRefLib, reloadShots, replaceShots, refLib,
  } = useApp();
  const [impactInfo, setImpactInfo] = useState<{ count: number; shots: number[] } | null>(null);

  const { run } = useRunner();
  const P = boot?.presets;
  const cps = boot?.cps || 4.5;

  const [hot, setHot] = useState(false);
  const [reading, setReading] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [sheeting, setSheeting] = useState(false);
  const [sceneSheeting, setSceneSheeting] = useState(false);
  const [extractingScenes, setExtractingScenes] = useState(false);
  /** 设定页「替换当前集剧本」次入口：默认收起，避免与开始原创主路径混淆 */
  const [replaceOpen, setReplaceOpen] = useState(false);
  const [multiviewing, setMultiviewing] = useState(false);
  const [preparingAssets, setPreparingAssets] = useState(false);
  const [summaryOpen, setSummaryOpen] = useState(false);
  const [pendingScript, setPendingScript] = useState('');
  const [syncingRefs, setSyncingRefs] = useState(false);
  const [injectingRefs, setInjectingRefs] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const dismissPreviewForAssetGen = useCallback(() => {
    dismissShotPromptPreview({ clearAwait: !busy });
  }, [busy]);

  useEffect(() => {
    if (intent !== 'assets') return;
    dismissPreviewForAssetGen();
    // 打开定妆页时再拉一次素材库，避免 boot 时 refLib 为空或换集后缩略图不刷新
    try { void reloadRefLib(); } catch { /* */ }
    const timer = window.setTimeout(() => {
      document.getElementById('drama-setup-characters')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 80);
    return () => window.clearTimeout(timer);
    // 只在进入资产/定妆页时关预览；不要因 busy 变化把用户刚打开的预览关掉
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [intent]);

  /** ⭐ 从剧本自动提取角色，**合并**进「角色设定」（不再整字段覆盖）。
   *  换剧本后旧角色不会自动清掉 —— 它们会被整段拼进拆镜提示词，
   *  于是新剧本里写着「沈知微」，模型却被告知「苏晚、陆砚舟」。
   *  合并规则：同名角色保留用户手改版（性别/妆造不丢）；
   *  剧本里已不存在的角色移除；新角色补充。 */
  const handleExtract = useCallback(async () => {
    setExtracting(true);
    try {
      const r = await api.extractCharacters({
        script: String(settings.script ?? ''),
        drama_name: String(settings.drama_name ?? ''),
        genre: String(settings.genre ?? ''),
        custom_genre: String(settings.custom_genre ?? ''),
      });
      if (!r.ok || !r.characters) {
        say(r.error || '没能从剧本里提取出角色', 'err', 9000);
        return;
      }
      const merged = mergeSettingBlocks(String(settings.characters ?? ''), String(r.characters));
      setSetting('characters', merged.text);
      const trunc = (r as { truncated?: string[]; warning?: string }).truncated || [];
      const warn = (r as { warning?: string }).warning;
      const mergeMsg = `合并结果：保留手改 ${merged.kept} 个，新增 ${merged.added} 个`
        + (merged.dropped.length ? `，移除已不属于本剧本的：${merged.dropped.join('、')}` : '');
      if (trunc.length || warn) {
        say(`${mergeMsg}。${warn || `${trunc.join('、')} 描写疑似截断，请补全`}`, 'warn', 12000);
      } else {
        say(`${mergeMsg}。请快速核对`, 'ok', 8000);
      }
    } catch (e) {
      say('提取失败：' + ((e as Error).message || '未知错误'), 'err', 8000);
    } finally {
      setExtracting(false);
    }
  }, [settings.characters, settings.script, settings.drama_name,
      settings.genre, settings.custom_genre, setSetting, say]);

  /** 按角色设定一键生成定妆照 → 落盘剧集 character/，并刷新素材库。
   *  生成前先 flush 设置，避免 textarea 未落盘时后端仍读旧 characters。 */
  const handleGenerateSheets = useCallback(async () => {
    const text = String(settings.characters ?? '').trim();
    if (!text) {
      say('请先填写角色设定（格式「名字：外貌描述」，每行一个）', 'warn');
      return;
    }
    if (!window.confirm(
      '将按当前角色设定生成定妆照（走当前出图通道：豆包/即梦/Liblib/直连走官方 API，不经过仙宫云）。\n'
      + '已有同名文件会覆盖。继续吗？')) {
      return;
    }
    dismissPreviewForAssetGen();
    setSheeting(true);
    try {
      try { await saveSettings(); } catch { /* 仍继续，后端可读 body.characters */ }
      const r = await api.generateCharacterSheets({
        characters: text,
        overwrite: true,
      });
      const items = r.items || [];
      const errs = r.errors || [];
      const made = items.filter((it) => !it.skipped).length;
      const skipped = items.filter((it) => it.skipped).length;
      if (!r.ok && items.length === 0) {
        say(r.error || (errs[0] && errs[0].error) || '定妆照生成失败', 'err', 12000);
        return;
      }
      let msg = `定妆照：新生成 ${made} 张`;
      if (skipped) msg += `，跳过 ${skipped} 张`;
      if (errs.length) msg += `，失败 ${errs.length}：${errs.map((e) => (e.name || '') + (e.error ? '(' + e.error.slice(0, 60) + ')' : '')).join('；')}`;
      say(msg, errs.length && made === 0 ? 'err' : (errs.length ? 'warn' : 'ok'), 12000);
      try { await reloadRefLib(); } catch { /* ignore */ }
      // 定妆重生 → 清旧绑定并以最新 PNG 重挂分镜参考（后端已 invalidate+rebind；前端再强制一次）
      if (made > 0) {
        try {
          const ab = await api.refsAutobind({ overwrite: true });
          const b = ab?.bind;
          const n = Number(b?.bound_char || 0) + Number(b?.bound_scene || 0);
          if (ab?.ok) say(`已按新定妆重绑分镜参考 ${n} 处`, 'ok', 6000);
        } catch { /* ignore */ }
        try { await reloadShots?.({ silent: true, force: true } as never); } catch { /* optional */ }
        try { await reloadRefLib(); } catch { /* ignore */ }
      }
    } catch (e) {
      say('定妆照生成失败：' + ((e as Error).message || '未知错误'), 'err', 12000);
    } finally {
      setSheeting(false);
    }
  }, [settings.characters, saveSettings, reloadRefLib, reloadShots, say, dismissPreviewForAssetGen]);

  /** P1-4：opt-in 多视图 turnaround → refs/character/<名>_mv/。
   *  不替代「生成定妆照」；建议先有单视图定妆作参考（use_sheet_ref）。 */
  const handleGenerateMultiview = useCallback(async () => {
    const textChars = String(settings.characters ?? '').trim();
    if (!textChars) {
      say('请先填写角色设定（格式「名字：外貌描述」，每行一个）', 'warn');
      return;
    }
    if (!window.confirm(
      '将按当前角色设定生成多视图（三视图 turnaround，opt-in）。\n'
      + '走当前出图通道；若已有定妆照会尽量用作参考锁外形。\n'
      + '落盘到 refs/character/<角色>_mv/。已有文件会覆盖。继续吗？')) {
      return;
    }
    setMultiviewing(true);
    try {
      try { await saveSettings(); } catch { /* 仍继续 */ }
      const r = await api.generateCharacterMultiview({
        characters: textChars,
        overwrite: true,
        view_mode: '三视图（正/侧/背）',
        use_sheet_ref: true,
      });
      const items = r.items || [];
      const errs = r.errors || [];
      const made = items.filter((it) => !it.skipped).length;
      const skipped = items.filter((it) => it.skipped).length;
      if (!r.ok && items.length === 0) {
        say(r.error || (errs[0] && errs[0].error) || '多视图生成失败', 'err', 12000);
        return;
      }
      let msg = `多视图：新生成 ${made} 张`;
      if (skipped) msg += `，跳过 ${skipped} 张`;
      if (r.view_mode) msg += `（${r.view_mode}）`;
      if (errs.length) msg += `，失败 ${errs.length}：${errs.map((e) => (e.name || '') + (e.error ? '(' + e.error.slice(0, 60) + ')' : '')).join('；')}`;
      say(msg, errs.length && made === 0 ? 'err' : (errs.length ? 'warn' : 'ok'), 12000);
      try { await reloadRefLib(); } catch { /* ignore */ }
    } catch (e) {
      say('多视图生成失败：' + ((e as Error).message || '未知错误'), 'err', 12000);
    } finally {
      setMultiviewing(false);
    }
  }, [settings.characters, saveSettings, reloadRefLib, say]);

  /** P1-3：从剧本提取场景 + 轻量道具槽，**合并**进「场景设定」。 */
  const handleExtractScenes = useCallback(async () => {
    const script = String(settings.script ?? '').trim();
    if (!script) {
      say('请先粘贴或上传剧本', 'warn');
      return;
    }
    setExtractingScenes(true);
    try {
      const r = await api.extractScenes({
        script,
        drama_name: String(settings.drama_name ?? ''),
        genre: String(settings.genre ?? ''),
        custom_genre: String(settings.custom_genre ?? ''),
        apply_meta: true,
      });
      if (!r.ok || !r.scenes) {
        say(r.error || '没能从剧本里提取出场景', 'err', 10000);
        return;
      }
      const merged = mergeSettingBlocks(
        String(settings.scenes ?? ''),
        sanitizeScenesText(r.scenes));
      setSetting('scenes', merged.text);
      const propN = (r.props || []).length;
      const mergeMsg = `合并结果：保留手改 ${merged.kept} 个，新增 ${merged.added} 个`
        + (merged.dropped.length ? `，移除已不属于本剧本的：${merged.dropped.join('、')}` : '');
      let msg = mergeMsg;
      if (propN) msg += `，道具槽 ${propN}：${(r.props || []).slice(0, 6).join('、')}`;
      if ((r.polished || []).length) msg += `，已自动加细 ${(r.polished || []).length} 条`;
      if (r.warning) msg += `（${r.warning}）`;
      else if (r.llm_warning) msg += `（${r.llm_warning}）`;
      if (r.used_llm === false) msg += '（场标解析）';
      say(msg + '。记得检查后点「生成场景图」。', 'ok', 12000);
    } catch (e) {
      say('提取场景失败：' + ((e as Error).message || '未知错误'), 'err', 10000);
    } finally {
      setExtractingScenes(false);
    }
  }, [settings.scenes, settings.script, settings.drama_name, settings.genre, settings.custom_genre, setSetting, say]);

  /** 过粗场景 → 小云雀五段空镜板自动加细（不调 LLM，强制覆写） */
  const handlePolishScenes = useCallback(async () => {
    const text = String(settings.scenes ?? '').trim();
    if (!text) {
      say('请先填写或提取场景设定', 'warn');
      return;
    }
    setExtractingScenes(true);
    try {
      const r = await api.polishScenes({ scenes: text, force: false });
      if (!r.ok || !r.scenes) {
        say(r.error || '场景加细失败', 'err', 8000);
        return;
      }
      setSetting('scenes', sanitizeScenesText(r.scenes));
      const n = (r.polished || []).length;
      say(
        n
          ? `已自动加细 ${n} 个场景（小云雀空镜板）。请确认后点「生成场景图」。`
          : (r.warning || '当前描述已够细'),
        'ok',
        9000,
      );
    } catch (e) {
      say('场景加细失败：' + ((e as Error).message || '未知错误'), 'err', 8000);
    } finally {
      setExtractingScenes(false);
    }
  }, [settings.scenes, setSetting, say]);

  /** 按场景设定一键生成场景图 → 落盘剧集 refs/scene/，并刷新素材库。 */
  const handleGenerateScenes = useCallback(async () => {
    const text = String(settings.scenes ?? '').trim();
    if (!text) {
      say('请先填写场景设定（格式「场景名：环境描述」，每行一个）', 'warn');
      return;
    }
    if (scenesHaveDialogue(text)) {
      say('场景设定里混入了对白，已拦截生成。请先点「清掉对白」或重新「从剧本提取」。', 'warn', 8000);
      return;
    }
    const thinScenes = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean).filter((line) => {
      const i = line.search(/[：:]/);
      if (i < 0) return false;
      return isThinSceneDesc(line.slice(i + 1));
    });
    if (thinScenes.length) {
      // 后端会按小云雀标准自动加细；这里只提示，不拦截
      say(`检测到 ${thinScenes.length} 条场景偏粗，生成前将自动加细为空镜板。`, 'warn', 6000);
    }
    if (!window.confirm(
      '将按当前场景设定生成场景图（走当前出图通道，remote 时用仙宫云）。\n'
      + '已有同名文件会覆盖。继续吗？')) {
      return;
    }
    dismissPreviewForAssetGen();
    setSceneSheeting(true);
    try {
      try { await saveSettings(); } catch { /* 仍继续 */ }
      const r = await api.generateSceneSheets({
        scenes: text,
        overwrite: true,
      });
      const items = r.items || [];
      const errs = r.errors || [];
      const made = items.filter((it) => !it.skipped).length;
      const skipped = items.filter((it) => it.skipped).length;
      if (!r.ok && items.length === 0) {
        say(r.error || (errs[0] && errs[0].error) || '场景图生成失败', 'err', 12000);
        return;
      }
      let msg = `场景图：新生成 ${made} 张`;
      if (skipped) msg += `，跳过 ${skipped} 张`;
      if (errs.length) msg += `，失败 ${errs.length}：${errs.map((e) => (e.name || '') + (e.error ? '(' + e.error.slice(0, 60) + ')' : '')).join('；')}`;
      say(msg, errs.length && made === 0 ? 'err' : (errs.length ? 'warn' : 'ok'), 12000);
      if (r.scenes) {
        setSetting('scenes', sanitizeScenesText(r.scenes));
      }
      try { await reloadRefLib(); } catch { /* ignore */ }
    } catch (e) {
      say('场景图生成失败：' + ((e as Error).message || '未知错误'), 'err', 12000);
    } finally {
      setSceneSheeting(false);
    }
  }, [settings.scenes, saveSettings, reloadRefLib, say, setSetting, dismissPreviewForAssetGen]);



  const script = String(settings.script ?? '');
  const chars = script.length;
  const n = Number(settings.shots) || 0;

  const lengthHint = useMemo(() => {
    if (chars === 0) return { text: '还没输入内容', color: 'grey' as const };
    if (chars < 300) return { text: '偏短，分镜可能不够展开', color: 'orange' as const };
    if (chars > 20000) return { text: '很长，建议分批（一次 1~3 章）', color: 'orange' as const };
    return { text: '长度合适', color: 'green' as const };
  }, [chars]);

  /** 按当前台词估算一集秒数（成片每镜时长 = 该镜配音音频长度） */
  const estSeconds = useMemo(() => shots.reduce((acc, s) => {
    const c = String(s.dialogue || '').replace(/\s/g, '').length;
    return acc + Math.max(1.2, c / cps + 0.6);
  }, 0), [shots, cps]);

  const hasDialogue = shots.some((s) => String(s.dialogue || '').trim());

  const applyPace = (n2: number, per: number, label: string) => {
    setSetting('shots', n2);
    say(`已设为「${label}」：${n2} 镜，每镜约 ${per} 秒 → 一集约 60 秒`, 'ok', 5000);
  };

  const genreValue = String(settings.genre ?? '');
  const customGenre = String(settings.custom_genre ?? '');
  /* ⚠️ 判定逻辑见 fields.ts 的 isCustomGenre —— 必须与后端语义一致，
     不能只比 '自定义'（后端真实选项值是 `✎ 自定义（用下面的自定义题材）`）。 */
  const showCustomGenre = isCustomGenre(genreValue);
  /* ⭐ 下拉框显示的值 = `genre` 枚举值本身。
     ⚠️ 不能在自定义模式下改显示 `custom_genre`（如「民国谍战」）：
        下拉框是**纯选择**（无 allowCreate），显示一个不在 optionList 里的值
        会渲染成空白，用户会以为题材丢了。
        自定义词由下方「自定义题材」输入框展示，职责更清楚。 */
  const genreDisplayValue = genreValue;

  /** 读文件 → 与「开始原创」同一 ingest（srt 本地 / 其余 /api/upload） */
  const readFile = useCallback(async (f: File) => {
    const ext = extOf(f.name);
    if (!isAcceptedScriptExt(ext)) {
      say(`不支持的文件类型：${ext || '无扩展名'}（认 .srt / .txt / .md / .docx / .pdf）`, 'err');
      return;
    }
    setReading(true);
    try {
      const { text, parts, rejected } = await ingestScriptFiles([f], {
        onWarn: (msg) => say(msg, 'warn', 5000),
      });
      if (rejected.length) {
        say(`已忽略：${rejected.join('、')}`, 'warn', 5000);
      }
      if (!text.trim()) {
        say('未能从文件读出剧本文本', 'warn', 5000);
        return;
      }
      setPendingScript(text);
      setSummaryOpen(true);
      const label = parts.map((x) => `${x.name}（${x.chars.toLocaleString()} 字）`).join('、') || f.name;
      say(`已读入 ${label}，请确认摘要`, 'ok');
    } catch (e) {
      say('读取失败：' + (e as Error).message, 'err', 8000);
    } finally {
      setReading(false);
    }
  }, [say, setSetting]);

  /** 导入后一键：提取角色/场景 → 定妆照 + 无人场景图（分镜提示词请先跑 zone1） */
  const handlePrepareAssets = useCallback(async () => {
    const scriptText = String(settings.script ?? '').trim();
    if (!scriptText) {
      say('请先粘贴或上传剧本', 'warn');
      return;
    }
    if (!window.confirm(
      '将从当前剧本提取角色与场景，并生成定妆照 + 无人场景图（走当前出图通道）。\n'
      + '已有同名定妆/场景图会覆盖。分镜「画面提示词」请先点「执行：剧本 → 分镜表」。继续吗？')) {
      return;
    }
    dismissPreviewForAssetGen();
    setPreparingAssets(true);
    try {
      await prepareAssetsAfterScript({
        script: scriptText,
        drama_name: String(settings.drama_name ?? ''),
        genre: String(settings.genre ?? ''),
        custom_genre: String(settings.custom_genre ?? ''),
        generateImages: true,
        say,
        setSetting,
        saveSettings,
        reloadRefLib,
      });
    } finally {
      setPreparingAssets(false);
    }
  }, [settings.script, settings.drama_name, settings.genre, settings.custom_genre,
      say, setSetting, saveSettings, reloadRefLib, dismissPreviewForAssetGen]);

  /** 确认摘要后写入 script + script_summary */
  const handleConfirmSummary = useCallback((c: { title: string; summary: string; draft?: { estShots?: number } }) => {
    const text = pendingScript.trim();
    if (!text) {
      say('剧本为空', 'warn');
      setSummaryOpen(false);
      return;
    }
    setSetting('script', text);
    setSetting('script_summary', c.summary || '');
    const est = Math.max(4, Math.min(120, Number(c.draft?.estShots) || 0));
    const curShots = Number(settings.shots) || 0;
    if (est && (!curShots || curShots === 24)) {
      // 未设定或仍是默认 24 时，用主场景粗估写入目标镜数
      setSetting('shots', est);
    }
    if (c.title && c.title.trim() && c.title.trim() !== '未命名漫剧') {
      const cur = String(settings.drama_name ?? '').trim();
      if (!cur || cur === '我的漫剧') setSetting('drama_name', c.title.trim());
    }
    setSummaryOpen(false);
    setPendingScript('');
    say(
      est
        ? `已确认摘要并写入当前剧集原文（建议目标约 ${est} 镜 ≈ 主场景×密度）`
        : '已确认摘要并写入当前剧集原文',
      'ok',
      5000,
    );
  }, [pendingScript, setSetting, settings.drama_name, settings.shots, say]);

  const assetReady = useMemo(
    () => computeAssetReadiness({
      characters: String(settings.characters ?? ''),
      scenes: String(settings.scenes ?? ''),
      characterFiles: refLib?.character || [],
      sceneFiles: refLib?.scene || [],
      requireSheets: true,
    }),
    [settings.characters, settings.scenes, refLib?.character, refLib?.scene],
  );

  /** 自动写入 @角色/@场景（保留 @，出图前再展开） */
  const handleInjectAtRefs = useCallback(async () => {
    if (!shots.length) {
      say('还没有分镜可写入 @', 'warn');
      return;
    }
    setInjectingRefs(true);
    try {
      const { shots: next, changed, addedTotal } = injectAtRefsInShots(
        shots as { prompt?: string; people?: string[]; dialogue?: string }[],
        String(settings.characters ?? ''),
        String(settings.scenes ?? ''),
      );
      if (!changed) {
        say('没有可写入的 @（提示词已含 @ 或未撞上角色/场景名）', 'info', 6000);
        return;
      }
      replaceShots(next as typeof shots);
      try { await persistShots({ silent: true, shots: next as typeof shots }); } catch { /* keep */ }
      say(`已向 ${changed} 镜写入 @引用（共 ${addedTotal} 个）`, 'ok', 7000);
    } finally {
      setInjectingRefs(false);
    }
  }, [shots, settings.characters, settings.scenes, replaceShots, persistShots, say]);

  /** @引用同步：把分镜提示词里的 @角色/@场景 按最新设定展开 */
  const handleSyncAtRefs = useCallback(async () => {
    if (!shots.length) {
      say('还没有分镜可同步', 'warn');
      return;
    }
    setSyncingRefs(true);
    try {
      const { shots: next, changed, missing } = syncAtRefsInShots(
        shots as { prompt?: string }[],
        String(settings.characters ?? ''),
        String(settings.scenes ?? ''),
      );
      if (!changed) {
        say(missing.length
          ? `没有可展开的 @引用（未匹配：${missing.slice(0, 6).join('、')}）`
          : '分镜提示词里没有 @引用，或已是展开形态', 'info', 6000);
        return;
      }
      replaceShots(next as typeof shots);
      try { await persistShots({ silent: true, shots: next as typeof shots }); } catch { /* keep local */ }
      say(
        `已同步 ${changed} 镜 @引用`
        + (missing.length ? `；未匹配 ${missing.slice(0, 6).join('、')}` : ''),
        missing.length ? 'warn' : 'ok',
        8000,
      );
    } finally {
      setSyncingRefs(false);
    }
  }, [shots, settings.characters, settings.scenes, replaceShots, persistShots, say]);


  const charIssues = useMemo(
    () => validateCharacters(String(settings.characters ?? '')),
    [settings.characters],
  );
  const sceneIssues = useMemo(
    () => validateScenes(String(settings.scenes ?? '')),
    [settings.scenes],
  );
  const sceneDialogueBlocked = scenesHaveDialogue(String(settings.scenes ?? ''));
  const looksStats = useMemo(() => {
    const list = parseCharacterLooks(String(settings.characters ?? ''));
    const withLooks = list.filter((c) => c.looks.length > 0);
    const lookN = list.reduce((a, c) => a + c.looks.length, 0);
    return { chars: list.length, withLooks: withLooks.length, lookN };
  }, [settings.characters]);

  const cleanScenes = useCallback(() => {
    const next = sanitizeScenesText(String(settings.scenes ?? ''));
    setSetting('scenes', next);
    say(next.trim() ? '已清掉场景里的对白段，请再检查一遍' : '清洗后为空，请重新从剧本提取', 'ok', 5000);
  }, [settings.scenes, setSetting, say]);

    /** 执行「剧本 → 分镜表」 */
  const runZone1 = useCallback(async () => {
    if (!script.trim()) {
      say('请先粘贴或上传剧本', 'warn');
      return;
    }
    // 有未保存的分镜改动先落盘，避免区一覆盖掉用户的手改（后端会备份旧表）
    if (shotsDirty) {
      try { await persistShots({ silent: true }); }
      catch (e) { say('保存分镜表失败：' + (e as Error).message, 'err'); return; }
    }
    setAwaitShotPromptPreview(true);
    const ok = await run({ mode: 'stage', stage: 'zone1' }, { costShots: 0 });
    if (ok) {
      say('已启动「剧本 → 分镜表」。完成后会弹出「预览分镜提示词」，改完可一键导入分镜台', 'info', 7000);
    } else {
      setAwaitShotPromptPreview(false);
    }
  }, [persistShots, run, say, script, shotsDirty]);

  const goStoryboard = useCallback((openImport?: 'storyboard' | 'prompts') => {
    /* 软门闸只拦批量出图，绝不拦页面跳转 */
    if (openImport) setOpenImport(openImport);
    onGotoStoryboard();
  }, [onGotoStoryboard]);

  const onPipelineStep = useCallback((id: PipelineStepId) => {
    const t = pipelineStepNavTarget(id);
    if (t.kind === 'prompt_preview') {
      // 无分镜也打开：弹窗内按剧本生成可编辑草稿；缺资产不静默失败
      if (!shots.length && !String(settings.script ?? '').trim()) {
        say('还没有分镜也没有剧本。请先粘贴/导入剧本，或导入画面提示词。', 'warn', 6000);
      } else if (!shots.length) {
        say('尚未拆镜：将打开预览并按剧本生成可编辑草稿行（也可稍后再点「执行：剧本 → 分镜表」）。', 'info', 6000);
      }
      try {
        setOpenShotPromptPreview(true);
      } catch (e) {
        say('打开预览失败：' + ((e as Error).message || '未知错误'), 'err', 8000);
      }
      return;
    }
    if (t.kind === 'page' && t.page === 'storyboard') {
      goStoryboard();
      return;
    }
    if (t.kind === 'page' && t.page === 'output') {
      requestPage('output');
      return;
    }
    if (id === 'characters' || id === 'scenes') {
      dismissPreviewForAssetGen();
    }
    const sectionId = id === 'scenes' ? 'drama-setup-scenes'
      : id === 'characters' ? 'drama-setup-characters'
      : id === 'project' ? 'drama-setup-project'
      : id === 'script' || id === 'summary' ? 'drama-setup-script'
      : '';
    const el = sectionId ? document.getElementById(sectionId) : null;
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
      return;
    }
    /* script 页内步骤：仅提示，不强制滚动 */
    say(`流水线「${id}」在本页完成；点「预览」可改提示词，点「分镜」可随时跳转。`, 'info', 3500);
  }, [goStoryboard, say, shots.length, settings.script, assetReady.ready, dismissPreviewForAssetGen]);


  return (
    <div
      className={`drama-script-setup${intent === 'assets' ? ' drama-script-setup--assets' : ''}`}
      style={{ display: 'flex', flexDirection: 'column', gap: 14 }}
    >
      {intent === 'assets' ? (
        <div
          className="drama-assets-dingzhuang-bar"
          style={{
            order: -3,
            display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center',
            padding: '12px 14px',
            borderRadius: 8,
            border: '1px solid var(--semi-color-primary-light-active)',
          }}
        >
          <Text strong>全局角色库 · 定妆</Text>
          <Button
            theme="solid" type="primary"
            loading={sheeting}
            disabled={extracting || extractingScenes || busy || sceneSheeting || multiviewing}
            onClick={() => void handleGenerateSheets()}
            title="按当前角色设定生成定妆照；不会打开分镜预览"
          >生成定妆照</Button>
          <Button
            theme="solid" type="secondary"
            loading={sceneSheeting}
            disabled={extracting || extractingScenes || sheeting || busy || multiviewing || sceneDialogueBlocked}
            onClick={() => void handleGenerateScenes()}
            title="按当前场景设定生成无人场景图；不会打开分镜预览"
          >生成场景图</Button>
          <Button
            theme="borderless" type="tertiary"
            onClick={() => {
              try { setOpenShotPromptPreview(true); }
              catch (e) { say('打开预览失败：' + ((e as Error).message || '未知错误'), 'err', 8000); }
            }}
            title="预览分镜提示词是独立入口，进入定妆时不会自动打开"
          >预览分镜提示词</Button>
          <Text type="tertiary" size="small">先点「生成定妆照」；预览分镜提示词是后面的步骤，进入本页不会自动弹出</Text>
        </div>
      ) : null}
      <div
        className={intent === 'assets' ? 'drama-script-setup-body' : undefined}
        style={intent === 'assets' ? { display: 'flex', flexDirection: 'column', gap: 14 } : undefined}
      >
      {/* ── 剧本 / 小说 ── */}
      <div id="drama-setup-script">
      <SectionCard
        title="当前剧集原文"
        hint="主路径：首页「开始原创」新建；本页仅替换当前集剧本"
        actions={(
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <Tag color={lengthHint.color}>{lengthHint.text}</Tag>
            <Button
              size="small" icon={<IconDelete />} theme="borderless" type="tertiary"
              disabled={!script}
              onClick={() => { setSetting('script', ''); say('已清空剧本', 'info', 2000); }}
            >清空</Button>
          </div>
        )}
      >
        <PipelineStrip active="characters" doneThrough="summary" onStepClick={onPipelineStep} />
      {impactInfo && impactInfo.count > 0 && (
        <Banner
          type="warning"
          description={`资产影响面：${impactInfo.count} 镜引用当前角色/场景（镜 ${impactInfo.shots.slice(0, 12).join("、")}${impactInfo.shots.length > 12 ? "…" : ""}）。改定妆/场景后建议重出这些镜。`}
          style={{ marginBottom: 10 }}
        />
      )}

        <Banner
          type="info"
          closeIcon={null}
          description={'流水线：拆镜后点「预览」可改画面提示词，认可再进分镜台。也可「导入画面提示词 / 导入分镜表」旁路建板。缺定妆/场景不拦跳转。本页导入=替换当前集剧本。'}
          style={{ marginBottom: 12 }}
        />
        <Banner
          type={assetReady.ready ? 'success' : 'warning'}
          closeIcon={null}
          description={
            assetReady.ready
              ? `资产库已齐：角色 ${assetReady.charNames}（定妆 ${assetReady.charSheetCount}）· 场景 ${assetReady.sceneNames}（无人场景图 ${assetReady.sceneSheetCount}）。可去分镜批量出图。`
              : `资产优先：${assetReady.blockers.join('；') || assetReady.hint}`
          }
          style={{ marginBottom: 12 }}
        />

        {intent === 'assets' ? (
        <div
          className="drama-script-nav-cta drama-script-nav-cta--assets"
          style={{
            display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center',
            marginBottom: 12, padding: '10px 12px',
            borderRadius: 8,
            background: 'var(--semi-color-primary-light-default)',
            border: '1px solid var(--semi-color-primary-light-active)',
          }}
        >
          <Button
            theme="solid" type="primary"
            loading={sheeting}
            disabled={extracting || extractingScenes || busy || sceneSheeting || multiviewing}
            onClick={() => void handleGenerateSheets()}
            title="Generate character look sheets from current looks; do not open shot-prompt preview"
          >生成定妆照</Button>
          <Button
            theme="solid" type="secondary"
            loading={sceneSheeting}
            disabled={extracting || extractingScenes || sheeting || busy || multiviewing || sceneDialogueBlocked}
            onClick={() => void handleGenerateScenes()}
            title="Generate empty scene plates"
          >生成场景图</Button>
          <Button
            theme="borderless" type="tertiary"
            onClick={() => {
              try { setOpenShotPromptPreview(true); }
              catch (e) { say('打开预览失败：' + ((e as Error).message || '未知错误'), 'err', 8000); }
            }}
            title="Preview shot prompts (separate entry; not opened by 生成定妆照)"
          >预览分镜提示词</Button>
          <Text type="tertiary" size="small">先出定妆照，再出无人场景图；预览分镜提示词是后面的步骤</Text>
        </div>
        ) : (
        <div
          className="drama-script-nav-cta"
          style={{
            display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center',
            marginBottom: 12, padding: '10px 12px',
            borderRadius: 8,
            background: 'var(--semi-color-primary-light-default)',
            border: '1px solid var(--semi-color-primary-light-active)',
          }}
        >
          <Button
            theme="solid"
            type="primary"
            onClick={() => {
              // 始终打开弹窗：无 zone1 时按剧本草稿；缺定妆/场景只提示不拦截
              if (!shots.length && !String(settings.script ?? '').trim()) {
                say('还没有分镜也没有剧本。请先粘贴/导入剧本，或旁路导入提示词。', 'warn', 6000);
              } else if (!shots.length) {
                say('尚未拆镜：打开预览并按剧本生成可编辑草稿。认可后可导入分镜台。', 'info', 6000);
              } else if (!assetReady.ready) {
                say('定妆/场景资产未齐，仍可预览与改提示词；批量出图时再检查资产。', 'info', 5000);
              }
              try {
                setOpenShotPromptPreview(true);
              } catch (e) {
                say('打开预览失败：' + ((e as Error).message || '未知错误'), 'err', 8000);
              }
            }}
            title="预览并编辑画面提示词；无分镜也可打开（按剧本草稿）。认可后导入分镜台"
          >预览分镜提示词</Button>
          <Button
            theme="solid"
            type="secondary"
            onClick={() => goStoryboard()}
            title="进入分镜工作台（不要求定妆/场景已齐）"
          >去分镜</Button>
          <Button
            theme="borderless"
            type="tertiary"
            onClick={() => goStoryboard('prompts')}
            title="跳到分镜台并打开「导入提示词」文件选择"
          >导入画面提示词</Button>
          <Button
            theme="borderless"
            type="tertiary"
            onClick={() => goStoryboard('storyboard')}
            title="跳到分镜台并打开「导入分镜」整表建板"
          >导入分镜表</Button>
          <Text type="tertiary" size="small">
            拆镜后先「预览分镜提示词」再认可导入；也可旁路导入 csv/txt/md
          </Text>
        </div>
        )}

                <div className="drama-script-replace-toggle">
          <Button
            size="small"
            theme="borderless"
            type="tertiary"
            icon={<IconFile />}
            onClick={() => setReplaceOpen((v) => !v)}
          >
            {replaceOpen ? '收起 · 替换当前集剧本' : '替换当前集剧本（次入口，不新建项目）'}
          </Button>
        </div>
        {replaceOpen ? (
          <div
            className={`drama-drop${hot ? ' is-hot' : ''}`}
            style={{ marginTop: 8, marginBottom: 10 }}
            onClick={() => fileRef.current?.click()}
            onDragEnter={(e) => { e.preventDefault(); setHot(true); }}
            onDragOver={(e) => { e.preventDefault(); setHot(true); }}
            onDragLeave={(e) => { e.preventDefault(); setHot(false); }}
            onDrop={(e) => {
              e.preventDefault(); setHot(false);
              const f = e.dataTransfer.files?.[0];
              if (f) void readFile(f);
            }}
          >
            <div style={{ fontWeight: 600 }}>
              {reading ? '读取中…' : '点击或拖入文件 · 替换当前集剧本'}
            </div>
            <div style={{ marginTop: 4, fontSize: 12, color: 'var(--semi-color-text-3)' }}>
              .srt / .txt / .md / .docx / .pdf · 与「开始原创」同一解码；此处不新建目录
            </div>
          </div>
        ) : null}

<Field label="原文（可直接粘贴）">
            <TextArea
              value={script}
              onChange={(v) => setSetting('script', v)}
              autosize={{ minRows: 12, maxRows: 26 }}
              placeholder={'把小说或剧本粘进来。\n建议：一次 1~3 章，越具体（人物、场景、冲突）分镜越准。'}
              showClear={false}
            />
          </Field>
<input
          ref={fileRef} type="file" hidden
          accept={SCRIPT_FILE_ACCEPT}
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = '';
            if (f) void readFile(f);
          }}
        />

        <div style={{
          display: 'flex', alignItems: 'center', gap: 10, marginTop: 14, flexWrap: 'wrap',
        }}>
          <Button
            theme="solid" type="primary" icon={<IconPlay />}
            onClick={() => void runZone1()} disabled={busy || !script.trim() || preparingAssets}
          >执行：剧本 → 分镜表</Button>
          <Button
            theme="light" type="secondary"
            loading={preparingAssets}
            disabled={busy || !script.trim() || sheeting || sceneSheeting || extracting || extractingScenes || multiviewing}
            onClick={() => void handlePrepareAssets()}
          >一键：定妆照 + 无人场景图</Button>
          <Button
            theme="light" type="secondary"
            loading={injectingRefs}
            disabled={!shots.length || busy}
            onClick={() => void handleInjectAtRefs()}
            title="按角色/场景设定与提示词撞名，自动写入 @角色/@场景（保留 @）"
          >写入 @角色/@场景</Button>
          <Button
            theme="light" type="tertiary"
            loading={syncingRefs}
            disabled={!shots.length || busy}
            onClick={() => void handleSyncAtRefs()}
            title="把分镜提示词中的 @角色名/@场景名 按当前设定展开；改设定后点一次即可全剧同步"
          >展开 @引用到分镜</Button>
          <Text type="tertiary" size="small">
            {chars.toLocaleString()} 字
            {shots.length > 0 ? ` · 当前已有 ${shots.length} 镜` : ''}
          </Text>
          <Button
            size="small"
            theme="solid"
            type={assetReady.ready ? 'primary' : 'tertiary'}
            onClick={() => goStoryboard()}
            title={assetReady.ready ? '资产已齐，进入分镜出图' : '资产未齐也可先去分镜（批量出图仍会软门闸提示，不拦跳转）'}
          >
            {assetReady.ready ? '资产已齐 → 去分镜出图' : '去分镜 / 导入提示词 →'}
          </Button>
        </div>
      </SectionCard>

      </div>
      {/* ── 基本设定 ── */}
      <div id="drama-setup-project">
      <SectionCard
        title="项目设置"
        hint="剧名 / 题材（故事类型）与画面风格分开；成片比例建议在开始原创时选好，也可在此改"
      >
        <FieldGrid>
          <Field
            label="剧名"
            tip={<>「开始原创」的项目名会写入这里；改名影响输出目录 <code className="drama-mono">{episodeDir || '（未设定）'}</code></>}
          >
            <Input
              value={String(settings.drama_name ?? '')}
              onChange={(v) => setSetting('drama_name', v)}
              placeholder="我的漫剧"
            />
          </Field>

          <Field
            label="题材"
            tip="故事题材（都市/古言…），不是画面风格。留空＝按剧本自动判断。画面风格请到「画面风格」选漫剧风格包。"
          >
            <Select
              value={genreDisplayValue || undefined}
              onChange={(v) => {
                /* ⭐ 不能直接 setSetting('genre', v)：
                   genre 是 ComfyUI 的**枚举控件**，手打的新题材塞进去会在
                   提交时报 value not in list，整条流水线失败。
                   所以自定义题材要落到 custom_genre（见 genreSettingPatch）。 */
                const patch = genreSettingPatch(
                  String(v ?? ''), P?.genres || [], String(settings.custom_genre ?? ''));
                patchSettings(patch);
              }}
              placeholder="选择或直接输入题材"
              style={{ width: '100%' }}
              optionList={(P?.genres || []).map((g) => ({ label: g, value: g }))}
              /* ⭐⭐ 允许直接手打（allowCreate）+ 可搜索（filter）。
                 ── 为什么改（真实反馈）──────────────────────────────
                 原来故意关掉了这两个，要求用户「先选列表里的 ✎ 自定义，
                 再在下方输入框里填」。但实际体验是：
                   · 下拉里那个「✎ 自定义（用下面的自定义题材）」太长，
                     在一堆题材里很难注意到；
                   · 选完之后输入框出现在**下方**，视觉上离下拉很远，
                     用户以为「点不动」。
                 于是「题材自定义无法手动输入」被反复报上来。

                 现在可以直接在下拉框里输入任何词，回车即生效。
                 ⚠️ 安全性不变：genreSettingPatch 会把**手打的新词**
                    落到 custom_genre，genre 只放枚举里合法的
                    `✎ 自定义…` —— 不会把非法值塞进 ComfyUI 枚举。 */
              allowCreate
              filter
              showClear
              autoFocus={false}
            />
          </Field>

          <Field
            label="发布平台"
            tip="从下拉列表选择（平台只作为文本写进提示词，不受枚举校验）"
          >
            <Select
              value={String(settings.platform ?? '') || undefined}
              onChange={(v) => setSetting('platform', String(v ?? ''))}
              placeholder="选择平台"
              style={{ width: '100%' }}
              optionList={(P?.platforms || []).map((g) => ({ label: g, value: g }))}
              /* ⚠️ 同样不开 allowCreate / filter —— 纯下拉。 */
            />
          </Field>

          <Field label="目标分镜数" tip="预计镜数 ≈ 主场景×镜头密度（同场对白合并，非一行一镜）。一集 60 秒常见 25~30 镜；拆完后仍可增删">
            <InputNumber
              value={settings.shots == null ? undefined : Number(settings.shots)}
              onChange={(v) => setSetting('shots', v ?? null)}
              min={4} max={120} step={1}
              style={{ width: '100%' }}
              placeholder="24"
            />
          </Field>

          <Field
            label="成片比例"
            tip="对齐小云雀项目设置；竖屏漫剧通常 1080x1920。改比例会顺带更新出图 img_aspect。"
          >
            <Select
              value={String(settings.size ?? '') || undefined}
              onChange={(v) => {
                const sizeVal = String(v ?? '') || '竖屏 1080x1920';
                setSetting('size', sizeVal);
                const aspect = sizeToImgAspect(sizeVal);
                if (aspect) setSetting('img_aspect', aspect);
              }}
              placeholder="竖屏 / 横屏 / 方屏"
              style={{ width: '100%' }}
              optionList={SIZE_OPTIONS.map((s) => ({ label: s, value: s }))}
            />
          </Field>
        </FieldGrid>

        {showCustomGenre && (
          <div style={{ marginTop: 14 }}>
            <Field
              label="自定义题材"
              tip="上面选「✎ 自定义」时生效；这里写什么，提示词里就用什么"
            >
              <Input
                value={customGenre}
                onChange={(v) => setSetting('custom_genre', v)}
                placeholder="例如：民国悬疑 / 赛博修仙"
              />
            </Field>
          </div>
        )}

        {/* 60 秒节奏档 */}
        <div style={{ marginTop: 16 }}>
          <Text strong size="small">60 秒节奏档（一键设定镜数）</Text>
          <div style={{ display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap' }}>
            {PACE_PRESETS.map((p) => (
              <Button
                key={p.n}
                type={n === p.n ? 'primary' : 'tertiary'}
                theme={n === p.n ? 'solid' : 'light'}
                onClick={() => applyPace(p.n, p.per, p.label)}
              >
                {p.n} 镜 · 每镜约 {p.per} 秒
              </Button>
            ))}
          </div>
          <div style={{ marginTop: 10, fontSize: 12, color: 'var(--semi-color-text-2)', lineHeight: 1.9 }}>
            {n > 0 && (
              <>一集约 {n} 镜 × 平均 {(60 / n).toFixed(1)} 秒 ≈ 60 秒</>
            )}
            {hasDialogue && shots.length > 0 && (
              <>
                <br />
                按当前台词估：约 <b style={{ color: 'var(--semi-color-primary)' }}>
                  {estSeconds.toFixed(0)} 秒
                </b>
                <span style={{ color: 'var(--semi-color-text-3)' }}>
                  　—— 成片每镜时长 = 该镜配音音频长度，所以**台词字数**才是真正的时长杠杆（当前语速 {cps} 字/秒）
                </span>
              </>
            )}
          </div>
        </div>
      </SectionCard>

      </div>
      {/* ── 角色设定 ── */}
      <div id="drama-setup-characters" style={intent === 'assets' ? { order: -2 } : undefined}>
      <SectionCard
        title="全局角色库 · 定妆"
        hint="全局资产：写清外貌 → 生成定妆照；分镜用 @角色名 引用"
        actions={
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <Button
              size="small"
              loading={extracting}
              disabled={sheeting || sceneSheeting || multiviewing || extractingScenes}
              onClick={handleExtract}
            >
              从剧本提取
            </Button>
            <Button
              size="small"
              theme="solid"
              type="primary"
              loading={sheeting}
              disabled={extracting || extractingScenes || busy || sceneSheeting || multiviewing}
              onClick={() => void handleGenerateSheets()}
            >
              生成定妆照
            </Button>
            <Button
              size="small"
              loading={multiviewing}
              disabled={extracting || extractingScenes || busy || sheeting || sceneSheeting}
              onClick={() => void handleGenerateMultiview()}
            >
              生成多视图
            </Button>
          </div>
        }      >
        <Field
          label="角色设定（可留空）"
          tip="每行一个角色：「名字：年龄感，体态，五官，发型发饰，服装装备」。五段写全可出图外形；剧本没写的按题材合理补，不要写「未提及」。·时空子行也要有服装。不要台词；勿中途截断。"
        >
          <TextArea
            value={String(settings.characters ?? '')}
            onChange={(v) => setSetting('characters', v)}
            autosize={{ minRows: 5, maxRows: 14 }}
            placeholder={'沈知微：冲喜的新娘，抱着小包袱\n·出嫁：红嫁衣盖头\n·逃亡：青布斗篷\n青禾：贴身丫鬟，替她拂去肩上的雪'}
          />
          {looksStats.lookN > 0 ? (
            <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 6 }}>
              多时空妆造：{looksStats.withLooks}/{looksStats.chars} 个角色共 {looksStats.lookN} 套（子行「·时空：描述」；定妆仍用主描述）
            </Text>
          ) : (
            <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 6 }}>
              可加多时空妆造子行，例如「·出嫁：红嫁衣」（数据已接入；出图按主描述）
            </Text>
          )}
          {charIssues.map((it) => (
            <Banner key={it.msg} type={it.level === 'err' ? 'danger' : 'warning'} closeIcon={null}
              description={it.msg} style={{ marginTop: 8 }} />
          ))}
        </Field>
      
        <div style={{ marginTop: 10 }}>
          <Text strong size="small">定妆照预览</Text>
          <AssetSheetGallery kind="character" files={refLib?.character || []} />
        </div>

      </SectionCard>

      </div>
      {/* ── 场景设定 ── */}
      <div id="drama-setup-scenes" style={intent === 'assets' ? { order: -1 } : undefined}>
      <SectionCard
        title="全局场景库 · 无人场景图"
        hint="全局资产：环境板禁止人物；生成无人场景图后 autobind / @场景名 引用"
        actions={
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <Button
              size="small"
              loading={extractingScenes}
              disabled={extracting || sheeting || sceneSheeting || multiviewing}
              onClick={() => void handleExtractScenes()}
            >
              从剧本提取
            </Button>
          <Button size="small" onClick={() => {
            void (async () => {
              try {
                const r = await api.assetsImpact({
                  characters: String(settings.characters ?? ""),
                  scenes: String(settings.scenes ?? ""),
                });
                setImpactInfo({ count: r.count || 0, shots: r.shots || [] });
                say(r.count ? `资产影响面：${r.count} 镜可能需重出（镜 ${ (r.shots || []).slice(0, 8).join(",") }…）` : "当前设定未被分镜引用", r.count ? "warn" : "ok", 8000);
              } catch (e) {
                say("影响面计算失败：" + (e as Error).message, "err");
              }
            })();
          }}>查资产影响面</Button>
            <Button
              loading={extractingScenes}
              disabled={busy || extracting || extractingScenes || sceneSheeting || !String(settings.scenes ?? '').trim()}
              onClick={() => void handlePolishScenes()}
            >
              自动加细
            </Button>
            <Button
              size="small"
              type="tertiary"
              disabled={!String(settings.scenes ?? '').trim()}
              onClick={cleanScenes}
            >
              清掉对白
            </Button>
            <Button
              size="small"
              theme="solid"
              type="primary"
              loading={sceneSheeting}
              disabled={extracting || extractingScenes || sheeting || busy || multiviewing || sceneDialogueBlocked}
              onClick={() => void handleGenerateScenes()}
            >
              生成场景图
            </Button>
          </div>
        }
      >
        <Field
          label="场景设定（可留空）"
          tip="每行一个场景：「场景名：布局与建筑；材质；光照与时段；陈设；氛围｜道具：…」。禁止人物对白；描述过粗（<约48字）会拦截生成场景图。"
        >
          <TextArea
            value={String(settings.scenes ?? '')}
            onChange={(v) => setSetting('scenes', v)}
            autosize={{ minRows: 4, maxRows: 12 }}
            placeholder={'沈府后巷小门：布局：雨夜青石窄巷尽头掉漆小门；材质：青砖湿滑、墙皮剥落；光照：灯笼暖黄映雨；陈设：旧花轿停门前；氛围：清冷压抑｜道具：旧花轿、红灯笼、小门\n沈府后院三间屋：布局：三间正房一字排开、两侧厢房围院；材质：青砖地面、灰瓦屋檐、夯土墙；光照：夜色冷月光+土灶余火；陈设：土灶、破缸堵墙角、空案几；氛围：阴冷死气｜道具：土灶、破缸'}
          />
          {sceneIssues.map((it) => (
            <Banner key={it.msg} type={it.level === 'err' ? 'danger' : 'warning'} closeIcon={null}
              description={it.msg} style={{ marginTop: 8 }} />
          ))}
        </Field>
      
        <div style={{ marginTop: 10 }}>
          <Text strong size="small">无人场景图预览</Text>
          <AssetSheetGallery kind="scene" files={refLib?.scene || []} />
        </div>

      </SectionCard>




      </div>
      <Card bodyStyle={{ padding: 14 }}>
        <Text type="tertiary" size="small" style={{ lineHeight: 1.9 }}>
          <b>小提示</b><br />
          · 拆镜用的是「文本模型」页里配的大模型；想先验流程不开模型，可以在那里打开「空跑」。<br />
          · 剧名、题材、角色、镜数都在本页上方 —— 改完直接点「执行：剧本 → 分镜表」。<br />
          · 拆完还能在分镜精修界面里增删、合并、重排 —— 镜数是软约束，不锁死。<br />
          · 输出根目录、成片尺寸在「输出设定」页；配音后端与音色在「配音制作」页。
        </Text>
      </Card>
      </div>
      <ScriptSummaryModal
        visible={summaryOpen}
        script={pendingScript}
        titleHint={String(settings.drama_name ?? '')}
        targetShots={Number(settings.shots) || undefined}
        confirmText="确认摘要并写入"
        onCancel={() => { setSummaryOpen(false); setPendingScript(''); }}
        onConfirm={handleConfirmSummary}
      />
    </div>
  );
}
