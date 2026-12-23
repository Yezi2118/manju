/* ══════════════════════════════════════════════════════════════════
   分镜卡 —— 横向列布局（对齐「开始原创」截图：一文案/风格/提示词/参考/选中/版本/运镜/操作）
   · 每镜一行 CSS grid，不再叠成竖向卡片
   · 生成入口仍走 genThis → useRunner 真 stage；高清修复/超清放大无后端，明确标暂无
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useMemo, useRef, useState } from 'react';
import {
  Button, Dropdown, Input, InputNumber, Select, Switch, Tag, TextArea, Tooltip, Typography,
} from '@douyinfe/semi-ui';
import { SeedField } from './SeedField';
import {
  IconPlus, IconDelete, IconArrowUp, IconArrowDown, IconScissors,
  IconInherit, IconRefresh, IconImage, IconVideo, IconUpload, IconPlay,
} from '@douyinfe/semi-icons';
import * as api from '../api';
import type { Shot } from '../api/types';
import { useApp } from '../store/AppContext';
import { useRunner } from '../hooks/useRunner';
import { dispatchOpenSettings } from '../hotkeys';
import { isDirectImgIncomplete, DIRECT_IMG_INCOMPLETE_HINT } from '../channelHygiene';
import { jobProgressPct } from '../hooks/useProgress';
import { GEN_MODES, GEN_MODE_LABEL, REF_IMG_EXTS, REF_IMG_MAX_MB,
  REF_VID_EXTS, REF_VID_MAX_MB, stageOfMode } from '../store/fields';
import { listLookOptions } from '../benchmarkFlow';

const { Text } = Typography;

const STATUS_LABEL: Record<string, string> = {
  empty: '未生成', done: '已完成', generating: '生成中', failed: '失败',
};

/** FX 列 UI-only 选项（无 CapCut/剪映后端；仅本卡本地 state） */
type FxUiKey = 'transition' | 'entrance' | 'exit' | 'effect' | 'frame' | 'inSfx' | 'trSfx';
type FxUiState = Record<FxUiKey, string | undefined>;

const FX_NONE = { label: '无', value: '' };

const FX_TRANSITION_OPTS = [
  FX_NONE,
  { label: '淡入淡出', value: 'fade' },
  { label: '溶解', value: 'dissolve' },
  { label: '擦除', value: 'wipe' },
  { label: '推入', value: 'push' },
  { label: '滑动', value: 'slide' },
  { label: '缩放', value: 'zoom' },
];
const FX_ENTRANCE_OPTS = [
  FX_NONE,
  { label: '淡入', value: 'fade_in' },
  { label: '飞入', value: 'fly_in' },
  { label: '放大', value: 'zoom_in' },
  { label: '弹入', value: 'bounce_in' },
  { label: '擦入', value: 'wipe_in' },
];
const FX_EXIT_OPTS = [
  FX_NONE,
  { label: '淡出', value: 'fade_out' },
  { label: '飞出', value: 'fly_out' },
  { label: '缩小', value: 'zoom_out' },
  { label: '弹出', value: 'bounce_out' },
  { label: '擦出', value: 'wipe_out' },
];
const FX_EFFECT_OPTS = [
  FX_NONE,
  { label: '模糊', value: 'blur' },
  { label: '发光', value: 'glow' },
  { label: '震动', value: 'shake' },
  { label: '闪白', value: 'flash' },
  { label: '老电影', value: 'oldfilm' },
  { label: '粒子', value: 'particle' },
];
const FX_FRAME_OPTS = [
  { label: '从上到下', value: 'ttb' },
  { label: '从下到上', value: 'btt' },
];
const FX_IN_SFX_OPTS = [
  FX_NONE,
  { label: '叮', value: 'ding' },
  { label: '嗖', value: 'whoosh' },
  { label: '鼓点', value: 'drum' },
  { label: '拍板', value: 'clap' },
  { label: '铃声', value: 'bell' },
];
const FX_TR_SFX_OPTS = [
  FX_NONE,
  { label: '嗖', value: 'whoosh' },
  { label: '咔嚓', value: 'cut' },
  { label: '回响', value: 'echo' },
  { label: '冲击', value: 'impact' },
  { label: '静音过渡', value: 'mute' },
];

/** 风格角色：定妆库为空时仍可下拉（风格包名 + stub）——仅「风格角色」列使用 */
const STUB_STYLE_CHARS = ['日系赛璐璐', '韩式条漫风', '国漫厚涂写实', '水墨国风', '美式超英风', '影视级全3D', 'Q版三头身'];
/** AI推理旁「+选取」：推理设定模式（标准分镜等），禁止混入角色/风格资产名 */
const STUB_INFER_MODES = ['标准分镜', '细腻描写', '简洁分镜', '电影感分镜', 'Next Scene 链式分镜'];
/** 创客对齐：音色下拉 stub（免费男频/…）；boot.presets.voices 优先 */
const STUB_VOICES = ['免费男频', '免费女频', '云希·男声', '晓晓·女声'];

function uniqLabels(items: string[]): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  for (const raw of items) {
    const s = String(raw || '').trim();
    if (!s || seen.has(s)) continue;
    seen.add(s);
    out.push(s);
  }
  return out;
}

/** 从设定「角色」文本抽名字（行首 / 冒号前），作下拉补充 */
function namesFromCharactersSetting(raw: unknown): string[] {
  const t = String(raw ?? '').trim();
  if (!t) return [];
  return t.split(/\r?\n/).map((line) => {
    const s = line.trim();
    if (!s) return '';
    const m = s.split(/[:：|｜\t]/)[0] || s;
    return m.trim().slice(0, 32);
  }).filter(Boolean).slice(0, 24);
}


/** 定妆照名字列表。恒返回至少一个元素（空时是 ['']）。 */
function charNames(s: Shot): string[] {
  const v = s.ref_image;
  if (Array.isArray(v)) return v.length ? v.map((x) => String(x ?? '')) : [''];
  if (typeof v === 'string' && v) return v.split('|').map((x) => x.trim());
  return [''];
}

/** 素材库文件按资产分组（去掉 _vN 变体后同名归一组），定稿在前、版本降序。 */
function groupRefAssets(files: string[] | undefined): {
  name: string; final?: string; versions: { file: string; n: number }[];
}[] {
  const map = new Map<string, { name: string; final?: string; versions: { file: string; n: number }[] }>();
  for (const f of files || []) {
    const stem = String(f).replace(/\.(png|jpe?g|webp|bmp)$/i, '');
    const m = /^(.*?)_v(\d+)$/.exec(stem);
    const name = m ? m[1] : stem;
    const n = m ? Number(m[2]) : 0;
    let e = map.get(name);
    if (!e) {
      e = { name, versions: [] };
      map.set(name, e);
    }
    if (m) e.versions.push({ file: String(f), n });
    else e.final = String(f);
  }
  const out = Array.from(map.values());
  out.forEach((e) => e.versions.sort((a, b) => b.n - a.n));
  return out;
}

/** 有参考 / ControlNet 时，提示词宜含人物+动作。 */
function missingPersonAction(prompt: string, extraNames?: string[]): string[] {
  const textp = String(prompt || '');
  const personKw = [
    '人', '男', '女', '角色', '他', '她', '少年', '少女', '老人', '小孩',
    '人物', '主角', '配角', '男子', '女子', '先生', '小姐',
    'person', 'man', 'woman', 'boy', 'girl', 'character', 'he ', 'she ',
  ];
  const actionKw = [
    '站', '坐', '走', '跑', '看', '望', '说', '笑', '哭', '举', '持', '握',
    '推', '拉', '打', '抱', '跪', '躺', '飞', '跳', '转身', '回头', '动作',
    '表情', '挥', '指', '点头', '摇头', '直视', '攥', '跨',
    'stand', 'sit', 'walk', 'run', 'look', 'hold', 'action', 'pose', 'smile',
  ];
  const low = textp.toLowerCase();
  const names = (extraNames || []).map((x) => String(x || '').trim()).filter((n) => n.length >= 2);
  const hasNamed = names.some((n) => textp.includes(n));
  const hasPerson = hasNamed
    || personKw.some((k) => (/^[\x00-\x7f]+$/.test(k) ? low.includes(k.toLowerCase()) : textp.includes(k)));
  const hasAction = actionKw.some((k) => (/^[\x00-\x7f]+$/.test(k) ? low.includes(k.toLowerCase()) : textp.includes(k)));
  const miss: string[] = [];
  if (!hasPerson) miss.push('人物');
  if (!hasAction) miss.push('动作');
  return miss;
}

interface Props {
  shot: Shot;
  index: number;
  total: number;
  onMove: (from: number, to: number) => void;
  onAction: (act: 'add' | 'add-before' | 'split' | 'merge' | 'merge-up' | 'up' | 'down' | 'del', index: number) => void;
  viewCols?: {
    style: boolean;
    fx: boolean;
    prompt: boolean;
    refs: boolean;
    vprompt: boolean;
    endframe: boolean;
  };
  colTemplate?: string;
}

export function ShotCard({ shot, index, total, onMove, onAction, viewCols, colTemplate }: Props) {
  const {
    patchShot, reloadRefLib, refLib, episodeDir, say, busy, persistShots,
    snap, cons, boot, settings, setSetting, reloadShots} = useApp();
  const { run } = useRunner();
  const cameraVocab = boot?.camera_vocab;
  const fileRef = useRef<HTMLInputElement | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [target, setTarget] = useState<{ kind: 'char' | 'scene' | 'video'; slot?: number }>(
    { kind: 'char' },
  );
  const [previewing, setPreviewing] = useState(false);
  const [styleDisabled, setStyleDisabled] = useState(false);
  /** FX 列本地 UI 态（不落盘 / 不调 CapCut） */
  const [fxUi, setFxUi] = useState<FxUiState>({
    transition: undefined,
    entrance: undefined,
    exit: undefined,
    effect: undefined,
    frame: undefined,
    inSfx: undefined,
    trSfx: undefined,
  });
  const setFx = useCallback((key: FxUiKey, v: unknown) => {
    const s = v == null || v === '' ? undefined : String(v);
    setFxUi((prev) => ({ ...prev, [key]: s }));
  }, []);
  const [videoPromptUi, setVideoPromptUi] = useState('');
  const [endFrameName, setEndFrameName] = useState('');
  const cols = viewCols || {
    style: true, fx: true, prompt: true, refs: true, vprompt: false, endframe: false,
  };



  const a = shot.artifact || ({} as Shot['artifact']);
  const mode = shot.gen_mode || 't2i';
  const st = shot.status || (a.has_image ? 'done' : 'empty');
  const hasArt = !!(a.has_image || a.has_video);
  const stLabel = STATUS_LABEL[st] || st;
  const names = charNames(shot);
  const canDelChar = names.length > 1;
  const voiceList = (boot?.presets?.voices || []).filter(Boolean);
  const curVoice = String((settings as Record<string, unknown> | undefined)?.voice || voiceList[0] || '');
  const voiceOptionList = useMemo(() => {
    const labels = uniqLabels([
      ...voiceList.map(String),
      ...STUB_VOICES,
    ]);
    return labels.map((v) => ({ label: v, value: v }));
  }, [voiceList]);

  /** 「+风格角色」：角色名 vs 风格包分组（Semi OptGroup），避免人名与风格混排 */
  const styleRoleGroups = useMemo(() => {
    const fromLib = (refLib?.character || []).map(String);
    const fromPeople = (shot.people || []).map(String);
    const fromSettings = namesFromCharactersSetting(
      (settings as Record<string, unknown> | undefined)?.characters,
    );
    const fromPacks = [
      ...((boot?.style_packs || []).map(String)),
      ...((boot?.presets?.styles || []).map(String)),
    ];
    const roles = uniqLabels([
      ...fromLib,
      ...fromPeople,
      ...fromSettings,
    ]);
    const roleSet = new Set(roles);
    const styles = uniqLabels([
      ...fromPacks,
      ...STUB_STYLE_CHARS,
    ]).filter((n) => !roleSet.has(n));
    return { roles, styles };
  }, [refLib?.character, shot.people, settings, boot?.style_packs, boot?.presets?.styles]);

  /** AI推理旁 +选取：只列推理模式，绝不复用风格/角色资产列表 */
  const inferModeOptionList = useMemo(() => {
    const fromBoot = ((boot?.presets?.storyboard_modes || []) as string[]).map(String);
    const cur = String((settings as Record<string, unknown> | undefined)?.storyboard_mode || '').trim();
    const labels = uniqLabels([
      ...(cur ? [cur] : []),
      ...fromBoot,
      ...STUB_INFER_MODES,
    ]);
    return labels.map((n) => ({ label: n, value: n }));
  }, [boot?.presets?.storyboard_modes, settings]);

  const generating = !!snap?.current_step?.shot && snap.current_step.shot === index + 1
    && (snap.pipeline_state === 'running' || snap.pipeline_state === 'starting');
  const pct = useMemo(() => jobProgressPct(snap), [snap]);

  const consRec = useMemo(() => {
    if (!cons || !cons.available) return null;
    const rec = (cons.shots || []).find((x) => x.sid === String(shot.sid));
    if (!rec || rec.level === 'skip' || rec.level === 'ok') return null;
    return rec;
  }, [cons, shot.sid]);

  const hasRefsForPa = useMemo(() => {
    const v = shot.ref_image;
    if (Array.isArray(v) && v.some((x) => String(x || '').trim())) return true;
    if (typeof v === 'string' && v.trim()) return true;
    return !!String(shot.ref_scene || '').trim();
  }, [shot.ref_image, shot.ref_scene]);
  const cnOn = Boolean(settings?.cn_enabled);
  const paMissing = useMemo(() => {
    if (!hasRefsForPa && !cnOn) return [] as string[];
    const fromPeople = (shot.people || []).map(String);
    const fromSettings = String((settings as Record<string, unknown> | undefined)?.characters || '')
      .split(/\r?\n/)
      .map((ln) => ln.trim())
      .filter((ln) => ln && !/^[#·\-*]/.test(ln))
      .map((ln) => ln.split(/[：:]/, 1)[0].trim())
      .filter((n) => n.length >= 2 && n.length <= 12);
    return missingPersonAction(String(shot.prompt || ''), [...fromPeople, ...fromSettings]);
  }, [hasRefsForPa, cnOn, shot.prompt, shot.people, settings]);

  const lastVer = (a.versions && a.versions.length > 1)
    ? a.versions[a.versions.length - 1].v : null;
  const firstVer = (a.versions && a.versions.length)
    ? a.versions[0]
    : null;

  const lookOptions = useMemo(() => {
    const opts = listLookOptions(String(settings?.characters || ''), shot.people || []);
    return opts.map((o) => ({
      value: o.era,
      label: `${o.character}·${o.era}`,
    }));
  }, [settings?.characters, shot.people]);

  const promoteTake = useCallback(async (file: string) => {
    if (!file) return;
    try {
      const r = await api.promoteShotTake({ shot: index + 1, file, kind: 'image' });
      say(r.noop ? `镜 ${index + 1} 已是正式版` : `镜 ${index + 1} 已选用此版（旧版已归档）`, 'ok');
      try { await reloadShots({ force: true, silent: true }); } catch { /* */ }
    } catch (e) {
      say('选用版本失败：' + (e as Error).message, 'err');
    }
  }, [index, say, reloadShots]);

  const doUpload = useCallback(async (
    f: File,
    override?: { kind: 'char' | 'scene' | 'video'; slot?: number },
  ) => {
    const tgt = override || target;
    const isVideo = tgt.kind === 'video';
    const exts = isVideo ? REF_VID_EXTS : REF_IMG_EXTS;
    const capMB = isVideo ? REF_VID_MAX_MB : REF_IMG_MAX_MB;
    const ext = (f.name.match(/\.[^.]+$/) || [''])[0].toLowerCase();
    if (!exts.includes(ext)) {
      say(`不支持的${isVideo ? '视频' : '图片'}格式：${ext || '无扩展名'}`, 'err');
      return;
    }
    if (f.size > capMB * 1024 * 1024) {
      say(`${isVideo ? '视频' : '图片'}超过 ${capMB} MB`, 'err');
      return;
    }
    setUploading(true);
    setTarget(tgt);
    try {
      const b64 = await api.fileToBase64(f);
      const body: Parameters<typeof api.uploadRef>[0] = {
        shot: index + 1, name: f.name, b64, kind: tgt.kind,
      };
      if (tgt.kind === 'char') {
        if (tgt.slot === undefined) body.append = true;
        else body.index = tgt.slot;
      }
      const j = await api.uploadRef(body);
      if (tgt.kind === 'char') {
        const arr = Array.isArray(j.value) ? j.value.slice()
          : (j.value ? [String(j.value)] : []);
        patchShot(index, { ref_image: arr.length ? arr : [''] });
      } else {
        patchShot(index, tgt.kind === 'video'
          ? { ref_video: j.name || f.name }
          : { ref_scene: j.name || f.name });
      }
      await reloadRefLib();
      say(`镜 ${index + 1} ${isVideo ? '参考视频' : tgt.kind === 'char' ? '定妆照' : '场景图'}已上传：${j.name || f.name}`, 'ok');
    } catch (e) {
      say('上传失败：' + (e as Error).message, 'err', 8000);
    } finally {
      setUploading(false);
    }
  }, [index, patchShot, reloadRefLib, say, target]);

  const genThis = useCallback(async (modeOverride?: Shot['gen_mode']) => {
    if (busy) { say('已有任务在跑，请等它结束', 'warn'); return; }
    const runMode = modeOverride || mode;
    const label = GEN_MODE_LABEL[String(runMode)] || String(runMode || '生成');
    // 必须先给可见反馈：成本查询以前会在直连缺模型名时回落到 Comfy 并挂起，点击像没反应
    say(`正在启动镜 ${index + 1}「${label}」…`, 'info', 4000);
    const isImg = stageOfMode(runMode) === 'zone2';
    if (isImg && isDirectImgIncomplete(settings as Record<string, unknown>)) {
      say(DIRECT_IMG_INCOMPLETE_HINT, 'warn', 12000);
      dispatchOpenSettings({ tab: 'models', section: 'img' });
      return;
    }
    if (isImg && !String(shot.prompt || '').trim()) {
      say(`镜 ${index + 1} 还没有画面提示词，无法出图`, 'warn', 8000);
      return;
    }
    if (modeOverride && modeOverride !== mode) {
      patchShot(index, { gen_mode: modeOverride });
    }
    if (paMissing.length) {
      say(
        `镜 ${index + 1} 提示词缺「${paMissing.join('/')}」：有参考/ControlNet 时建议补人物外观与动作；开跑仍会自动补齐对齐词`,
        'warn',
        7000,
      );
    }
    try { await persistShots({ silent: true }); }
    catch (e) { say('保存分镜表失败：' + (e as Error).message, 'err'); return; }
    const stage = stageOfMode(runMode);
    const ok = await run(
      { mode: 'stage', stage, shots: [index + 1] },
      { costShots: 1 },
    );
    if (ok) {
      patchShot(index, { status: 'generating' });
      if (runMode === 't2v') {
        say(`镜 ${index + 1}「文生视频」：走真·t2v 落盘（需厂商额度；失败则诚实报错，可加 degrade 降级静转动）`, 'info', 8000);
      } else if (runMode === 'r2v') {
        say(`镜 ${index + 1}「参考生视频」：需已挂参考视频；落盘 refvid/（与静转动分计费）`, 'info', 8000);
      } else {
        say(`已启动镜 ${index + 1} 的生成（只跑这一镜，其余镜不受影响）`, 'info', 5000);
      }
    }
  }, [busy, index, mode, patchShot, persistShots, run, say, paMissing, settings, shot.prompt]);

  const voiceThis = useCallback(async () => {
    if (busy) { say('已有任务在跑，请等它结束', 'warn'); return; }
    if (!(shot.dialogue || '').trim()) {
      say(`镜 ${index + 1} 文案为空，无法配音`, 'warn');
      return;
    }
    try { await persistShots({ silent: true }); }
    catch (e) { say('保存分镜表失败：' + (e as Error).message, 'err'); return; }
    const ok = await run(
      { mode: 'stage', stage: 'voice', shots: [index + 1] },
      { costShots: 1 },
    );
    if (ok) say(`已启动镜 ${index + 1} 配音（只跑这一镜）`, 'info', 5000);
  }, [busy, index, persistShots, run, say, shot.dialogue]);

  const playVoice = useCallback(() => {
    if (!a.voice) { say(`镜 ${index + 1} 还没有配音文件`, 'warn'); return; }
    const url = api.artifactUrl(a.voice);
    if (!audioRef.current) audioRef.current = new Audio();
    audioRef.current.src = url;
    void audioRef.current.play().catch((e) => {
      say('播放失败：' + (e as Error).message, 'err');
    });
  }, [a.voice, index, say]);

  const draftPromptLocal = useCallback(() => {
    const dlg = (shot.dialogue || '').trim();
    const cam = (shot.camera || '').trim();
    const people = (shot.people || []).filter(Boolean).join('、');
    const bits = [
      people ? `人物：${people}` : '',
      dlg ? `画面呼应文案「${dlg}」` : '',
      cam ? `运镜：${cam}` : '',
      '清晰人物主体，明确动作姿态，电影感构图',
    ].filter(Boolean);
    if (!bits.length) {
      say('没有文案/人物可草稿，请先填文案或用「剧本→分镜」', 'warn');
      return;
    }
    const draft = bits.join('，');
    if ((shot.prompt || '').trim()) {
      patchShot(index, { prompt: `${shot.prompt.trim()}\n${draft}` });
      say('已把本地草稿追加到提示词（非云端 LLM）', 'info', 5000);
    } else {
      patchShot(index, { prompt: draft });
      say('已用文案/运镜生成本地提示词草稿（非云端 LLM）', 'ok', 5000);
    }
  }, [index, patchShot, say, shot.camera, shot.dialogue, shot.people, shot.prompt]);

  const previewThis = useCallback(async () => {
    setPreviewing(true);
    try {
      const stage = stageOfMode(mode);
      const rep = await api.previewStage(stage);
      const nodeTitles = (rep.nodes || []).slice(0, 6).map((n) => n.title || n.type || n.id);
      const lines = [
        `阶段 ${rep.stage || stage}`,
        `将跑 ${rep.count}/${rep.total} 节点`,
        ...nodeTitles,
      ].filter(Boolean);
      say(lines.join(' · ') || '预览已返回（无明细）', 'info', 8000);
    } catch (e) {
      say('预览失败：' + (e as Error).message, 'err', 8000);
    } finally {
      setPreviewing(false);
    }
  }, [mode, say]);

  const pickClip = useCallback(async (clipName: string) => {
    if (!clipName) return;
    try {
      const j = await api.pickClipRef(index + 1, clipName);
      patchShot(index, { ref_video: j.name || clipName });
      await reloadRefLib();
      say(`镜 ${index + 1} 参考视频 ← 已生成片段：${j.name || clipName}`, 'ok');
    } catch (e) {
      say('挂载片段失败：' + (e as Error).message, 'err');
    }
  }, [index, patchShot, reloadRefLib, say]);

  const refBase = (sub: string, file: string) => {
    if (!file) return '';
    const base = api.artifactUrl(api.joinPath(episodeDir, 'refs', sub, file));
    const mtMap = sub === 'character'
      ? (refLib as { character_mtimes?: Record<string, number> } | null)?.character_mtimes
      : (refLib as { scene_mtimes?: Record<string, number> } | null)?.scene_mtimes;
    const v = mtMap && mtMap[file];
    return v ? `${base}&v=${v}` : base;
  };

  const needed = mode === 'i2i' || mode === 'i2v';

  const openUpload = (kind: 'char' | 'scene' | 'video', slot?: number) => {
    setTarget(kind === 'char' ? { kind, slot: slot ?? 0 } : { kind });
    // defer click so target state commits
    window.setTimeout(() => fileRef.current?.click(), 0);
  };

  const onDropFiles = (kind: 'char' | 'scene', files: FileList | null) => {
    const f = files && files[0];
    if (!f) return;
    const tgt = kind === 'char' ? { kind: 'char' as const, slot: 0 } : { kind: 'scene' as const };
    void doUpload(f, tgt);
  };

  /** 生图参考选择器：从素材库挑定妆照/场景图（含历史版本），代替「只能上传」。 */
  const pickRefFromLib = (kind: 'character' | 'scene', file: string) => {
    if (kind === 'character') {
      const arr = charNames(shot).slice();
      arr[0] = file;
      patchShot(index, { ref_image: arr.length ? arr : [file] });
    } else {
      patchShot(index, { ref_scene: file });
    }
    say(`镜 ${index + 1} 参考已选 ${file}（点保存落盘）`, 'ok', 4000);
  };

  const refPickerRender = (kind: 'character' | 'scene') => {
    const files = kind === 'character' ? (refLib?.character || []).map(String) : (refLib?.scene || []).map(String);
    const groups = groupRefAssets(files);
    if (!groups.length) {
      return (
        <div style={{ padding: '12px 16px', fontSize: 12, lineHeight: 1.7 }}>
          素材库还没有图片——先用右侧「上传」，或去资产页生成定妆照/场景图
        </div>
      );
    }
    return (
      <div style={{
        maxHeight: 340, overflow: 'auto', padding: 10,
        display: 'flex', flexDirection: 'column', gap: 10, minWidth: 300,
      }}>
        {groups.map((g) => (
          <div key={g.name}>
            <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>{g.name}</div>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {[...(g.final ? [{ file: g.final, n: 0 }] : []), ...g.versions].map((v) => (
                <button
                  key={v.file}
                  type="button"
                  onClick={() => pickRefFromLib(kind, v.file)}
                  title={v.n === 0 ? `${v.file}（当前定稿）` : v.file}
                  style={{
                    position: 'relative', width: 52, height: 74, borderRadius: 6,
                    border: v.n === 0 ? '2px solid var(--semi-color-success)' : '1px solid var(--semi-color-border)',
                    overflow: 'hidden', padding: 0, cursor: 'pointer', background: 'transparent',
                  }}
                >
                  <img
                    src={refBase(kind, v.file)}
                    alt={v.file}
                    loading="lazy"
                    style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
                  />
                  <span style={{
                    position: 'absolute', left: 0, right: 0, bottom: 0,
                    background: 'rgba(0,0,0,0.55)', color: '#fff', fontSize: 10,
                    textAlign: 'center', lineHeight: '14px',
                  }}>{v.n === 0 ? '定稿' : `v${v.n}`}</span>
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    );
  };

  const clearRefs = () => {
    patchShot(index, { ref_image: [''], ref_scene: '' });
    say(`镜 ${index + 1} 生图参考已清空（点保存落盘）`, 'info');
  };

  const pickStyleFromLib = (n: string) => {
    if (styleDisabled) return;
    const arr = charNames(shot).slice();
    const emptyIdx = arr.findIndex((x) => !String(x || '').trim());
    if (emptyIdx >= 0) arr[emptyIdx] = n;
    else arr.push(n);
    patchShot(index, { ref_image: arr });
  };

  const selectedThumb = a.image
    ? <img src={api.artifactUrl(a.image)} alt={`镜 ${index + 1} 选中`} loading="lazy" />
    : (a.video
      ? <video src={api.artifactUrl(a.video)} muted playsInline preload="metadata" />
      : <span className="drama-sc-ph">未选中</span>);

  const verThumb = firstVer
    ? <img src={api.artifactUrl(firstVer.file)} alt={`第${firstVer.v}张`} loading="lazy" />
    : (a.image
      ? <img src={api.artifactUrl(a.image)} alt="第1张" loading="lazy" />
      : <span className="drama-sc-ph">暂无</span>);

  return (
    <div
      className={[
        'drama-shotcard',
        'drama-shotcard--row',
        generating ? 'is-generating' : '',
        dragOver ? 'is-drop-target' : '',
        dragging ? 'is-dragging' : '',
      ].filter(Boolean).join(' ')}
      onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
      onDragLeave={() => setDragOver(false)}
      onDragEnd={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault(); setDragOver(false); setDragging(false);
        const from = Number(e.dataTransfer.getData('text/plain'));
        if (!Number.isNaN(from) && from !== index) onMove(from, index);
      }}
    >
      <div className={`drama-sc-rowhead${generating ? ' is-busy' : ' is-quiet'}`}>
        <span className="drama-sc-badges">
          <Tag size="small" color="blue">{GEN_MODE_LABEL[mode] || mode}</Tag>
          <Tag
            size="small"
            color={st === 'done' ? 'green' : st === 'failed' ? 'red'
              : st === 'generating' ? 'orange' : 'grey'}
          >{stLabel}</Tag>
          {a.has_voice && <Tag size="small" color="green">配音</Tag>}
          {consRec && (
            <Tooltip content={consRec.note || ''}>
              <Tag size="small" color={consRec.level === 'bad' ? 'red' : 'orange'}>
                {consRec.level === 'bad' ? '一致性告警' : '一致性提示'}
              </Tag>
            </Tooltip>
          )}
          {String(shot.asset_status || '').toLowerCase() === 'approved' ? (
            <Tag size="small" color="green">已批</Tag>
          ) : null}
          {lastVer != null && <Tag size="small" color="grey">v{lastVer}</Tag>}
        </span>
        {generating && (
          <span className="drama-sc-prog-inline">
            {snap?.job?.current_label || '生成中'} {Math.round(pct)}%
          </span>
        )}
      </div>

      <div className="drama-sc-rowbody">
      <div className="drama-sc-ord drama-sc-ord--dense">
        <Button size="small" disabled={index === 0}
          onClick={() => onAction('merge-up', index)} title="与上一镜合并">上合</Button>
        <Button size="small" onClick={() => onAction('split', index)} title="拆出上一半">上拆</Button>
        <Button size="small" onClick={() => onAction('add-before', index)} title="上方插入">上增</Button>
        <span
          className="drama-sc-no"
          draggable
          title="拖我排序"
          onDragStart={(e) => {
            e.dataTransfer.effectAllowed = 'move';
            e.dataTransfer.setData('text/plain', String(index));
            setDragging(true);
          }}
        >{index + 1}</span>
        <Button size="small" onClick={() => onAction('add', index)} title="下方插入">下增</Button>
        <Button size="small" onClick={() => onAction('split', index)} title="拆出下一半">下拆</Button>
        <Button size="small" disabled={index >= total - 1}
          onClick={() => onAction('merge', index)} title="与下一镜合并">下合</Button>
      </div>

      <div className="drama-sc-rowgrid" style={colTemplate ? { gridTemplateColumns: colTemplate } : undefined}>
        {/* 1 文案 + 配音 */}
        <div className="drama-sc-col drama-sc-col-dialogue">
          <TextArea
            value={shot.dialogue || ''}
            onChange={(v) => patchShot(index, { dialogue: v })}
            autosize={{ minRows: 4, maxRows: 8 }}
            placeholder="这一镜要说什么（决定配音与字幕）"
          />
          <div className="drama-sc-col-foot drama-sc-toolbar">
            <Button size="small" icon={<IconPlay />} theme="borderless"
              disabled={!a.voice} onClick={playVoice} title="播放本镜配音" />
            <Select
              size="small"
              className="drama-sc-voice-select"
              style={{ minWidth: 112 }}
              value={curVoice || undefined}
              placeholder="免费男频"
              optionList={voiceOptionList}
              onChange={(v) => setSetting('voice', String(v ?? ''))}
              showClear
            />
            <Button size="small" theme="solid" type="primary"
              disabled={busy} onClick={() => void voiceThis()}>配音</Button>
          </div>
        </div>

        {(cols.style) && (
        <div className="drama-sc-col drama-sc-col-style">
          <div className={`drama-sc-style-body${styleDisabled ? ' is-disabled' : ''}`}>
            {(shot.people || []).filter(Boolean).map((p) => (
              <Tag key={`p-${p}`} size="small" color="violet">{p}</Tag>
            ))}
            {names.filter(Boolean).map((nm, k) => (
              <Tag
                key={`c-${k}-${nm}`}
                size="small"
                color="blue"
                closable={canDelChar || !!nm}
                onClose={() => {
                  const arr = charNames(shot).slice();
                  arr[k] = '';
                  const cleaned = arr.filter((x, i) => x || i === 0);
                  patchShot(index, { ref_image: cleaned.length ? cleaned : [''] });
                }}
              >{nm}</Tag>
            ))}
            {!names.some(Boolean) && !(shot.people || []).length && (
              <Text type="tertiary" size="small">未选风格/角色</Text>
            )}
          </div>
          {lookOptions.length > 0 && (
            <Select
              size="small"
              style={{ width: '100%', marginTop: 4 }}
              placeholder="妆造时空"
              showClear
              value={shot.look_era || undefined}
              optionList={lookOptions}
              onChange={(v) => patchShot(index, { look_era: v ? String(v) : '' })}
            />
          )}

          <div className="drama-sc-col-foot drama-sc-toolbar">
            <Button size="small" theme="borderless" type="tertiary"
              onClick={() => setStyleDisabled((v) => !v)}>
              {styleDisabled ? '启用' : '全部禁用'}
            </Button>
            <Select
              size="small"
              className="drama-sc-style-select"
              style={{ minWidth: 112 }}
              placeholder="+风格角色"
              disabled={styleDisabled}
              value={undefined}
              onChange={(v) => pickStyleFromLib(String(v))}
              filter
              showClear
            >
              {styleRoleGroups.roles.length > 0 ? (
                <Select.OptGroup label="角色" key="g-role">
                  {styleRoleGroups.roles.map((n) => (
                    <Select.Option value={n} key={`role-${n}`}>{n}</Select.Option>
                  ))}
                </Select.OptGroup>
              ) : null}
              {styleRoleGroups.styles.length > 0 ? (
                <Select.OptGroup label="风格" key="g-style">
                  {styleRoleGroups.styles.map((n) => (
                    <Select.Option value={n} key={`style-${n}`}>{n}</Select.Option>
                  ))}
                </Select.OptGroup>
              ) : null}
            </Select>
            <Button size="small" icon={<IconPlus />} theme="borderless"
              disabled={styleDisabled}
              onClick={() => patchShot(index, { ref_image: [...charNames(shot), ''] })}
              title="新增角色槽"
            />
          </div>
        </div>
        )}
        {(cols.prompt) && (
        <div className="drama-sc-col drama-sc-col-prompt">
          <TextArea
            value={shot.prompt || ''}
            onChange={(v) => patchShot(index, { prompt: v })}
            autosize={{ minRows: 4, maxRows: 8 }}
            placeholder={(hasRefsForPa || cnOn)
              ? '建议写清「人物外观 + 动作姿态」'
              : '这一镜要画什么'}
          />
          {paMissing.length > 0 && (
            <div className="drama-sc-note">缺「{paMissing.join('/')}」</div>
          )}
          <div className="drama-sc-col-foot drama-sc-toolbar">
            <Button size="small" onClick={draftPromptLocal}
              title="用文案/运镜本地草稿填充（非云端 LLM）">AI推理</Button>
            <Button size="small" loading={previewing} onClick={() => void previewThis()}>预览</Button>
            <Select
              size="small"
              className="drama-sc-pick-select"
              style={{ minWidth: 112 }}
              placeholder="+选取"
              value={String((settings as Record<string, unknown> | undefined)?.storyboard_mode || '') || undefined}
              optionList={inferModeOptionList}
              filter
              showClear
              onChange={(v) => {
                const mode = v == null ? '' : String(v);
                setSetting('storyboard_mode', mode);
                if (mode) say(`推理设定已选：${mode}`, 'ok', 2500);
              }}
            />
          </div>
        </div>
        )}
        {(cols.refs) && (
        <div className="drama-sc-col drama-sc-col-refs">
          <div className="drama-sc-droppair">
            <Dropdown
              trigger="click"
              position="bottomLeft"
              render={refPickerRender('character')}
            >
              <div
                className={`drama-sc-dropzone${needed ? ' is-needed' : ''}`}
                title="点击选择定妆照（可挑版本）；也可拖入图片上传"
                onDragOver={(e) => { e.preventDefault(); e.stopPropagation(); }}
                onDrop={(e) => {
                  e.preventDefault(); e.stopPropagation();
                  onDropFiles('char', e.dataTransfer.files);
                }}
              >
                {names[0] ? (
                  <img className="drama-sc-drop-img" src={refBase('character', names[0])} alt="定妆"
                    onError={(e) => { (e.target as HTMLImageElement).style.display = 'none'; }} />
                ) : (
                  <>
                    <IconUpload />
                    <span>点击选择或拖入图片上传</span>
                  </>
                )}
              </div>
            </Dropdown>
            <Dropdown
              trigger="click"
              position="bottomLeft"
              render={refPickerRender('scene')}
            >
              <div
                className={`drama-sc-dropzone${needed ? ' is-needed' : ''}`}
                title="点击选择场景图（可挑版本）；也可拖入图片上传"
                onDragOver={(e) => { e.preventDefault(); e.stopPropagation(); }}
                onDrop={(e) => {
                  e.preventDefault(); e.stopPropagation();
                  onDropFiles('scene', e.dataTransfer.files);
                }}
              >
                {shot.ref_scene ? (
                  <img className="drama-sc-drop-img" src={refBase('scene', shot.ref_scene)} alt="场景"
                    onError={(e) => { (e.target as HTMLImageElement).style.display = 'none'; }} />
                ) : (
                  <>
                    <IconImage />
                    <span>点击选择或拖入图片上传</span>
                  </>
                )}
              </div>
            </Dropdown>
          </div>
          <div className="drama-sc-col-foot drama-sc-toolbar">
            <Button size="small" theme="borderless" type="tertiary" onClick={clearRefs}>清空</Button>
            <Button size="small" icon={<IconUpload />} loading={uploading}
              onClick={() => openUpload('char', names[0] ? undefined : 0)}>上传</Button>
            {(refLib?.clips || []).length > 0 && (
              <Select
                size="small" style={{ minWidth: 90 }}
                placeholder="片段…"
                value={undefined}
                optionList={(refLib?.clips || []).map((c) => ({ label: c.name, value: c.name }))}
                onChange={(v) => void pickClip(String(v))}
              />
            )}
          </div>
        </div>
        )}
        {(cols.vprompt) && (
        <div className="drama-sc-col drama-sc-col-vprompt">
          <TextArea
            value={videoPromptUi}
            onChange={(v) => setVideoPromptUi(v)}
            autosize={{ minRows: 4, maxRows: 8 }}
            placeholder="这一镜的视频提示词（仅界面，暂不落盘）"
          />
          <div className="drama-sc-col-foot drama-sc-toolbar">
            <Button size="small" onClick={() => setVideoPromptUi('')}>清空</Button>
          </div>
        </div>
        )}
        {(cols.endframe) && (
        <div className="drama-sc-col drama-sc-col-endframe">
          <div
            className="drama-sc-dropzone drama-sc-endframe-zone"
            onClick={() => say('视频尾帧上传暂未接入', 'info')}
            title="仅界面占位"
          >
            {endFrameName ? (
              <span>{endFrameName}</span>
            ) : (
              <>
                <IconImage />
                <span>视频尾帧</span>
              </>
            )}
          </div>
          <div className="drama-sc-col-foot drama-sc-toolbar">
            <Button size="small" onClick={() => setEndFrameName('')}>清空</Button>
          </div>
        </div>
        )}

        {/* 5 选中 */}
        <div className="drama-sc-col drama-sc-col-sel">
          {a.has_video && <span className="drama-sc-fx-tag">视频</span>}
          <div className="drama-sc-thumb-sm drama-sc-thumb-sel">{selectedThumb}</div>
        </div>

        <div className="drama-sc-col drama-sc-col-ver">
          <div className="drama-sc-thumb-sm drama-sc-thumb-ver" title="历史版本 / 定点重拍">
            {verThumb}
          </div>
          {(a.versions && a.versions.length > 0) ? (
            <Select
              size="small"
              style={{ width: '100%', marginTop: 4 }}
              placeholder="Takes 选用"
              value={undefined}
              optionList={(a.versions || []).map((v) => ({
                value: v.file,
                label: `v${v.v}`,
              }))}
              onChange={(v) => void promoteTake(String(v))}
            />
          ) : (
            <Text type="tertiary" size="small">重拍保留旧版</Text>
          )}
        </div>

        {(cols.fx) && (
        <div className="drama-sc-col drama-sc-col-fx">
          <label className="is-muted" title="无独立转场后端；仅界面选择">转场</label>
          <Select
            size="small"
            placeholder="转场动画…"
            style={{ width: '100%' }}
            showClear
            value={fxUi.transition}
            optionList={FX_TRANSITION_OPTS}
            onChange={(v) => setFx('transition', v)}
          />
          <label className="is-muted" title="仅界面选择">入场</label>
          <Select
            size="small"
            placeholder="入场动画…"
            style={{ width: '100%' }}
            showClear
            value={fxUi.entrance}
            optionList={FX_ENTRANCE_OPTS}
            onChange={(v) => setFx('entrance', v)}
          />
          <label className="is-muted" title="仅界面选择">出场</label>
          <Select
            size="small"
            placeholder="出场动画…"
            style={{ width: '100%' }}
            showClear
            value={fxUi.exit}
            optionList={FX_EXIT_OPTS}
            onChange={(v) => setFx('exit', v)}
          />
          <label className="is-muted" title="仅界面选择">特效</label>
          <Select
            size="small"
            placeholder="选择特效…"
            style={{ width: '100%' }}
            showClear
            value={fxUi.effect}
            optionList={FX_EFFECT_OPTS}
            onChange={(v) => setFx('effect', v)}
          />
          <label className="is-muted" title="创客对齐 Select；镜级 motion_strength 仍在媒体页">帧动</label>
          <Select
            size="small"
            placeholder="从上到下"
            style={{ width: '100%' }}
            showClear
            value={fxUi.frame}
            optionList={FX_FRAME_OPTS}
            onChange={(v) => setFx('frame', v)}
          />
          <label className="is-muted" title="仅界面选择">入音</label>
          <Select
            size="small"
            placeholder="入场音效…"
            style={{ width: '100%' }}
            showClear
            value={fxUi.inSfx}
            optionList={FX_IN_SFX_OPTS}
            onChange={(v) => setFx('inSfx', v)}
          />
          <label className="is-muted" title="仅界面选择">转音</label>
          <Select
            size="small"
            placeholder="转场音效…"
            style={{ width: '100%' }}
            showClear
            value={fxUi.trSfx}
            optionList={FX_TR_SFX_OPTS}
            onChange={(v) => setFx('trSfx', v)}
          />
        </div>
        )}
        {/* 上下列（创客对齐） */}
        <div className="drama-sc-col drama-sc-col-move">
          <Button size="small" icon={<IconArrowUp />} disabled={index === 0}
            onClick={() => onAction('up', index)} title="上移" />
          <Button size="small" icon={<IconArrowDown />} disabled={index >= total - 1}
            onClick={() => onAction('down', index)} title="下移" />
          <label title="运镜写入镜级 camera">运镜</label>
          <Select
            value={shot.camera || undefined}
            placeholder="运镜"
            onChange={(v) => patchShot(index, { camera: String(v) })}
            size="small" style={{ width: '100%' }}
            optionList={cameraOptionList(cameraVocab, shot.camera || '')}
          />
          <label>秒</label>
          <InputNumber
            value={Number(shot.seconds) || Number(settings?.default_seconds) || 4}
            onChange={(v) => patchShot(index, { seconds: Number(v) || 4 })}
            min={0.5} max={60} step={0.1} size="small" style={{ width: '100%' }}
          />
        </div>

        {/* 右侧操作轨：实心蓝栈 */}
        <div className="drama-sc-col drama-sc-col-ops">
          <Button size="small" className="drama-sc-ops-btn" theme="solid" type="primary"
            icon={<IconImage />}
            disabled={busy} onClick={() => void genThis('t2i')}>文生图</Button>
          <Button size="small" className="drama-sc-ops-btn" theme="solid" type="primary"
            icon={<IconImage />}
            disabled={busy} onClick={() => void genThis('i2i')}>图生图</Button>
          <Button size="small" className="drama-sc-ops-btn" theme="solid" type="primary"
            icon={<IconVideo />} disabled={busy}
            onClick={() => void genThis(mode === 't2v' || mode === 'r2v' ? mode : 'i2v')}
          >视频生成</Button>
          <Button size="small" className="drama-sc-ops-btn" theme="solid" type="primary"
            onClick={() => say('高清修复暂未接入', 'info')}
            title="无高清修复后端 API">高清修复</Button>
          <Button size="small" className="drama-sc-ops-btn" theme="solid" type="primary"
            onClick={() => say('超清放大暂未接入', 'info')}
            title="无超清放大后端 API">超清放大</Button>
          <Button size="small" className="drama-sc-ops-btn drama-sc-ops-del" type="danger" theme="solid"
            icon={<IconDelete />}
            onClick={() => onAction('del', index)}>删除分镜</Button>
        </div>
      </div>
      </div>

      {/* 次要镜级参数：收在横行下方，避免破坏主列密度 */}
      <details className="drama-sc-more">
        <summary>镜级参数 / 参考视频 / 资产批准</summary>
        <div className="drama-sc-more-body">
          <div className="drama-sc-row">
            <div className="drama-sc-field">
              <label className="drama-sc-label">方式</label>
              <Select value={mode}
                onChange={(v) => patchShot(index, { gen_mode: v as Shot['gen_mode'] })}
                style={{ width: '100%' }} size="small"
                optionList={GEN_MODES.map((m) => ({ label: m.label, value: m.v }))}
              />
            </div>
            <div className="drama-sc-field">
              <label className="drama-sc-label">镜比例</label>
              <Select
                value={String(shot.img_aspect || '') || undefined}
                placeholder="全局" style={{ width: '100%' }} size="small" showClear
                optionList={[
                  { label: '9:16', value: '9:16' },
                  { label: '16:9', value: '16:9' },
                  { label: '1:1', value: '1:1' },
                  { label: '3:4', value: '3:4' },
                  { label: '4:3', value: '4:3' },
                ]}
                onChange={(v) => patchShot(index, { img_aspect: v == null ? '' : String(v) })}
              />
            </div>
            <div className="drama-sc-field">
              <label className="drama-sc-label">镜尺寸</label>
              <Input value={String(shot.img_direct_size || '')} placeholder="如1024x1792"
                style={{ width: '100%' }} size="small"
                onChange={(v) => patchShot(index, { img_direct_size: String(v || '') })} />
            </div>
            <div className="drama-sc-field">
              <label className="drama-sc-label">镜模型</label>
              <Input value={String(shot.img_api_model || '')} placeholder="空=全局"
                style={{ width: '100%' }} size="small"
                onChange={(v) => patchShot(index, { img_api_model: String(v || '') })} />
            </div>
            <div className="drama-sc-field">
              <label className="drama-sc-label">种子</label>
              <SeedField allowGlobal value={shot.seed} placeholder="全局"
                onChange={(v) => patchShot(index, { seed: v })} />
            </div>
            <div className="drama-sc-field">
              <label className="drama-sc-label">CFG</label>
              <InputNumber value={shot.img_cfg == null ? undefined : Number(shot.img_cfg)}
                placeholder="全局" style={{ width: '100%' }} size="small"
                min={0.5} max={30} step={0.5}
                onChange={(v) => patchShot(index, { img_cfg: v == null ? null : Number(v) })} />
            </div>
            <div className="drama-sc-field">
              <label className="drama-sc-label">降噪</label>
              <InputNumber value={shot.i2i_denoise == null ? undefined : Number(shot.i2i_denoise)}
                placeholder="全局" style={{ width: '100%' }} size="small"
                min={0.05} max={1} step={0.05}
                onChange={(v) => patchShot(index, { i2i_denoise: v == null ? null : Number(v) })} />
            </div>
          </div>
          <div className="drama-ref-row" style={{ alignItems: 'center', gap: 8, marginTop: 6 }}>
            <Switch
              checked={String(shot.asset_status || '').toLowerCase() === 'approved'}
              onChange={(v) => {
                patchShot(index, { asset_status: v ? 'approved' : '' });
                void persistShots({ silent: true }).catch((e) => {
                  say('保存资产批准失败：' + (e as Error).message, 'err');
                });
              }}
              disabled={busy}
              aria-label="资产已批准"
            />
            <Text size="small">资产已批准</Text>
            <Button size="small" theme="borderless" type="tertiary" icon={<IconVideo />}
              loading={uploading && target.kind === 'video'}
              onClick={() => openUpload('video')}>参考视频</Button>
            {shot.ref_video && (
              <Tag size="small" closable onClose={() => patchShot(index, { ref_video: '' })}>
                {shot.ref_video}
              </Tag>
            )}
          </div>
          {consRec && (
            <div className="drama-sc-note" style={{ marginTop: 6 }}>
              <b>{consRec.level === 'bad' ? '⚠ 一致性告警' : '一致性提示'}</b>
              {consRec.score != null ? `（相似度 ${consRec.score.toFixed(3)}）` : ''}
              ：{consRec.note || ''}
            </div>
          )}
        </div>
      </details>

      <input
        ref={fileRef} type="file" hidden
        accept={target.kind === 'video'
          ? '.mp4,.mov,.webm,.mkv,.avi,.m4v,video/*'
          : '.png,.jpg,.jpeg,.webp,.bmp,image/*'}
        onChange={(e) => {
          const f = e.target.files && e.target.files[0];
          e.target.value = '';
          if (f) void doUpload(f);
        }}
      />
    </div>
  );
}

function cameraOptionList(vocab: string[] | undefined, cur?: string) {
  const v = (cur || '').trim();
  const arr = (vocab || []).slice();
  if (v && !arr.includes(v)) arr.unshift(v);
  if (!arr.length) arr.push('推近');
  return arr.map((c) => ({ label: c, value: c }));
}
