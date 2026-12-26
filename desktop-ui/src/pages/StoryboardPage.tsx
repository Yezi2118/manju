/* ══════════════════════════════════════════════════════════════════
   分镜工作台（重头戏）
   · 分镜卡片（ShotCard）
   · 顶栏：剧名 / 计数 / 预览·封面·图生视频设置 + 工具动作
   · 分镜全局参数 + 底部一键批量（映射真实 stage，无剪映/Discord）
   红线：单镜重跑只影响该镜；生成 ≠ 合成。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { Banner,
  Button, Checkbox, Dropdown, Input, Modal, Select, Space, Tag, TextArea, Typography, Toast,
} from '@douyinfe/semi-ui';
import {
  IconRefresh, IconCopy, IconFile, IconPlay, IconSave, IconShield,
  IconPulse, IconVideo, IconPlus, IconImage, IconSetting, IconEyeOpened,
  IconChevronLeft, IconStop, IconTerminal, IconCaretdown, IconUpload, IconDownload,
  IconDelete, IconEdit, IconSearch, IconLock, IconUnlock, IconSync, IconClear,
} from '@douyinfe/semi-icons';
import * as api from '../api';
import type { Shot } from '../api/types';
import { useApp } from '../store/AppContext';
import { computeAssetReadiness, shouldBlockBatchZone2, isPromptsOnlyMode } from '../assetGate';
import { isDirectImgIncomplete, DIRECT_IMG_INCOMPLETE_HINT } from '../channelHygiene';
import {
  resolveEngineBadge,
  resolveImgChannelSelect,
  buildChannelReady,
  IMG_CHANNEL_LABELS,
  IMG_CHANNEL_ORDER,
  type ImgChannel,
} from '../channelHygiene';
import { injectAtRefsInShots, expandAtRefsForGeneration } from '../shotAtBind';
import { buildContinuityHints } from '../continuity';
import { applyLooksToShots } from '../benchmarkFlow';
import {
  parseStoryboardPrompts,
  importedRowsToShots,
  exportStoryboardCsv,
  pickStoryboardPromptFile,
} from '../storyboardPromptIngest';
import { PipelineStrip } from '../components/PipelineStrip';
import { JobStageStrip } from '../components/JobStageStrip';

/** 等当前任务跑完（后端一次只跑一个，批量多任务必须**等完成再发下一个**，
 *  否则第二个 run 撞「已有任务在跑」直接失败——2026-12-26 实测）。
 *  返回终态；stopped = 用户点了停止，批量应终止。 */
async function waitJobDone(timeoutMs = 45 * 60_000): Promise<'done' | 'error' | 'stopped' | 'timeout'> {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    await new Promise((r) => setTimeout(r, 2000));
    try {
      const s = await api.getJob();
      const st = s.pipeline_state;
      if (st === 'done' || st === 'error' || st === 'stopped') return st;
    } catch { /* 网络抖动：跳过这一拍 */ }
  }
  return 'timeout';
}
import { useRunner } from '../hooks/useRunner';
import { ShotCard } from '../components/ShotCard';
import { NtsPanel } from '../components/NtsPanel';
import { ConsistencyPanel } from '../components/ConsistencyPanel';
import { ShotGlobalsPanel } from '../components/ShotGlobalsPanel';
import { requestPage, getSbChrome, setSbChrome, consumeOpenImportSticky, clearOpenImportSticky, setAwaitShotPromptPreview, setOpenShotPromptPreview } from '../layout/pages';
import { dispatchOpenSettings } from '../hotkeys';
import { Img2VidSettingsModal } from '../components/Img2VidSettingsModal';

const { Text } = Typography;

type BatchKey = 'zone1' | 'voice' | 't2i' | 'i2i' | 'i2v';
type MakerBatchKey = 'zone1' | 'reverse' | 'voice' | 'i2i' | 't2i' | 'video_infer' | 'i2v';

const BATCH_OPTS: { key: BatchKey; label: string; tip?: string }[] = [
  { key: 'zone1', label: '推理拆镜', tip: '剧本 → 分镜表（zone1）' },
  { key: 'voice', label: '配音', tip: 'voice 阶段' },
  { key: 't2i', label: '文生图', tip: '按镜 gen_mode=t2i 跑 zone2' },
  { key: 'i2i', label: '图生图', tip: '按镜 gen_mode=i2i 跑 zone2' },
  { key: 'i2v', label: '视频生成', tip: 'i2v 阶段' },
];

/** 创客底栏勾选项（顺序/文案对齐截图） */
const MAKER_BATCH_OPTS: { key: MakerBatchKey; label: string; tip?: string; stub?: boolean }[] = [
  { key: 'zone1', label: '推理', tip: '剧本 → 分镜表（zone1）' },
  { key: 'reverse', label: '反推', tip: '暂未接入', stub: true },
  { key: 'voice', label: '配音', tip: 'voice 阶段' },
  { key: 'i2i', label: '图生图', tip: '按镜 gen_mode=i2i 跑 zone2' },
  { key: 't2i', label: '文生图', tip: '按镜 gen_mode=t2i 跑 zone2' },
  { key: 'video_infer', label: '视频推理', tip: '暂未接入', stub: true },
  { key: 'i2v', label: '视频生成', tip: 'i2v 阶段' },
];


/** 分镜顶栏出图通道：与系统设置 MediaPage / 后端 IMG_CHANNELS 同源；direct = 直连中转站，不是 ComfyUI。 */
type SbImgChannel = ImgChannel;
const SB_ENGINE_OPTS: { value: SbImgChannel; label: string }[] = IMG_CHANNEL_ORDER.map((value) => ({
  value,
  label: IMG_CHANNEL_LABELS[value],
}));
function resolveSbImgChannel(settings: Record<string, unknown>): SbImgChannel {
  const want = String(settings.img_channel ?? '').trim();
  if ((IMG_CHANNEL_ORDER as string[]).includes(want)) {
    return want as SbImgChannel;
  }
  if (settings.image_local) return 'local';
  return 'cloud';
}

/** 客户端 txt 导出（无后端依赖） */
function downloadTxt(filename: string, content: string) {
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function downloadCsv(filename: string, content: string) {
  const blob = new Blob([content], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/** 客户端选择并读取 txt */
function pickTxtFile(): Promise<string> {
  return new Promise((resolve, reject) => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.txt,text/plain';
    input.onchange = () => {
      const f = input.files?.[0];
      if (!f) { reject(new Error('cancelled')); return; }
      const fr = new FileReader();
      fr.onload = () => resolve(String(fr.result || ''));
      fr.onerror = () => reject(fr.error || new Error('read failed'));
      fr.readAsText(f, 'UTF-8');
    };
    input.click();
  });
}

/** 按行写入分镜某字段；支持 镜号. 前缀 */
function applyLinesToShots(
  shots: Shot[],
  text: string,
  field: 'dialogue' | 'prompt',
): { next: Shot[]; applied: number; byIdx: number } {
  const arr = shots.slice();
  let applied = 0;
  let byIdx = 0;
  let seq = 0;
  text.split('\n').forEach((raw) => {
    const line = raw.trim();
    if (!line) return;
    const m = /^(?:镜\s*)?(\d+)\s*[.、|:：)）]\s*(.+)$/.exec(line);
    let target = -1;
    let text2 = line;
    if (m) { target = Number(m[1]) - 1; text2 = m[2].trim(); byIdx++; }
    else { target = seq; }
    if (target >= 0 && target < arr.length) {
      arr[target] = { ...arr[target], [field]: text2 };
      applied++;
    }
    seq++;
  });
  return { next: arr, applied, byIdx };
}

function stubToast(label: string) {
  Toast.info(`${label}暂未接入`);
}

/** 视图下拉：列显隐（对齐创客截图） */
export type ViewColKey = 'style' | 'fx' | 'prompt' | 'refs' | 'vprompt' | 'endframe';
export type ViewCols = Record<ViewColKey, boolean>;

const DEFAULT_VIEW_COLS: ViewCols = {
  style: true,
  fx: true,
  prompt: true,
  refs: true,
  vprompt: false,
  endframe: false,
};

const VIEW_COL_ITEMS: { key: ViewColKey; label: string }[] = [
  { key: 'style', label: '风格角色' },
  { key: 'fx', label: '剪映效果' },
  { key: 'prompt', label: '生图提示词' },
  { key: 'refs', label: '生图参考图' },
  { key: 'vprompt', label: '视频提示词' },
  { key: 'endframe', label: '视频尾帧' },
];

/** 表头/行 grid：文案固定 + 可选列 + 选中/第1张/上下/操作（特效=fx） */
function buildColTemplate(cols: ViewCols, withOrd: boolean): string {
  const parts: string[] = [];
  if (withOrd) parts.push('52px');
  parts.push('minmax(140px, 1.1fr)'); // 文案
  if (cols.style) parts.push('minmax(130px, 0.9fr)');
  if (cols.prompt) parts.push('minmax(170px, 1.2fr)');
  if (cols.refs) parts.push('minmax(160px, 1fr)');
  if (cols.vprompt) parts.push('minmax(150px, 1fr)');
  if (cols.endframe) parts.push('minmax(110px, 0.75fr)');
  parts.push('minmax(100px, 0.7fr)'); // 选中
  parts.push('minmax(100px, 0.7fr)'); // 第1张
  if (cols.fx) parts.push('minmax(110px, 0.75fr)'); // 剪映效果
  parts.push('44px'); // 上下
  parts.push('112px'); // 操作
  return parts.join(' ');
}


function ColheadMenu({
  label = '全镜操作',
  items,
  className,
}: {
  label?: string;
  className?: string;
  items: { key: string; label: string; icon?: ReactNode; onClick: () => void }[];
}) {
  return (
    <Dropdown
      trigger="click"
      position="bottomLeft"
      render={(
        <Dropdown.Menu className="drama-sb-colhead-menu">
          {items.map((it) => (
            <Dropdown.Item key={it.key} icon={it.icon} onClick={it.onClick}>
              {it.label}
            </Dropdown.Item>
          ))}
        </Dropdown.Menu>
      )}
    >
      <Button
        size="small"
        theme="solid"
        type="primary"
        className={`drama-sb-colhead-dd${className ? ` ${className}` : ''}`}
        icon={<IconCaretdown />}
        iconPosition="right"
      >{label}</Button>
    </Dropdown>
  );
}

export function StoryboardPage() {
  const {
    shots, shotsDirty, replaceShots, persistShots, reloadShots, say, busy,
    loadNts, loadConsistency,
    settings, boot, setSetting, collect,
    refLib, reloadRefLib,
  } = useApp();
  const { run, stop, retryFailed} = useRunner();
  const [batchOpen, setBatchOpen] = useState(false);
  const [batchSel, setBatchSel] = useState<Record<BatchKey, boolean>>({
    zone1: false, voice: false, t2i: true, i2i: false, i2v: false,
  });
  const [makerBatchSel, setMakerBatchSel] = useState<Record<MakerBatchKey, boolean>>({
    zone1: false, reverse: false, voice: false, i2i: false, t2i: false, video_infer: false, i2v: false,
  });
  /** skip = 跳过已执行任务；rerun = 全部重新执行 */
  const [skipMode, setSkipMode] = useState<'skip' | 'rerun'>('skip');
  const [locate, setLocate] = useState('1');
  const [viewMode, setViewMode] = useState<'row' | 'compact'>('row');
  const [viewCols, setViewCols] = useState<ViewCols>(() => ({ ...DEFAULT_VIEW_COLS }));
  const colTemplateHead = useMemo(() => buildColTemplate(viewCols, true), [viewCols]);
  const colTemplateRow = useMemo(() => buildColTemplate(viewCols, false), [viewCols]);
  const toggleViewCol = useCallback((key: ViewColKey) => {
    setViewCols((prev) => ({ ...prev, [key]: !prev[key] }));
  }, []);
  /** 漫剧专属工具 / 体检默认收起，避免挤占创客式横向分镜视口 */
  const [showDramaTools, setShowDramaTools] = useState(false);
  const [showNts, setShowNts] = useState(false);
  const [showCons, setShowCons] = useState(false);
  /** 创客式 chrome：底栏固定「一键批量任务」条；ActionBar 由 AppShell 隐藏 */
  const [makerChrome, setMakerChrome] = useState(true);
  const [vidSettingsOpen, setVidSettingsOpen] = useState(false);
  useEffect(() => {
    /* ⚠️ 这里曾经在 `drama:sb-chrome` 的监听里**再调一次** setSbChrome('maker')，
       而 setSbChrome 自己就会同步 dispatch 同名事件 ⇒ 监听里派发、派发又进监听，
       每次挂载必然自递归到 "Maximum call stack size exceeded"。
       页面看起来还能渲染（DOM 事件派发会吞掉监听里的异常），
       代价是每次进分镜台都白烧几千层栈帧、控制台两条红色错误。
       现在：派发只保留挂载这一次，监听只读状态。 */
    setSbChrome('maker');
    setMakerChrome(true);
    const sync = () => setMakerChrome(getSbChrome() === 'maker');
    window.addEventListener('drama:sb-chrome', sync as EventListener);
    return () => window.removeEventListener('drama:sb-chrome', sync as EventListener);
  }, []);

  /* ── 重排 / 增删 ── */
  const renumber = (arr: Shot[]) => arr.map((s, i) => ({
    ...s, shot_no: String(i + 1), sid: String(i + 1), index: i + 1,
  }));

  const move = useCallback((from: number, to: number) => {
    if (from < 0 || from >= shots.length || to < 0 || to >= shots.length) return;
    const arr = shots.slice();
    const [item] = arr.splice(from, 1);
    arr.splice(to, 0, item);
    replaceShots(renumber(arr));
  }, [replaceShots, shots]);

  const action = useCallback((act: string, i: number) => {
    const s = shots[i];
    if (!s) return;
    const arr = shots.slice();

    if (act === 'del') {
      Modal.confirm({
        title: `删除镜 ${i + 1}？`,
        content: '删除后点「保存」才落盘；旧分镜表会自动备份。',
        okText: '删除', cancelText: '取消',
        onOk: () => {
          arr.splice(i, 1);
          replaceShots(renumber(arr));
          say(`已删除镜 ${i + 1}（点「保存」落盘）`, 'info', 4000);
        },
      });
      return;
    }
    if (act === 'add') {
      const defMode = String(settings?.default_gen_mode || settings?.shot_default_gen_mode || s.gen_mode || 't2i');
      const defCam = String(s.camera || '推近');
      const defSec = Number(settings?.default_seconds != null ? settings.default_seconds : (s.seconds || 4)) || 4;
      arr.splice(i + 1, 0, {
        ...s, sid: '', shot_no: '', index: 0,
        prompt: '', dialogue: '',
        gen_mode: defMode as Shot['gen_mode'],
        camera: defCam,
        seconds: defSec,
        ref_image: [''], ref_scene: '', ref_video: '',
        artifact: {} as Shot['artifact'], status: 'empty', asset_status: '',
      });
      replaceShots(renumber(arr));
      return;
    }
    if (act === 'add-before') {
      const defMode = String(settings?.default_gen_mode || settings?.shot_default_gen_mode || s.gen_mode || 't2i');
      const defCam = String(s.camera || '推近');
      const defSec = Number(settings?.default_seconds != null ? settings.default_seconds : (s.seconds || 4)) || 4;
      arr.splice(i, 0, {
        ...s, sid: '', shot_no: '', index: 0,
        prompt: '', dialogue: '',
        gen_mode: defMode as Shot['gen_mode'],
        camera: defCam,
        seconds: defSec,
        ref_image: [''], ref_scene: '', ref_video: '',
        artifact: {} as Shot['artifact'], status: 'empty', asset_status: '',
      });
      replaceShots(renumber(arr));
      return;
    }
    if (act === 'split') {
      const half = Math.round(((Number(s.seconds) || 4) / 2) * 10) / 10;
      arr[i] = { ...s, seconds: half };
      arr.splice(i + 1, 0, {
        ...s, seconds: half, prompt: '', dialogue: '',
        ref_image: [''], ref_scene: '', ref_video: '',
        artifact: {} as Shot['artifact'], status: 'empty', asset_status: '',
      });
      replaceShots(renumber(arr));
      return;
    }
    if (act === 'merge') {
      if (i >= shots.length - 1) { say('已是最后一镜，没有下一镜可合并', 'warn'); return; }
      const b = shots[i + 1];
      const pa = (s.prompt || '').trim().replace(/[。，,.]+$/, '');
      const pb = (b.prompt || '').trim();
      const la = (s.dialogue || '').trim(), lb = (b.dialogue || '').trim();
      arr[i] = {
        ...s,
        prompt: pb ? (pa ? `${pa}；${pb}` : pb) : pa,
        dialogue: la && lb ? `${la}${lb}` : (la || lb),
        seconds: Math.round(((Number(s.seconds) || 4) + (Number(b.seconds) || 4)) * 10) / 10,
      };
      arr.splice(i + 1, 1);
      replaceShots(renumber(arr));
      return;
    }
    if (act === 'merge-up') {
      if (i <= 0) { say('已是第一镜，没有上一镜可合并', 'warn'); return; }
      const a = shots[i - 1];
      const pa = (a.prompt || '').trim().replace(/[。，,.]+$/, '');
      const pb = (s.prompt || '').trim();
      const la = (a.dialogue || '').trim(), lb = (s.dialogue || '').trim();
      arr[i - 1] = {
        ...a,
        prompt: pb ? (pa ? `${pa}；${pb}` : pb) : pa,
        dialogue: la && lb ? `${la}${lb}` : (la || lb),
        seconds: Math.round(((Number(a.seconds) || 4) + (Number(s.seconds) || 4)) * 10) / 10,
      };
      arr.splice(i, 1);
      replaceShots(renumber(arr));
      return;
    }
    if (act === 'up' || act === 'down') {
      move(i, act === 'up' ? i - 1 : i + 1);
    }
  }, [move, replaceShots, say, shots, settings]);

  const genMany = useCallback(async (onlyMissing: boolean) => {
    if (busy) { say('已有任务在跑', 'warn'); return; }
    if (!shots.length) { say('没有分镜', 'warn'); return; }
    try { await persistShots({ silent: true }); }
    catch (e) { say('保存失败：' + (e as Error).message, 'err'); return; }
    const idxs: number[] = [];
    shots.forEach((s, i) => {
      const a = s.artifact || ({} as Shot['artifact']);
      const has = a.has_image || a.has_video;
      if (!onlyMissing || !has) idxs.push(i + 1);
    });
    if (!idxs.length) { say(onlyMissing ? '所有镜都已有画面' : '没有分镜', 'warn'); return; }
    await run(
      { mode: 'stage', stage: 'zone2', shots: idxs },
      { costShots: idxs.length },
    );
  }, [busy, persistShots, run, say, shots]);

  const compose = useCallback(async () => {
    if (busy) { say('已有任务在跑', 'warn'); return; }
    Modal.confirm({
      title: '合成成片',
      content: '只用现有产物拼接（画面 + 配音 + 字幕 → 成片.mp4），不会重新生成任何画面。',
      okText: '开始合成', cancelText: '取消',
      onOk: async () => {
        await run({ mode: 'stage', stage: 'compose' }, { costShots: 0 });
      },
    });
  }, [busy, run, say]);


  const batchPaste = useCallback(() => setBatchOpen(true), []);

  const exportDialogues = useCallback(() => {
    if (!shots.length) { Toast.info('没有分镜'); return; }
    const body = shots.map((s, i) => `${i + 1}. ${(s.dialogue || '').replace(/\n/g, ' ')}`).join('\n');
    downloadTxt(`文案-全镜-${shots.length}.txt`, body);
    Toast.success(`已导出 ${shots.length} 镜文案`);
  }, [shots]);

  const importDialogues = useCallback(async () => {
    if (!shots.length) { Toast.info('没有分镜'); return; }
    try {
      const text = await pickTxtFile();
      const { next, applied, byIdx } = applyLinesToShots(shots, text, 'dialogue');
      replaceShots(next);
      say(`已导入文案 ${applied} 镜${byIdx ? `（${byIdx} 行按镜号）` : ''}，点「保存」落盘`, 'ok');
    } catch (e) {
      if (String((e as Error)?.message || e) !== 'cancelled') {
        Toast.error('导入文案失败');
      }
    }
  }, [replaceShots, say, shots]);

  const exportPrompts = useCallback(() => {
    if (!shots.length) { Toast.info('没有分镜'); return; }
    const body = shots.map((s, i) => `${i + 1}. ${(s.prompt || '').replace(/\n/g, ' ')}`).join('\n');
    downloadTxt(`提示词-全镜-${shots.length}.txt`, body);
    Toast.success(`已导出 ${shots.length} 镜提示词`);
  }, [shots]);

  const importPrompts = useCallback(async () => {
    try {
      // 无分镜时走「导入分镜」同通道：整表建板
      if (!shots.length) {
        const { name, text: raw } = await pickStoryboardPromptFile();
        const parsed = parseStoryboardPrompts(raw, name);
        if (!parsed.rows.length) {
          Toast.warning(parsed.warnings[0] || '未能解析出画面提示词');
          return;
        }
        const next = importedRowsToShots(parsed.rows, {
          defaultCamera: String(settings?.default_camera || '推近'),
          defaultSeconds: Number(settings?.default_seconds) || 4,
          genMode: String(settings?.default_gen_mode || settings?.shot_default_gen_mode || 't2i'),
        }) as unknown as Shot[];
        replaceShots(next);
        try { await persistShots({ silent: true, shots: next }); }
        catch (err) { say('保存失败：' + (err as Error).message, 'err'); return; }
        say(`已从提示词建板 ${next.length} 镜（${parsed.format}），可直接批量出图`, 'ok', 6000);
        return;
      }
      const text = await pickTxtFile();
      const { next, applied, byIdx } = applyLinesToShots(shots, text, 'prompt');
      replaceShots(next);
      say(`已导入提示词 ${applied} 镜${byIdx ? `（${byIdx} 行按镜号）` : ''}，点「保存」落盘`, 'ok');
    } catch (e) {
      if (String((e as Error)?.message || e) !== 'cancelled') {
        Toast.error('导入提示词失败');
      }
    }
  }, [replaceShots, say, shots, persistShots, settings?.default_camera, settings?.default_seconds, settings?.default_gen_mode, settings?.shot_default_gen_mode]);


  const clearAllPrompts = useCallback(() => {
    if (!shots.length) { Toast.info('没有分镜'); return; }
    Modal.confirm({
      title: '清空全部生图提示词？',
      content: '将清空所有镜的提示词；点「保存」后落盘。',
      okText: '清空', cancelText: '取消',
      onOk: () => {
        replaceShots(shots.map((s) => ({ ...s, prompt: '' })));
        say('已清空全部提示词（点「保存」落盘）', 'info');
      },
    });
  }, [replaceShots, say, shots]);

  const fillPromptsFromDialogue = useCallback(() => {
    if (!shots.length) { Toast.info('没有分镜'); return; }
    let n = 0;
    const next = shots.map((s) => {
      const d = (s.dialogue || '').trim();
      if (!d) return s;
      n += 1;
      return { ...s, prompt: d };
    });
    if (!n) { Toast.info('文案均为空，无法填充'); return; }
    replaceShots(next);
    say(`已用原文案填充 ${n} 镜提示词（点「保存」落盘）`, 'ok');
  }, [replaceShots, say, shots]);

  const clearAllRefs = useCallback(() => {
    if (!shots.length) { Toast.info('没有分镜'); return; }
    Modal.confirm({
      title: '清空全部生图参考？',
      content: '将清空所有镜的定妆照/场景参考；点「保存」后落盘。',
      okText: '清空', cancelText: '取消',
      onOk: () => {
        replaceShots(shots.map((s) => ({ ...s, ref_image: [''], ref_scene: '' })));
        say('已清空全部生图参考（点「保存」落盘）', 'info');
      },
    });
  }, [replaceShots, say, shots]);

  const setAllGenMode = useCallback((mode: Shot['gen_mode'], label: string) => {
    if (!shots.length) { Toast.info('没有分镜'); return; }
    replaceShots(shots.map((s) => ({ ...s, gen_mode: mode })));
    say(`已将全部镜设为${label}（点「保存」落盘）`, 'ok');
  }, [replaceShots, say, shots]);

  const copyAll = useCallback(async () => {
    if (!shots.length) { say('还没有分镜', 'warn'); return; }
    const txt = shots.map((s) => s.prompt || '').join('\n');
    try {
      await navigator.clipboard.writeText(txt);
      say(`已复制 ${shots.length} 镜提示词到剪贴板`, 'ok');
    } catch {
      Modal.info({
        title: '全部提示词（手动复制）',
        width: 680, okText: '关闭', hasCancel: false,
        content: (
          <TextArea
            value={txt} readOnly autosize={{ minRows: 12, maxRows: 22 }}
          />
        ),
      });
    }
  }, [say, shots]);

  const scriptToShots = useCallback(async () => {
    if (busy) { say('已有任务在跑', 'warn'); return; }
    if (shotsDirty) {
      try { await persistShots({ silent: true }); }
      catch (e) { say('保存分镜表失败：' + (e as Error).message, 'err'); return; }
    }
    setAwaitShotPromptPreview(true);
    const okZ1 = await run({ mode: 'stage', stage: 'zone1' }, { costShots: 0 });
    if (!okZ1) setAwaitShotPromptPreview(false);
  }, [busy, persistShots, run, say, shotsDirty]);

  const previewFirst = useCallback(() => {
    const hit = shots.find((s) => s.artifact?.image || s.artifact?.video);
    if (!hit) {
      Toast.info('还没有可预览的画面；先生成若干镜再点预览');
      return;
    }
    const a = hit.artifact!;
    const url = a.image ? api.artifactUrl(a.image) : api.artifactUrl(a.video!);
    Modal.info({
      title: `预览 · 镜 ${hit.shot_no || hit.index}`,
      width: 560,
      okText: '关闭',
      hasCancel: false,
      content: a.image
        ? <img src={url} alt="preview" style={{ width: '100%', borderRadius: 6 }} />
        : <video src={url} controls style={{ width: '100%', borderRadius: 6 }} />,
    });
  }, [shots]);

  /** 服务端权威：refs/character · refs/scene 文件名（弥补前端 refLib 过期） */
  const [serverSheets, setServerSheets] = useState<{ character: string[]; scene: string[] }>({
    character: [], scene: [],
  });

  const charFilesMerged = useMemo(() => {
    const a = refLib?.character || [];
    const b = serverSheets.character || [];
    return Array.from(new Set([...a, ...b].map(String).filter(Boolean)));
  }, [refLib?.character, serverSheets.character]);
  const sceneFilesMerged = useMemo(() => {
    const a = refLib?.scene || [];
    const b = serverSheets.scene || [];
    return Array.from(new Set([...a, ...b].map(String).filter(Boolean)));
  }, [refLib?.scene, serverSheets.scene]);

  const assetReady = useMemo(
    () => {
      const promptsOnly = isPromptsOnlyMode({
        characters: String(settings?.characters ?? ''),
        scenes: String(settings?.scenes ?? ''),
        characterFiles: charFilesMerged,
        sceneFiles: sceneFilesMerged,
      });
      return computeAssetReadiness({
        characters: String(settings?.characters ?? ''),
        scenes: String(settings?.scenes ?? ''),
        characterFiles: charFilesMerged,
        sceneFiles: sceneFilesMerged,
        requireSheets: true,
        promptsOnly,
      });
    },
    [settings?.characters, settings?.scenes, charFilesMerged, sceneFilesMerged],
  );

  /** 导入分镜（整表）：csv/tsv/txt/md → 替换当前分镜表并落盘 */
  const importStoryboardBoard = useCallback(async () => {
    try {
      const { name, text: raw } = await pickStoryboardPromptFile();
      const parsed = parseStoryboardPrompts(raw, name);
      if (!parsed.rows.length) {
        Toast.warning(parsed.warnings[0] || '未能解析出画面提示词（需含「画面提示词」列或每行一条提示词）');
        return;
      }
      const doReplace = () => {
        const next = importedRowsToShots(parsed.rows, {
          defaultCamera: String(settings?.default_camera || '推近'),
          defaultSeconds: Number(settings?.default_seconds) || 4,
          genMode: String(settings?.default_gen_mode || settings?.shot_default_gen_mode || 't2i'),
        }) as unknown as Shot[];
        replaceShots(next);
        void (async () => {
          try { await persistShots({ silent: true, shots: next }); }
          catch (err) { say('保存失败：' + (err as Error).message, 'err'); return; }
          const soft = isPromptsOnlyMode({
            characters: String(settings?.characters ?? ''),
            scenes: String(settings?.scenes ?? ''),
            characterFiles: charFilesMerged,
            sceneFiles: sceneFilesMerged,
          });
          say(
            `已导入分镜 ${next.length} 镜（${parsed.format}）`
            + (soft ? '；当前为提示词直出通道，批量出图不强制定妆/场景图' : '；若有定妆/场景图将自动挂参考'),
            'ok',
            8000,
          );
        })();
      };
      if (shots.length) {
        Modal.confirm({
          title: `用导入文件替换当前 ${shots.length} 镜？`,
          content: `将写入 ${parsed.rows.length} 镜画面提示词（来自 ${name}）。旧分镜表保存时会自动备份。`,
          okText: '替换并保存',
          cancelText: '取消',
          onOk: doReplace,
        });
      } else {
        doReplace();
      }
    } catch (e) {
      if (String((e as Error)?.message || e) !== 'cancelled') {
        Toast.error('导入分镜失败');
      }
    }
  }, [shots, replaceShots, persistShots, say, settings, charFilesMerged, sceneFilesMerged]);

  /* 从剧本设定「导入画面提示词 / 导入分镜表」跳入：显示横幅点选导入（自动点文件框会被浏览器拦截手势，且 take+依赖重跑会丢标记） */
  const [pendingImport, setPendingImport] = useState<'storyboard' | 'prompts' | null>(null);

  useEffect(() => {
    const kind = consumeOpenImportSticky();
    if (!kind) return;
    setPendingImport(kind);
    Toast.info(
      kind === 'prompts'
        ? '已进入分镜台：请点下方「选择文件导入提示词」或顶栏「导入分镜提示词」'
        : '已进入分镜台：请点下方「选择文件导入分镜」或顶栏「导入分镜提示词」',
    );
  }, []);

  const dismissPendingImport = useCallback(() => {
    setPendingImport(null);
    clearOpenImportSticky();
  }, []);

  const runPendingImport = useCallback(() => {
    const kind = pendingImport;
    dismissPendingImport();
    if (kind === 'prompts') void importPrompts();
    else if (kind === 'storyboard') void importStoryboardBoard();
  }, [pendingImport, dismissPendingImport, importPrompts, importStoryboardBoard]);


  const exportStoryboardBoard = useCallback(() => {
    if (!shots.length) { Toast.info('没有分镜'); return; }
    const csv = exportStoryboardCsv(shots);
    downloadCsv(`分镜表-${shots.length}镜.csv`, csv);
    Toast.success(`已导出 ${shots.length} 镜 CSV`);
  }, [shots]);


  /** 刷新就绪态 + 自动把定妆/场景挂到分镜 meta（生图/生视频前必跑） */
  const ensureAssetRefs = useCallback(async (opts?: { overwrite?: boolean; silent?: boolean }) => {
    const overwrite = !!opts?.overwrite;
    try { await reloadRefLib(); } catch { /* keep */ }
    try {
      const ready = await api.assetsReadiness({ require_sheets: true });
      if (ready?.ok) {
        setServerSheets({
          character: (ready.char_files || []).map(String),
          scene: (ready.scene_files || []).map(String),
        });
      }
    } catch { /* optional */ }
    let bound = 0;
    try {
      const ab = await api.refsAutobind({ overwrite });
      const b = ab?.bind;
      if (ab?.ok && b) {
        bound = Number(b.bound_char || 0) + Number(b.bound_scene || 0);
        if (bound) {
          try { await reloadShots({ force: true, silent: true }); } catch { /* */ }
        }
      }
    } catch { /* optional */ }
    if (!opts?.silent && bound) {
      say(`已自动挂载参考：${bound} 槽（定妆/场景）`, 'ok', 5000);
    }
    return bound;
  }, [reloadRefLib, reloadShots, say]);

  useEffect(() => {
    void ensureAssetRefs({ silent: true });
  }, [ensureAssetRefs]);

  const continuityHints = useMemo(
    () => buildContinuityHints(shots),
    [shots],
  );
  const [showContinuity, setShowContinuity] = useState(false);

  /** 自动写入 @角色/@场景 + 可选自动绑定定妆/场景参考 */
  const handleAutoBindAts = useCallback(async () => {
    if (!shots.length) { say('没有分镜', 'warn'); return; }
    try {
      const { shots: next, changed, addedTotal } = injectAtRefsInShots(
        shots,
        String(settings?.characters ?? ''),
        String(settings?.scenes ?? ''),
      );
      if (changed) {
        replaceShots(next);
        try { await persistShots({ silent: true, shots: next }); } catch { /* keep */ }
      }
      let abMsg = '';
      try {
        const ab = await api.refsAutobind({ overwrite: false });
        const b = ab?.bind;
        if (ab?.ok && b) {
          const n = Number(b.bound_char || 0) + Number(b.bound_scene || 0);
          if (n) {
            abMsg = `；参考绑定 ${n}`;
            try { await reloadShots({ force: true, silent: true }); } catch { /* */ }
          }
        }
      } catch { /* optional */ }
      say(
        changed
          ? `已写入 @：${changed} 镜 / ${addedTotal} 个${abMsg}`
          : (`未新增 @（可能已写入）${abMsg}` || '无需写入'),
        changed ? 'ok' : 'info',
        8000,
      );
    } catch (e) {
      say('自动绑定失败：' + ((e as Error).message || '未知错误'), 'err', 8000);
    }
  }, [shots, settings?.characters, settings?.scenes, replaceShots, persistShots, reloadShots, say]);

  /** 出图前展开 @（有 @ 才改） */
  const expandAtsBeforeGen = useCallback(async (): Promise<boolean> => {
    // 妆造注入（有 look_era 才改）
    try {
      const looked = applyLooksToShots(shots, String(settings?.characters ?? ''));
      if (looked.changed) {
        replaceShots(looked.shots);
        try { await persistShots({ silent: true, shots: looked.shots }); } catch { /* */ }
        say(`出图前已注入 ${looked.changed} 镜妆造描述`, 'info', 4000);
      }
    } catch { /* optional */ }
    const hasAt = shots.some((s) => String(s.prompt || '').includes('@'));
    if (!hasAt) return true;
    const { shots: next, changed, missing } = expandAtRefsForGeneration(
      shots,
      String(settings?.characters ?? ''),
      String(settings?.scenes ?? ''),
    );
    if (!changed) return true;
    replaceShots(next);
    try {
      await persistShots({ silent: true, shots: next });
    } catch (e) {
      say('展开 @ 后保存失败：' + ((e as Error).message || '未知错误'), 'err');
      return false;
    }
    say(
      `出图前已展开 ${changed} 镜 @引用`
      + (missing.length ? `（未匹配 ${missing.slice(0, 4).join('、')}）` : ''),
      missing.length ? 'warn' : 'info',
      6000,
    );
    return true;
  }, [shots, settings?.characters, settings?.scenes, replaceShots, persistShots, say]);

  const runBatchBar = useCallback(async (opts?: { maker?: boolean }) => {
    if (busy) { say('已有任务在跑', 'warn'); return; }
    const maker = !!opts?.maker;
    const keys: Array<BatchKey | MakerBatchKey> = maker
      ? MAKER_BATCH_OPTS.map((o) => o.key).filter((k) => makerBatchSel[k])
      : BATCH_OPTS.map((o) => o.key).filter((k) => batchSel[k]);
    if (!keys.length) { say('请至少勾选一项批量任务', 'warn'); return; }

    const stubs = keys.filter((k) => k === 'reverse' || k === 'video_infer');
    if (stubs.length) {
      Toast.info(`${stubs.map((k) => (k === 'reverse' ? '反推' : '视频推理')).join('、')}暂未接入，已跳过`);
    }
    const realKeys = keys.filter((k) => k !== 'reverse' && k !== 'video_infer') as BatchKey[];

    if (!realKeys.length) return;

    if (realKeys.some((k) => k === 't2i' || k === 'i2i' || k === 'voice' || k === 'i2v')) {
      try { await persistShots({ silent: true, shots }); }
      catch (e) { say('保存失败：' + (e as Error).message, 'err'); return; }
    }

    const doSkip = maker && skipMode === 'skip';
    const contParams = showContinuity ? { continuity_frames: true } : {};

    for (const k of realKeys) {
      if (k === 'zone1') {
        if (doSkip && shots.length > 0) {
          say('已有分镜，跳过推理（跳过已执行）', 'info', 3000);
          continue;
        }
        setAwaitShotPromptPreview(true);
        const ok = await run({ mode: 'stage', stage: 'zone1' }, { costShots: 0 });
        if (!ok) { setAwaitShotPromptPreview(false); say('「剧本→分镜」启动失败，继续下一项', 'warn', 5000); continue; }
        const fin1 = await waitJobDone();
        if (fin1 === 'stopped') { say('任务已停止，批量终止', 'warn', 6000); return; }
        continue;
      }
      if (k === 'voice') {
        let which: 'all' | number[] = 'all';
        let cost = shots.length;
        if (doSkip) {
          const idxs = shots
            .map((s, i) => (!(s.artifact || ({} as Shot['artifact'])).has_voice ? i + 1 : 0))
            .filter((n) => n > 0);
          if (!idxs.length) { say('配音均已执行，已跳过', 'info', 3000); continue; }
          which = idxs; cost = idxs.length;
        }
        const ok = await run({ mode: 'stage', stage: 'voice', shots: which }, { costShots: cost });
        if (!ok) { say('「配音」启动失败，继续下一项', 'warn', 5000); continue; }
        const finV = await waitJobDone();
        if (finV === 'stopped') { say('任务已停止，批量终止', 'warn', 6000); return; }
        if (finV === 'error') say('配音有失败项，继续批量下一项', 'warn', 5000);
        continue;
      }
      if (k === 'i2v') {
        await ensureAssetRefs({ silent: true });
        let which: 'all' | number[] = 'all';
        let cost = shots.length;
        if (doSkip) {
          const idxs = shots
            .map((s, i) => (!(s.artifact || ({} as Shot['artifact'])).has_video ? i + 1 : 0))
            .filter((n) => n > 0);
          if (!idxs.length) { say('视频均已执行，已跳过', 'info', 3000); continue; }
          which = idxs; cost = idxs.length;
        }
        const ok = await run({ mode: 'stage', stage: 'i2v', shots: which, params: contParams }, { costShots: cost });
        if (!ok) { say('「视频生成」启动失败，继续下一项', 'warn', 5000); continue; }
        const finI = await waitJobDone();
        if (finI === 'stopped') { say('任务已停止，批量终止', 'warn', 6000); return; }
        if (finI === 'error') say('视频生成有失败项，继续批量下一项', 'warn', 5000);
        continue;
      }
      if (k === 't2i' || k === 'i2i') {
        await ensureAssetRefs({ silent: true });
        const expandedOk = await expandAtsBeforeGen();
        if (!expandedOk) return;
        // 再算一次：已有定妆/场景图则不拦截
        const promptsOnly = isPromptsOnlyMode({
          characters: String(settings?.characters ?? ''),
          scenes: String(settings?.scenes ?? ''),
          characterFiles: charFilesMerged,
          sceneFiles: sceneFilesMerged,
        });
        const readyNow = computeAssetReadiness({
          characters: String(settings?.characters ?? ''),
          scenes: String(settings?.scenes ?? ''),
          characterFiles: charFilesMerged,
          sceneFiles: sceneFilesMerged,
          requireSheets: true,
          promptsOnly,
        });
        if (isDirectImgIncomplete(settings as Record<string, unknown>)) {
          say(DIRECT_IMG_INCOMPLETE_HINT, 'warn', 12000);
          dispatchOpenSettings({ tab: 'models', section: 'img' });
          return;
        }
        if (shouldBlockBatchZone2(readyNow, shots.length)) {
          say(
            '资产未齐，已阻止全部生图：'
            + readyNow.blockers.join('；')
            + '。请先到「系统设置 → 剧本与设定」生成定妆照和无人场景图。不要只点「全部标记资产已批准」，参考图还没有时批准了也出不了。',
            'warn',
            12000,
          );
          dispatchOpenSettings({ tab: 'script' });
          return;
        } else if (readyNow.promptsOnly) {
          say('提示词直出：批量出图不强制定妆/场景图（有参考图时仍会挂上）', 'info', 5000);
        } else if (readyNow.charSheetCount || readyNow.sceneSheetCount) {
          say(
            `生图将提交参考：定妆 ${readyNow.charSheetCount} · 场景 ${readyNow.sceneSheetCount}`,
            'info',
            4000,
          );
        }
        const idxs: number[] = [];
        const arr = shots.slice();
        let changed = false;
        arr.forEach((s, i) => {
          const art = s.artifact || ({} as Shot['artifact']);
          if (doSkip && art.has_image) return;
          if (s.gen_mode !== k) {
            arr[i] = { ...s, gen_mode: k };
            changed = true;
          }
          idxs.push(i + 1);
        });
        if (changed) {
          replaceShots(arr);
          try { await persistShots({ silent: true, shots: arr }); }
          catch (e) { say('保存失败：' + (e as Error).message, 'err'); return; }
        }
        if (!idxs.length) {
          say(doSkip ? '图片均已执行，已跳过' : '没有分镜', 'warn');
          continue;
        }
        const ok = await run(
          { mode: 'stage', stage: 'zone2', shots: idxs },
          { costShots: idxs.length },
        );
        if (!ok) { say('「出图」启动失败，继续下一项', 'warn', 5000); continue; }
        const finZ = await waitJobDone();
        if (finZ === 'stopped') { say('任务已停止，批量终止', 'warn', 6000); return; }
        if (finZ === 'error') say('出图有失败项，可用「只重试失败镜」补跑', 'warn', 6000);
      }
    }
  }, [busy, batchSel, makerBatchSel, skipMode, persistShots, run, say, shots, replaceShots, assetReady, expandAtsBeforeGen, ensureAssetRefs, settings, charFilesMerged, sceneFilesMerged, showContinuity, retryFailed]);

  const jumpLocate = useCallback(() => {
    const n = Math.max(1, Math.min(shots.length || 1, parseInt(locate, 10) || 1));
    const el = document.getElementById(`drama-shot-${n}`);
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    else say(`找不到镜 ${n}`, 'warn');
  }, [locate, shots.length, say]);

  const markAllAssetsApproved = useCallback(async (): Promise<boolean> => {
    if (!shots.length) {
      say('没有分镜可批准', 'warn');
      return false;
    }
    if (!assetReady.ready && !assetReady.promptsOnly) {
      say(
        '还不能批准：'
        + (assetReady.blockers.join('；') || '定妆照/无人场景图未齐')
        + '。请先到「系统设置 → 剧本与设定」生成定妆照和无人场景图。',
        'warn',
        12000,
      );
      dispatchOpenSettings({ tab: 'script' });
      return false;
    }
    const next = shots.map((s) => ({ ...s, asset_status: 'approved' }));
    // 先改本地计数 0/9 → N/N，再落盘；避免等接口时界面仍显示未批准
    replaceShots(next);
    try {
      const j = await api.approveAllAssets({ params: collect() });
      try { await persistShots({ silent: true, shots: next }); } catch { /* 后端已写 approved */ }
      try {
        const fresh = await api.getShots();
        const loaded = (fresh?.shots || []) as typeof shots;
        const okN = loaded.filter(
          (s) => String(s.asset_status || '').toLowerCase() === 'approved',
        ).length;
        if (okN >= next.length && loaded.length) {
          const confirmed = loaded.map((s) => ({
            ...s,
            asset_status: s.asset_status || 'approved',
          }));
          replaceShots(confirmed);
        } else if (okN < next.length) {
          await persistShots({ silent: true, shots: next });
          replaceShots(next);
        }
      } catch { /* 保持本地 next */ }
      say(
        `已全部标记资产已批准（${j.approved || next.length} 镜）`
        + (j.backup ? '（shots_meta 已备份）' : ''),
        'ok',
        6000,
      );
      return true;
    } catch (e) {
      try {
        await persistShots({ silent: true, shots: next });
        say(`已全部标记资产已批准（${next.length} 镜）`, 'ok');
        return true;
      } catch (e2) {
        say(`批量批准保存失败：${e2 instanceof Error ? e2.message : String(e2)}`, 'err');
        return false;
      }
    }
  }, [assetReady, collect, persistShots, replaceShots, say, shots]);

  const clearAllAssetsApproved = useCallback(async () => {
    if (!shots.length) return;
    // 显式 unapproved：空串在 save_shots 会保留旧 approved，清不掉
    const next = shots.map((s) => ({ ...s, asset_status: 'unapproved' }));
    replaceShots(next);
    try {
      await persistShots({ silent: true, shots: next });
      say(`已清除全部资产批准标记（${next.length} 镜）`, 'info');
    } catch (e) {
      say(`清除批准失败：${e instanceof Error ? e.message : String(e)}`, 'err');
    }
  }, [persistShots, replaceShots, say, shots]);

  const total = shots.length;
  useEffect(() => {
    const onApprove = (ev: Event) => {
      const retry = !!(ev as CustomEvent)?.detail?.retryBatch;
      void (async () => {
        const ok = await markAllAssetsApproved();
        if (ok && retry) {
          say('资产已批准并已保存，正在重新执行批量出图…', 'info', 4000);
          await runBatchBar({ maker: true });
        }
      })();
    };
    window.addEventListener('drama:approve-all-assets', onApprove as EventListener);
    return () => window.removeEventListener('drama:approve-all-assets', onApprove as EventListener);
  }, [markAllAssetsApproved, runBatchBar, say]);

    const approvedCount = useMemo(
    () => shots.filter((s) => String(s.asset_status || '').toLowerCase() === 'approved').length,
    [shots],
  );

  const doneCount = useMemo(
    () => shots.filter((s) => (s.artifact || ({} as Shot['artifact'])).has_image).length,
    [shots],
  );
  const filledPrompt = useMemo(
    () => shots.filter((s) => String(s.prompt || '').trim()).length,
    [shots],
  );
  const charPicked = useMemo(
    () => shots.filter((s) => {
      const v = s.ref_image;
      if (Array.isArray(v)) return v.some((x) => String(x || '').trim());
      return !!String(v || '').trim();
    }).length,
    [shots],
  );

  const episodeTitle = String(settings?.drama_name || '').trim() || '未命名漫剧';

  const engineCh = resolveSbImgChannel(settings as Record<string, unknown>);
  const engineBadge = resolveEngineBadge({
    channel: engineCh,
    channelsReady: boot?.cloud?.img_channels_ready,
    comfyOk: boot?.comfy?.ok,
    comfyDesc: boot?.comfy?.desc,
  });


  return (
    <div className={`drama-sb drama-sb--workbench${makerChrome ? ' drama-sb--maker' : ''}`}>
      <Img2VidSettingsModal visible={vidSettingsOpen} onClose={() => setVidSettingsOpen(false)} />

      <div className="drama-sb-pagescroll">
      <div style={{ margin: '8px 12px 0' }}>
        <PipelineStrip
          active="generate"
          doneThrough={assetReady.ready ? 'scenes' : 'storyboard'}
        />
      </div>
      {pendingImport ? (
        <Banner
          type="info"
          closeIcon={null}
          description={
            <span>
              {pendingImport === 'prompts'
                ? '从设定页跳入 · 导入画面提示词：点下方按钮选择 csv/tsv/txt/md（浏览器不会自动弹出文件框）。'
                : '从设定页跳入 · 导入分镜表：点下方按钮选择 csv/tsv/txt/md（浏览器不会自动弹出文件框）。'}
              <Button
                size="small"
                theme="solid"
                type="primary"
                icon={<IconUpload />}
                style={{ marginLeft: 10 }}
                onClick={() => runPendingImport()}
              >
                {pendingImport === 'prompts' ? '选择文件导入提示词' : '选择文件导入分镜'}
              </Button>
              <Button
                size="small"
                theme="borderless"
                type="tertiary"
                style={{ marginLeft: 6 }}
                onClick={() => dismissPendingImport()}
              >稍后再说</Button>
            </span>
          }
          style={{ margin: '8px 12px 0' }}
        />
      ) : null}
      {!assetReady.ready && total > 1 ? (
        <Banner
          type="warning"
          closeIcon={null}
          description={
            /* 创客式紧凑提示条：一行说完「缺什么 · 去哪补 · 现在能干什么」。
               原文三句里最后一句是重复解释（「批准了也出不了」），
               挪进 title —— 想细看的人悬停即可，不用它霸占三行高度。 */
            <span
              className="drama-sb-assetgate"
              title={
                '资产优先未齐：' + assetReady.blockers.join('；')
                + '。请先到「系统设置 → 剧本与设定」生成定妆照和无人场景图，再回来出图（单镜可旁路）。'
                + '现在点「全部生图」或「全部标记资产已批准」都还不能出图——没有参考图时批准了也会被拦住。'
              }
            >
              <b className="drama-sb-assetgate-head">资产优先未齐</b>
              <span className="drama-sb-assetgate-body">
                {assetReady.blockers.join('；')} · 先去「系统设置 → 剧本与设定」补定妆照 / 无人场景图（单镜可旁路）
              </span>
              <span className="drama-sb-assetgate-acts">
                <Button
                  size="small"
                  theme="solid"
                  type="primary"
                  onClick={() => dispatchOpenSettings({ tab: 'script' })}
                >去生成</Button>
                <Button
                  size="small"
                  theme="borderless"
                  onClick={() => { void ensureAssetRefs({ silent: false }); }}
                >刷新并挂参考</Button>
              </span>
            </span>
          }
          style={{ margin: '8px 12px 0' }}
        />
      ) : assetReady.ready && (assetReady.charSheetCount > 0 || assetReady.sceneSheetCount > 0) && total > 0 ? (
        <Banner
          type="success"
          closeIcon={null}
          description={
            <span>
              资产已齐：定妆 {assetReady.charSheetCount} · 无人场景图 {assetReady.sceneSheetCount}。
              生图 / 生视频将自动提交匹配的 @角色 / @场景 参考（可点顶栏「自动绑定 @与参考」重挂）。
            </span>
          }
          style={{ margin: '8px 12px 0' }}
        />
      ) : null}
      {showContinuity && continuityHints.length > 0 ? (
        <Banner
          type="info"
          closeIcon={null}
          description={
            <div style={{ maxHeight: 160, overflow: 'auto', fontSize: 12, lineHeight: 1.7 }}>
              <b>镜间连贯（轻量提示，非 3D 预演）</b>
              {continuityHints.slice(0, 12).map((h) => (
                <div key={h.index}>
                  镜{h.shotNo} · 首帧：{h.firstFrame} ／ 尾帧：{h.lastFrame}
                </div>
              ))}
              {continuityHints.length > 12 ? <div>…共 {continuityHints.length} 镜</div> : null}
            </div>
          }
          style={{ margin: '8px 12px 0' }}
        />
      ) : null}

      {/* ── 顶栏（创客对齐：退出 | 剧名 | 计数 | 预览/封面/视图/图生视频设置 | SD/Comfy | 导出到剪映）── */}
      <div className="drama-sb-top">
        <div className="drama-sb-title-row">
          <Button
            size="small"
            type="danger"
            theme="solid"
            className="drama-sb-exit"
            icon={<IconChevronLeft />}
            onClick={() => {
              setSbChrome('default');
              setMakerChrome(false);
              requestPage('video-create');
            }}
            title="退出分镜台"
          >退出</Button>
          <Text strong className="drama-sb-ep-title">{episodeTitle}</Text>
          <span className="drama-sb-stat">总分镜({total})</span>
          <span className="drama-sb-stat">已填词({filledPrompt})</span>
          <span className="drama-sb-stat">已选角({charPicked})</span>
          {/* ⚠️ 「已选角」只统计分镜表里**填了角色名**的镜数，不代表参考图真的在盘上。
              实测踩过：9/9 已选角、refs/character 与 refs/scene 全空，
              出图时每张参考图 404。所以这里必须把「名册有、图没有」如实标出来。 */}
          {!assetReady.ready ? (
            <span
              className="drama-sb-stat drama-sb-stat--warn"
              title={'缺少参考图：' + assetReady.blockers.join('；')}
            >缺参考图</span>
          ) : null}
          <span className="drama-sb-stat">已出图({doneCount})</span>
          <Tag size="small" color={approvedCount === total && total > 0 ? 'green' : (approvedCount > 0 ? 'orange' : 'grey')}>
            资产已批准 {approvedCount}/{total}
          </Tag>
          <Button
            size="small"
            theme="solid"
            type="primary"
            icon={<IconUpload />}
            disabled={busy}
            title="导入分镜画面提示词（csv/tsv/txt/md），空板可直接建板后批量出图"
            onClick={() => { clearOpenImportSticky(); setPendingImport(null); void importStoryboardBoard(); }}
          >导入分镜提示词</Button>
          <Button
            theme="light" type="secondary"
            title="预览并编辑当前画面提示词；认可后确认进分镜台"
            onClick={() => {
              if (!shots.length) {
                say('没有分镜：将打开预览空行，可手填或回设定页按剧本生成草稿。', 'info', 6000);
              }
              try {
                setOpenShotPromptPreview(true);
              } catch (e) {
                say('打开预览失败：' + ((e as Error).message || '未知错误'), 'err', 8000);
              }
            }}
          >预览提示词</Button>
          <Button
            size="small"
            theme="light"
            type="secondary"
            icon={<IconUpload />}
            disabled={busy}
            title="仅覆写生图提示词；无分镜时等同整表导入"
            onClick={() => { clearOpenImportSticky(); setPendingImport(null); void importPrompts(); }}
          >导入提示词</Button>
          <Button
            size="small"
            theme="light"
            type="secondary"
            icon={<IconSync />}
            disabled={busy || !total}
            title="按角色/场景设定写入 @，并自动绑定定妆照/场景图参考"
            onClick={() => void handleAutoBindAts()}
          >自动绑定 @与参考</Button>
          <Button
            size="small"
            theme="borderless"
            type="tertiary"
            disabled={!total}
            title="显示/隐藏镜间首帧·尾帧连贯提示"
            onClick={() => setShowContinuity((v) => !v)}
          >{showContinuity ? '隐藏连贯提示' : '镜间连贯'}</Button>
          {total > 0 && approvedCount < total && assetReady.ready && (
            <Button
              size="small"
              type="warning"
              theme="solid"
              icon={<IconShield />}
              disabled={busy}
              onClick={() => void markAllAssetsApproved()}
              title="资产已齐后一键将本集全部分镜标为 approved（仍保留门闸；不永久关闭）"
            >全部标记资产已批准</Button>
          )}
          {total > 0 && approvedCount === total && (
            <Button
              size="small"
              type="tertiary"
              theme="borderless"
              disabled={busy}
              onClick={() => void clearAllAssetsApproved()}
              title="清除本集全部资产批准标记"
            >清除批准</Button>
          )}
          {shotsDirty && <Tag size="small" color="orange">有未保存改动</Tag>}
          <span style={{ flex: '1 1 auto' }} />
          <Space spacing={6} wrap>
            <Button size="small" type="tertiary" theme="light" icon={<IconEyeOpened />}
              onClick={previewFirst} disabled={!total}>预览</Button>
            <Button size="small" type="tertiary" theme="light" icon={<IconImage />}
              onClick={() => requestPage('cover')}>封面</Button>
            <Dropdown
              trigger="click"
              position="bottomLeft"
              clickToHide={false}
              render={(
                <Dropdown.Menu className="drama-sb-view-menu">
                  <Dropdown.Item
                    icon={<IconEyeOpened />}
                    onClick={() => setViewMode((m) => (m === 'compact' ? 'row' : 'compact'))}
                  >
                    {viewMode === 'compact' ? '精简视图（开）' : '精简视图'}
                  </Dropdown.Item>
                  {VIEW_COL_ITEMS.map((it) => (
                    <Dropdown.Item
                      key={it.key}
                      onClick={() => toggleViewCol(it.key)}
                    >
                      <Checkbox
                        checked={!!viewCols[it.key]}
                        aria-label={it.label}
                      />
                      <span className="drama-sb-view-menu-label">{it.label}</span>
                    </Dropdown.Item>
                  ))}
                </Dropdown.Menu>
              )}
            >
              <Button
                size="small"
                type="tertiary"
                theme="light"
                className={`drama-sb-view-btn${viewMode === 'compact' ? ' is-compact' : ''}`}
                icon={<IconCaretdown />}
                iconPosition="right"
              >视图</Button>
            </Dropdown>
            <Button size="small" type="tertiary" theme="light" icon={<IconSetting />}
              onClick={() => setVidSettingsOpen(true)}>图生视频设置</Button>
            <span className="drama-sb-engine" title={engineBadge.title}>
              <Select
                size="small"
                className="drama-sb-engine-select"
                value={engineCh}
                optionList={SB_ENGINE_OPTS}
                style={{ width: 168 }}
                onChange={(v) => {
                  const ready = buildChannelReady(settings as Record<string, unknown>);
                  const { channel: next, warn } = resolveImgChannelSelect(String(v), ready);
                  setSetting('img_channel', next);
                  if (warn) say(warn, 'warn', 8000);
                  if (next === 'remote' && !settings.video_local) {
                    setSetting('video_local', true);
                  }
                }}
              />
              <Tag size="small" color={engineBadge.ok ? 'green' : 'red'}>
                {engineBadge.label}
              </Tag>
            </span>
            {!makerChrome && (
              <Button
                size="small"
                type="primary"
                theme="solid"
                icon={<IconSave />}
                onClick={() => void persistShots()}
              >{shotsDirty ? '保存 ●' : '保存'}</Button>
            )}
            {makerChrome && shotsDirty && (
              <Button
                size="small"
                type="tertiary"
                theme="light"
                icon={<IconSave />}
                onClick={() => void persistShots()}
              >保存 ●</Button>
            )}
            <Button
              size="small"
              theme="solid"
              type="primary"
              className="drama-sb-jy-export"
              onClick={() => Toast.info('导出到剪映暂未接入')}
              title="暂未接入剪映导出"
            >导出到剪映</Button>
          </Space>
        </div>

        {!makerChrome && (
        <div className="drama-sb-tools-wrap">
          <Button
            size="small"
            theme="borderless"
            type="tertiary"
            className="drama-sb-tools-toggle"
            onClick={() => setShowDramaTools((v) => !v)}
          >{showDramaTools ? '收起漫剧工具 ▴' : '展开漫剧工具（刷新 / 批量 / 合成 / 体检）▾'}</Button>
          {showDramaTools && (
            <div className="drama-sb-tools">
              <Space spacing={6} wrap>
                <Button size="small" icon={<IconRefresh />}
                  onClick={() => void reloadShots({ force: true })}>刷新</Button>
                <Button size="small" icon={<IconFile />} onClick={batchPaste}
                  disabled={!total}>批量粘贴提示词</Button>
                <Button size="small" icon={<IconCopy />} onClick={() => void copyAll()}
                  disabled={!total}>复制全部</Button>
                <Button size="small" icon={<IconPlus />} onClick={() => void scriptToShots()}
                  disabled={busy}>剧本 → 分镜</Button>
              </Space>
              <span className="drama-sb-tools-sep" />
              <Space spacing={6} wrap>
                <Button size="small" icon={<IconPlay />} disabled={busy || !total}
                  onClick={() => void genMany(false)}>生成全部</Button>
                <Button size="small" disabled={busy || !total}
                  onClick={() => void genMany(true)}>只补缺失</Button>
                <Button size="small" icon={<IconVideo />} disabled={busy || !total}
                  onClick={() => void compose()}>合成成片</Button>
                <Button size="small" icon={<IconShield />} disabled={!total}
                  onClick={() => {
                    setShowCons(true);
                    void loadConsistency();
                    window.setTimeout(() => {
                      document.getElementById('drama-cons-anchor')
                        ?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                    }, 50);
                  }}>
                  一致性检查
                </Button>
                <Button size="small" icon={<IconPulse />} disabled={!total}
                  onClick={() => {
                    setShowNts(true);
                    void loadNts();
                    window.setTimeout(() => {
                      document.getElementById('drama-nts-anchor')
                        ?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                    }, 50);
                  }}>
                  剧情体检
                </Button>
              </Space>
            </div>
          )}
        </div>
        )}
      </div>

      {/* ── 分镜全局参数条（创客对齐）── */}
      <ShotGlobalsPanel />

      {(showNts || showCons) && (
        <div className="drama-sb-extra-panels">
          {showNts && <div id="drama-nts-anchor"><NtsPanel /></div>}
          {showCons && <div id="drama-cons-anchor"><ConsistencyPanel /></div>}
          <Button
            size="small"
            theme="borderless"
            type="tertiary"
            onClick={() => { setShowNts(false); setShowCons(false); }}
          >收起体检 / 一致性面板</Button>
        </div>
      )}

      {/* ── 表头+分镜列表：同一横向滚动容器（左右进度条可见）── */}
      <div className="drama-sb-shotpane">
      <div
        className={`drama-sb-colhead${viewMode === 'compact' ? ' is-compact' : ''}`}
        style={{ gridTemplateColumns: colTemplateHead }}
        aria-hidden={total === 0}
      >
        <span className="drama-sb-colhead-ord">序号</span>
        <span className="drama-sb-colhead-cell">文案
          <ColheadMenu items={[
            { key: 'quick', label: '快速分镜', onClick: () => { void scriptToShots(); } },
            { key: 'ex-sb', label: '导出分镜', icon: <IconDownload />, onClick: exportStoryboardBoard },
            { key: 'im-sb', label: '导入分镜', icon: <IconUpload />, onClick: () => { void importStoryboardBoard(); } },
            { key: 'ai', label: '智能改写', icon: <IconEdit />, onClick: () => stubToast('智能改写') },
            { key: 'ex-dlg', label: '导出文案', icon: <IconDownload />, onClick: exportDialogues },
            { key: 'im-dlg', label: '导入文案', icon: <IconUpload />, onClick: () => { void importDialogues(); } },
            { key: 'fr', label: '查找替换', icon: <IconSearch />, onClick: () => stubToast('查找替换') },
          ]} />
        </span>
        {viewCols.style && (
        <span className="drama-sb-colhead-cell drama-sb-colhead-cell-style">风格角色
          <ColheadMenu items={[
            { key: 'add', label: '+风格角色', onClick: () => stubToast('+风格角色') },
            { key: 'ext', label: '角色提取', onClick: () => stubToast('角色提取') },
            { key: 'match', label: '角色匹配', onClick: () => stubToast('角色匹配') },
            { key: 'scene', label: '场景提取', onClick: () => stubToast('场景提取') },
            { key: 'off', label: '全部禁用', icon: <IconClear />, onClick: () => stubToast('全部禁用') },
          ]} />
        </span>
        )}
        {viewCols.prompt && (
        <span className="drama-sb-colhead-cell drama-sb-colhead-cell-prompt">生图提示词
          <ColheadMenu items={[
            { key: 'pick', label: '选取提示词', onClick: () => stubToast('选取提示词') },
            { key: 'fill', label: '原文案填充', icon: <IconFile />, onClick: fillPromptsFromDialogue },
            { key: 'im-p', label: '导入提示词', icon: <IconUpload />, onClick: () => { void importPrompts(); } },
            { key: 'ex-p', label: '导出提示词', icon: <IconDownload />, onClick: exportPrompts },
            { key: 'clr-p', label: '清空提示词', icon: <IconDelete />, onClick: clearAllPrompts },
            { key: 'fr-p', label: '查找和替换', icon: <IconSearch />, onClick: () => stubToast('查找和替换') },
          ]} />
        </span>
        )}
        {viewCols.refs && (
        <span className="drama-sb-colhead-cell drama-sb-colhead-cell-refs">生图参考
          <Button size="small" theme="solid" type="primary" className="drama-sb-colhead-dd"
            onClick={clearAllRefs}>清空</Button>
        </span>
        )}
        {viewCols.vprompt && (
        <span className="drama-sb-colhead-cell drama-sb-colhead-cell-vprompt">视频提示词
          <Button size="small" theme="borderless" type="tertiary" className="drama-sb-colhead-clear"
            onClick={() => stubToast('清空视频提示词')}>清空</Button>
        </span>
        )}
        {viewCols.endframe && (
        <span className="drama-sb-colhead-cell drama-sb-colhead-cell-endframe">视频尾帧
          <Button size="small" theme="borderless" type="tertiary" className="drama-sb-colhead-clear"
            onClick={() => stubToast('清空视频尾帧')}>清空</Button>
        </span>
        )}
        <span className="drama-sb-colhead-cell">选中
          <ColheadMenu items={[
            { key: 'lock', label: '锁定全部', icon: <IconLock />, onClick: () => stubToast('锁定全部') },
            { key: 'unlock', label: '解锁全部', icon: <IconUnlock />, onClick: () => stubToast('解锁全部') },
            { key: 'rand', label: '随机翻转', onClick: () => stubToast('随机翻转') },
            { key: 'flip', label: '全部翻转', icon: <IconSync />, onClick: () => stubToast('全部翻转') },
            { key: 'unflip', label: '解除翻转', icon: <IconClear />, onClick: () => stubToast('解除翻转') },
            { key: 'im-img', label: '导入图片', icon: <IconUpload />, onClick: () => stubToast('导入图片') },
            { key: 'img-mode', label: '图片模式', icon: <IconImage />, onClick: () => setAllGenMode('t2i', '图片模式(文生图)') },
            { key: 'vid-mode', label: '视频模式', icon: <IconVideo />, onClick: () => setAllGenMode('i2v', '视频模式') },
            { key: 'vid-first', label: '视频优先', icon: <IconVideo />, onClick: () => stubToast('视频优先') },
          ]} />
        </span>
        <span className="drama-sb-colhead-cell">第1张
          <span className="drama-sb-colhead-row">
            <ColheadMenu label="选择" items={[
              { key: 'v1', label: '第1张', onClick: () => stubToast('选择第1张') },
              { key: 'v2', label: '第2张', onClick: () => stubToast('选择第2张') },
              { key: 'v3', label: '第3张', onClick: () => stubToast('选择第3张') },
            ]} />
            <Button size="small" theme="borderless" type="tertiary" className="drama-sb-colhead-clear"
              onClick={() => stubToast('清空第1张')}>清空</Button>
          </span>
        </span>
        {viewCols.fx && (
        <span className="drama-sb-colhead-cell drama-sb-colhead-fx">特效</span>
        )}
        <span className="drama-sb-colhead-cell">上下
          <ColheadMenu label="上下" items={[
            { key: 'up-all', label: '全部上移', onClick: () => stubToast('全部上移') },
            { key: 'down-all', label: '全部下移', onClick: () => stubToast('全部下移') },
            { key: 'rev', label: '反转顺序', onClick: () => stubToast('反转顺序') },
          ]} />
        </span>
        <span className="drama-sb-colhead-cell">操作
          <ColheadMenu label="操作" items={[
            { key: 'clr-in-sfx', label: '清空入场音效', onClick: () => stubToast('清空入场音效') },
            { key: 'clr-tr-sfx', label: '清空转场音效', onClick: () => stubToast('清空转场音效') },
            { key: 'clr-in-anim', label: '清空入场动画', onClick: () => stubToast('清空入场动画') },
            { key: 'clr-out-anim', label: '清空出场动画', onClick: () => stubToast('清空出场动画') },
            { key: 'clr-tr-anim', label: '清空转场动画', onClick: () => stubToast('清空转场动画') },
            { key: 'clr-fx-anim', label: '清空特效动画', onClick: () => stubToast('清空特效动画') },
          ]} />
        </span>
      </div>


      {total === 0 ? (
        <div className="drama-empty">
          还没有分镜。<br />
          小云雀流程：开始原创（风格+比例）→ 全局定妆/无人场景 → 再来本页出图。<br />
          也可在「系统设置 → 剧本与设定」粘贴后点「剧本 → 分镜」。
        </div>
      ) : (
        <div className={`drama-shotgrid drama-shotgrid--table drama-sb-shotlist${viewMode === 'compact' ? ' is-compact' : ''}`}>
          {shots.map((s, i) => (
            <div id={`drama-shot-${i + 1}`} key={s.sid || i}>
              <ShotCard
                shot={s}
                index={i}
                total={total}
                onMove={move}
                onAction={action}
                viewCols={viewCols}
                colTemplate={colTemplateRow}
              />
              {showContinuity && continuityHints[i] ? (
                <div
                  className="drama-continuity-hint"
                  style={{
                    fontSize: 11,
                    color: 'var(--semi-color-text-2)',
                    padding: '2px 10px 8px',
                    lineHeight: 1.5,
                  }}
                >
                  首帧：{continuityHints[i].firstFrame}
                  <span style={{ margin: '0 8px', opacity: 0.5 }}>|</span>
                  尾帧：{continuityHints[i].lastFrame}
                </div>
              ) : null}
            </div>
          ))}
        </div>
      )}

      </div>{/* /.drama-sb-shotpane */}
      </div>{/* /.drama-sb-pagescroll */}

      {/* ── 底部批量条：创客 chrome = 一键批量任务（硬保证展示，非 ShotCard AI推理/预览/上传）── */}
      {makerChrome ? (
        <div className="drama-sb-batch drama-sb-batch--chuangke drama-maker-batch" data-drama-maker-batch="1" role="region" aria-label="一键批量任务">
          {/* ⭐ 项目进度：七段阶段条常驻（跑批时点亮当前阶段 + 镜级进度 + 预计剩余） */}
          <JobStageStrip compact style={{ flexWrap: 'nowrap', overflow: 'hidden' }} />
          <Text strong size="small" className="drama-sb-batch-label">一键批量任务:</Text>
          <div className="drama-sb-batch-opts">
            {MAKER_BATCH_OPTS.map((o) => (
              <Checkbox
                key={o.key}
                checked={!!makerBatchSel[o.key]}
                onChange={(e) => {
                  const on = Boolean(e.target.checked);
                  if (on && o.stub) {
                    Toast.info(`${o.label}暂未接入`);
                  }
                  setMakerBatchSel((prev) => ({ ...prev, [o.key]: on }));
                }}
              >
                <span title={o.tip}>{o.label}</span>
              </Checkbox>
            ))}
          </div>
          <Select
            size="small"
            className="drama-sb-batch-skip"
            style={{ width: 140 }}
            value={skipMode}
            optionList={[
              { label: '跳过已执行任务', value: 'skip' },
              { label: '全部重新执行', value: 'rerun' },
            ]}
            onChange={(v) => setSkipMode((v as 'skip' | 'rerun') || 'skip')}
          />
          <div className="drama-sb-batch-actions">
            {total > 0 && approvedCount < total && assetReady.ready && (
              <Button
                size="small"
                type="tertiary"
                theme="light"
                icon={<IconShield />}
                disabled={busy}
                title="资产已齐后一键批准并保存（保留门闸）"
                onClick={() => void markAllAssetsApproved()}
              >全部标记资产已批准</Button>
            )}
            <Button
              theme="solid"
              type="primary"
              icon={<IconPlay />}
              disabled={busy}
              className="drama-sb-batch-start"
              onClick={() => void runBatchBar({ maker: true })}
            >开始</Button>
          <Button
            size="small"
            type="warning"
            theme="light"
            disabled={busy}
            onClick={() => void retryFailed()}
            title="对标开源批处理隔离：只重跑最近失败的镜，成功镜不动"
          >只重试失败镜</Button>
            <Button
              size="small"
              theme="borderless"
              type="tertiary"
              className="drama-sb-batch-power"
              icon={<IconStop />}
              disabled={!busy}
              title="停止当前任务"
              onClick={() => void stop()}
            />
            <Button
              size="small"
              className="drama-sb-batch-log"
              icon={<IconTerminal />}
              onClick={() => window.dispatchEvent(new Event('drama:open-log'))}
            >日志</Button>
            <span className="drama-sb-locate">
              定位
              <Input
                size="small"
                value={locate}
                onChange={setLocate}
                style={{ width: 56, marginLeft: 6 }}
                onEnterPress={jumpLocate}
              />
            </span>
          </div>
        </div>
      ) : (
        <div className="drama-sb-batch">
        {/* ⭐ 项目进度：七段阶段条常驻（非创客 chrome 变体） */}
        <JobStageStrip compact style={{ flexWrap: 'nowrap', overflow: 'hidden' }} />
        <Text strong size="small">一键批量任务</Text>
        <div className="drama-sb-batch-opts">
          {BATCH_OPTS.map((o) => (
            <Checkbox
              key={o.key}
              checked={!!batchSel[o.key]}
              onChange={(e) => setBatchSel((prev) => ({
                ...prev, [o.key]: Boolean(e.target.checked),
              }))}
            >
              <span title={o.tip}>{o.label}</span>
            </Checkbox>
          ))}
          <Checkbox
            checked={false}
            onChange={() => Toast.info('反推暂未接入')}
          >反推</Checkbox>
          <Checkbox
            checked={false}
            onChange={() => Toast.info('高清修复暂未接入')}
          >高清修复</Checkbox>
          <Checkbox
            checked={false}
            onChange={() => Toast.info('超清放大暂未接入')}
          >超清放大</Checkbox>
        </div>
        <Space spacing={8} wrap>
          <Button
            theme="solid" type="primary" icon={<IconPlay />}
            disabled={busy}
            onClick={() => void runBatchBar()}
          >开始</Button>
          <span className="drama-sb-locate">
            定位
            <Input
              size="small"
              value={locate}
              onChange={setLocate}
              style={{ width: 64, marginLeft: 6 }}
              onEnterPress={jumpLocate}
            />
            <Button size="small" style={{ marginLeft: 4 }} onClick={jumpLocate}>跳转</Button>
          </span>
          <Button
            size="small"
            className="drama-sb-jy-export"
            onClick={() => Toast.info('导出到剪映暂未接入')}
          >导出到剪映</Button>
          <Text type="tertiary" size="small">
            剪映导出 / 反推 / 高清修复 / 超清放大为占位；成片请用「合成成片」。
          </Text>
        </Space>
      </div>
      )}

      <BatchPasteModal
        visible={batchOpen}
        onCancel={() => setBatchOpen(false)}
        onApply={(text) => {
          const lines = text.split('\n');
          const arr = shots.slice();
          let applied = 0, byIdx = 0, seq = 0;
          lines.forEach((raw) => {
            const line = raw.trim();
            if (!line) return;
            const m = /^(?:镜\s*)?(\d+)\s*[.、|:：)）]\s*(.+)$/.exec(line);
            let target = -1;
            let text2 = line;
            if (m) { target = Number(m[1]) - 1; text2 = m[2].trim(); byIdx++; }
            else { target = seq; }
            if (target >= 0 && target < arr.length && text2) {
              arr[target] = { ...arr[target], prompt: text2 };
              applied++;
            }
            seq++;
          });
          replaceShots(arr);
          setBatchOpen(false);
          say(`已批量写入 ${applied} 镜提示词${byIdx ? `（其中 ${byIdx} 行按镜号定位）` : ''}，点「保存」落盘`, 'ok');
        }}
        initial={shots.map((s) => s.prompt || '').join('\n')}
        count={total}
      />
    </div>
  );
}

function BatchPasteModal({ visible, onCancel, onApply, initial, count }: {
  visible: boolean;
  onCancel: () => void;
  onApply: (text: string) => void;
  initial: string;
  count: number;
}) {
  const [text, setText] = useState(initial);
  const [lastVisible, setLastVisible] = useState(visible);
  if (visible !== lastVisible) {
    setLastVisible(visible);
    if (visible) setText(initial);
  }
  const n = text.split('\n').filter((x) => x.trim()).length;

  return (
    <Modal
      title={`批量粘贴提示词（共 ${count} 镜）`}
      visible={visible}
      onCancel={onCancel}
      onOk={() => onApply(text)}
      okText="应用"
      cancelText="取消"
      width={680}
    >
      <Text type="tertiary" size="small" style={{ display: 'block', marginBottom: 8, lineHeight: 1.9 }}>
        每行一镜，第 1 行 → 镜 1，第 2 行 → 镜 2，依次覆盖。<br />
        也可带镜号前缀指定：<code className="drama-mono">3. 提示词</code> /
        <code className="drama-mono">镜3：提示词</code> /
        <code className="drama-mono">3|提示词</code>
      </Text>
      <TextArea
        value={text}
        onChange={setText}
        autosize={{ minRows: 12, maxRows: 22 }}
        placeholder={'镜1的提示词…\n镜2的提示词…'}
        spellCheck={false}
      />
      <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 8 }}>
        当前非空行 {n} / 目标 {count} 镜
      </Text>
    </Modal>
  );
}
