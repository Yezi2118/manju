/* ══════════════════════════════════════════════════════════════════
   剧本文件读入（开始原创 / 剧本与设定 共用）
   · 同一套扩展名白名单、同一读文件路径；.srt 本地粗提取，其余走 /api/upload
   · 不自动创建项目 / 出图 / 定妆 —— 那些是导入之后的产品动作
   ══════════════════════════════════════════════════════════════════ */
import * as api from './api';
import { groupLinesIntoSceneShots } from './scriptSummary';
import { looksLikeDialogueSegment } from './scriptFormat';

export const SCRIPT_ACCEPT_EXTS = [
  '.srt', '.txt', '.text', '.md', '.markdown', '.docx', '.pdf',
] as const;

export type ScriptAcceptExt = (typeof SCRIPT_ACCEPT_EXTS)[number];

export const SCRIPT_FILE_ACCEPT =
  '.srt,.txt,.text,.md,.markdown,.docx,.pdf,text/plain,application/x-subrip,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document';

export function extOf(name: string): string {
  const m = String(name || '').match(/\.[^.]+$/);
  return (m ? m[0] : '').toLowerCase();
}

export function isAcceptedScriptExt(ext: string): boolean {
  return (SCRIPT_ACCEPT_EXTS as readonly string[]).includes(ext);
}

/** 去掉中英文常见标点（「清除标点」开关） */
export function stripPunctuation(s: string): string {
  return String(s || '').replace(
    /[，。！？、；：""''「」『』（）【】《》〈〉…—~\-·,.!?;:'"()\[\]{}<>/\\|_=+\*&^%$#@`]/g,
    '',
  );
}

/** 粗解析 SRT → 纯台词（去序号与时间轴） */
export function parseSrtToText(raw: string): string {
  const lines = String(raw || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').split('\n');
  const out: string[] = [];
  for (const line of lines) {
    const t = line.trim();
    if (!t) continue;
    if (/^\d+$/.test(t)) continue;
    if (/^\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}\s*-->\s*\d{1,2}:\d{2}:\d{2}/.test(t)) continue;
    out.push(t.replace(/<[^>]+>/g, ''));
  }
  return out.join('\n').trim();
}

async function readFileAsTextUtf8(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onload = () => resolve(String(fr.result || ''));
    fr.onerror = () => reject(fr.error || new Error('读文件失败'));
    fr.readAsText(file, 'UTF-8');
  });
}

export type IngestScriptResult = {
  text: string;
  parts: { name: string; chars: number; kind: string }[];
  rejected: string[];
};

/** 多文件 → 合并纯文本。与「粘贴到 script」同一管道。 */
export async function ingestScriptFiles(
  files: File[],
  opts?: { onWarn?: (msg: string) => void },
): Promise<IngestScriptResult> {
  const parts: string[] = [];
  const meta: IngestScriptResult['parts'] = [];
  const rejected: string[] = [];
  const warn = opts?.onWarn || (() => undefined);

  for (const f of files) {
    const ext = extOf(f.name);
    if (!isAcceptedScriptExt(ext)) {
      rejected.push(f.name || ext || '无扩展名');
      continue;
    }
    if (ext === '.srt') {
      const raw = await readFileAsTextUtf8(f);
      const text = parseSrtToText(raw);
      if (text) {
        parts.push(text);
        meta.push({ name: f.name, chars: text.length, kind: 'srt' });
      } else {
        warn(`${f.name} 未解析出有效台词`);
      }
    } else {
      const b64 = await api.fileToBase64(f);
      const j = await api.uploadScript(f.name, b64);
      if (j.text) {
        parts.push(j.text);
        meta.push({ name: j.name || f.name, chars: j.chars || j.text.length, kind: ext.slice(1) });
      }
    }
  }
  return { text: parts.join('\n\n').trim(), parts: meta, rejected };
}

/** 旁白 / 画外 / 字幕等口播行 */
function looksLikeVoiceOverLine(line: string): boolean {
  return /^(旁白|解说|画外音|画外|字幕|VO|旁白音)\s*[：:]/.test(String(line || '').trim());
}

const SHOT_RE = /^(远景|全景|中景|近景|特写)/;
const ANGLE_RE = /平视|俯拍|仰拍|侧拍|过肩|斜侧|低机位|高机位|正面|侧面|鸟瞰/;
const TONE_RE = /暖黄|暖光|冷光|冷月|青灰|昏暗|昏黄|油灯|烛光|月光|冷白|暖色|冷色|暗调|亮调|阴影|灯影|雨夜|夜色|烛影|微光|侧光|顶光|逆光|柔光|日光|日色|晨光|夕照|阴天|薄暮|自然光|明亮|金黄|橙黄|黄昏|清冷|灰蓝|雾白/;
const DEIXIS_RE = /还是之前那个|上一个分镜|刚才那个|刚才那人|同上|那个女人|那个男人|还是刚才/;
/** 场次头 / 集号 / 剧本动作符 / 对白拼贴 */
const EPISODE_RE = /第?\s*\d+\s*集/;
const SCENE_CODE_RE = /(?:^|[\s　])\d{1,4}\s*[日夜][内外]/;
const SCENE_HEAD_RE = /^\d{1,4}\s+[日夜].{0,80}$/m;
const DIALOGUE_DUMP_RE = /[\u4e00-\u9fff]{1,8}\s*[：:]\s*.{2,}/;
const ACTION_MARK_RE = /[△▲]|OS\b|内心|心里想/;

/**
 * 这段文本**本身就是剧本结构**吗？（集号 / 场次头 / 动作符 / 指代上文 / 多行粘贴 / 对白拼贴）
 *
 * ⚠️ 与 isRawScriptCollagePrompt 的区别：这里**不要求**它「像一条合格的画面提示词」。
 * 用于「用户显式导入一列画面提示词」的通道 —— 那种输入已经是提示词了，
 * 拿景别/角度/影调三件套去卡它，只会把短句（比如一个名词短语）整条吞掉、静默清空。
 */
export function isScriptCollageText(prompt: string): boolean {
  const p = String(prompt || '').trim();
  if (!p) return true;
  // 集号标题或含集号但无景别
  if (EPISODE_RE.test(p) && !SHOT_RE.test(p)) return true;
  if (p.length <= 28 && EPISODE_RE.test(p)) return true;
  // 场次头：日外/夜内 + 地点码
  if (SCENE_CODE_RE.test(p) && !SHOT_RE.test(p)) return true;
  if (SCENE_HEAD_RE.test(p.split('\n', 1)[0] || '') && !SHOT_RE.test(p)) return true;
  // 剧本动作符 / 内心 OS
  if (ACTION_MARK_RE.test(p)) return true;
  if (DEIXIS_RE.test(p)) return true;
  // 多行剧本粘贴
  if (p.split('\n').filter(Boolean).length >= 3) return true;
  // 对白拼贴：两处及以上「角色：台词」
  const dlgHits = p.match(/[\u4e00-\u9fff]{1,8}\s*[：:]\s*/g) || [];
  if (dlgHits.length >= 2 && !SHOT_RE.test(p)) return true;
  if (dlgHits.length >= 2 && DIALOGUE_DUMP_RE.test(p) && p.length > 40 && !ANGLE_RE.test(p)) return true;
  return false;
}

/**
 * 是否像「剧本拼贴」而非可生图画面提示词。
 * 供 scriptLinesToShots / 预览门闸共用（**不**用于「显式导入提示词」通道）。
 */
export function isRawScriptCollagePrompt(prompt: string): boolean {
  const p = String(prompt || '').trim();
  if (isScriptCollageText(p)) return true;
  // 缺生图要素
  if (!SHOT_RE.test(p)) return true;
  if (!ANGLE_RE.test(p)) return true;
  if (!TONE_RE.test(p)) return true;
  if (p.length < 18) return true;
  return false;
}

/**
 * 把一段剧本块拆成「画面提示词」与「台词/文案」。
 * · 叙述/动作/场景/空镜行 → 候选 prompt（若仍像剧本拼贴则置空，留给豆包重写）
 * · 真角色对白、旁白/字幕 → dialogue
 */
export function splitChunkIntoPromptAndDialogue(chunk: string): { prompt: string; dialogue: string } {
  const raw = String(chunk || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').trim();
  if (!raw) return { prompt: '', dialogue: '' };
  const lines = raw.split('\n').map((l) => l.trim()).filter(Boolean);
  const vis: string[] = [];
  const dlg: string[] = [];
  for (const line of lines) {
    if (looksLikeVoiceOverLine(line) || looksLikeDialogueSegment(line)) dlg.push(line);
    else vis.push(line);
  }
  let prompt = vis.join('\n').trim();
  const dialogue = (dlg.length ? dlg.join('\n') : (!vis.length ? raw : '')).trim();
  // v4：绝不把集号/△/场次头/对白拼贴当作画面提示词
  if (prompt && isRawScriptCollagePrompt(prompt)) {
    prompt = '';
  }
  return { prompt, dialogue };
}

/**
 * 预览/导入纠偏：画面提示词为空、台词里却塞了场景叙述时，把叙述挪回 prompt。
 * 已有合格 prompt 时不改。若挪回后仍是剧本拼贴 → prompt 置空。
 */
export function coerceMisplacedPromptDialogue(
  prompt: string,
  dialogue: string,
): { prompt: string; dialogue: string } {
  const p0 = String(prompt ?? '').trim();
  const d0 = String(dialogue ?? '').trim();
  if (p0 && !isRawScriptCollagePrompt(p0)) return { prompt: p0, dialogue: d0 };
  if (p0 && isRawScriptCollagePrompt(p0)) {
    // 已有拼贴：拆出对白，prompt 清空等重写
    const split = splitChunkIntoPromptAndDialogue([p0, d0].filter(Boolean).join('\n'));
    return { prompt: '', dialogue: split.dialogue || d0 };
  }
  if (!d0) return { prompt: '', dialogue: '' };
  const split = splitChunkIntoPromptAndDialogue(d0);
  // split 已对 collage 置空
  return { prompt: split.prompt, dialogue: split.dialogue || (split.prompt ? '' : d0) };
}

/** 剧本纯文本 → 分镜行（无 Comfy 时的即时落盘；zone1/豆包稍后覆盖细化）。
 *  autoSplit=true：按主场景合并同场连续对白/动作，禁止 1 行 1 镜。
 *  v4：prompt 只保留已通过生图门闸的描述；剧本拼贴一律留空，强制预览豆包重写。
 */
export function scriptLinesToShots(
  script: string,
  autoSplit: boolean,
  opts?: { targetShots?: number; density?: number },
): Array<Record<string, unknown>> {
  const raw = String(script || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').trim();
  if (!raw) return [];
  let chunks: string[] = [];
  if (!autoSplit) {
    chunks = [raw];
  } else {
    chunks = groupLinesIntoSceneShots(raw, {
      targetShots: opts?.targetShots,
      density: opts?.density,
    });
    if (!chunks.length) chunks = [raw];
  }
  const defCam = '推近';
  const defSec = 4;
  return chunks.map((chunk, i) => {
    const { prompt, dialogue } = splitChunkIntoPromptAndDialogue(chunk);
    return {
      sid: String(i + 1),
      shot_no: String(i + 1),
      index: i + 1,
      prompt, // 可能为空 —— 预览必须走豆包生成
      dialogue,
      seconds: defSec,
      camera: defCam,
      gen_mode: 't2i',
      engine: '',
      ref_image: '',
      ref_scene: '',
      ref_video: '',
      status: 'empty',
      asset_status: '',
    };
  });
}

