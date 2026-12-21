/* ══════════════════════════════════════════════════════════════════
   文案创作 — 落地卡「新建文案」+ 三栏编辑器（小说搜索 / 爆款开头 /
   原文+AI改写 / 正式文案+导入视频创作）。AI改写：有文本模型配置则走
   /api/llm_chat，否则 Toast。不做仙宫云 / 密钥回显 / 工作流 JSON。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useMemo, useState } from 'react';
import {
  Button, Input, Modal, Select, TextArea, Toast, Typography,
} from '@douyinfe/semi-ui';
import {
  IconDelete, IconEdit, IconExit, IconExport, IconFile,
  IconSearch, IconSync,
} from '@douyinfe/semi-icons';
import * as api from '../api';
import { useApp } from '../store/AppContext';
import { requestPage } from '../layout/pages';

const { Text, Title } = Typography;

const FONT_OPTS = [14, 16, 18, 20, 22, 24, 28].map((n) => ({ value: n, label: `${n}px` }));
const REWRITE_CMDS = [
  { value: '', label: '选择改文命令' },
  { value: 'polish', label: '润色优化' },
  { value: 'shorten', label: '精简压缩' },
  { value: 'hook', label: '强化开头钩子' },
  { value: 'oral', label: '口语化改写' },
  { value: 'drama', label: '漫剧旁白风格' },
];
const PERSON_OPTS = [
  { value: '第一人称', label: '第一人称' },
  { value: '第二人称', label: '第二人称' },
  { value: '第三人称', label: '第三人称' },
];
const HOOK_STRUCTS = [
  { value: 'contrast', label: '对比结构' },
  { value: 'suspense', label: '悬念开场' },
  { value: 'conflict', label: '冲突直给' },
  { value: 'question', label: '设问引入' },
];
const HOOK_COUNTS = [3, 5, 8, 10].map((n) => ({ value: n, label: `生成${n}条` }));

function countChars(s: string): number {
  return Array.from(String(s || '').replace(/\s+/g, '')).length;
}

function hasLlmConfig(settings: Record<string, unknown>): { ok: boolean; model: string; base: string } {
  const base = String(settings.llm_base_url ?? '').trim();
  const model = String(settings.llm_model ?? '').trim();
  const key = String(settings.llm_api_key ?? '').trim();
  return { ok: !!(base && model && key), model, base };
}

function cmdInstruction(cmd: string, person: string, hero: string): string {
  const bits: string[] = [];
  switch (cmd) {
    case 'polish': bits.push('请润色优化，保持原意，语言更流畅有画面感'); break;
    case 'shorten': bits.push('请精简压缩，保留关键冲突与信息'); break;
    case 'hook': bits.push('请强化开头钩子，前三句更抓人'); break;
    case 'oral': bits.push('请改成口语化旁白，适合短视频口播'); break;
    case 'drama': bits.push('请改成漫剧旁白风格，镜头感强'); break;
    default: bits.push('请改写下文案，使其更适合短视频漫剧');
  }
  if (person) bits.push(`人称：${person}`);
  if (hero.trim()) bits.push(`主角名：${hero.trim()}`);
  return bits.join('。') + '。只输出改写后的正文，不要解释。';
}

export function CopywritingPage() {
  const { settings, setSetting, patchSettings, saveSettings, say } = useApp();
  const [mode, setMode] = useState<'landing' | 'editor'>('landing');
  const [title, setTitle] = useState('新文案1');
  const [editingTitle, setEditingTitle] = useState(false);
  const [sideTab, setSideTab] = useState<'novel' | 'hook'>('novel');
  const [rewriteCmd, setRewriteCmd] = useState('');
  const [origFont, setOrigFont] = useState(20);
  const [bodyFont, setBodyFont] = useState(20);
  const [orig, setOrig] = useState('');
  const [formal, setFormal] = useState('');
  const [person, setPerson] = useState('第一人称');
  const [hero, setHero] = useState('');
  const [novelQ, setNovelQ] = useState('');
  const [novelHits, setNovelHits] = useState<string[]>([]);
  const [hookStruct, setHookStruct] = useState('contrast');
  const [hookCount, setHookCount] = useState(5);
  const [hookResults, setHookResults] = useState<string[]>([]);
  const [rewriting, setRewriting] = useState(false);
  const [hooking, setHooking] = useState(false);
  const [findOpen, setFindOpen] = useState(false);
  const [findText, setFindText] = useState('');
  const [replaceText, setReplaceText] = useState('');

  const origN = useMemo(() => countChars(orig), [orig]);
  const formalN = useMemo(() => countChars(formal), [formal]);
  const llm = useMemo(() => hasLlmConfig(settings as Record<string, unknown>), [settings]);

  const exitEditor = () => {
    setMode('landing');
  };

  const onFindReplace = () => {
    if (!findText) {
      Toast.warning('请输入查找内容');
      return;
    }
    const src = formal.includes(findText) ? 'formal' : 'orig';
    if (src === 'formal') {
      const n = formal.split(findText).length - 1;
      setFormal(formal.split(findText).join(replaceText));
      Toast.success(`正式文案已替换 ${n} 处`);
    } else {
      const n = orig.split(findText).length - 1;
      if (!n) {
        Toast.info('未找到匹配内容');
        return;
      }
      setOrig(orig.split(findText).join(replaceText));
      Toast.success(`原文文案已替换 ${n} 处`);
    }
    setFindOpen(false);
  };

  const clearOrig = () => setOrig('');
  const clearFormal = () => setFormal('');

  const typesetOrig = () => {
    const next = orig
      .replace(/\r\n/g, '\n')
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean)
      .join('\n\n');
    setOrig(next);
    Toast.success('已排版原文');
  };

  const formatFormal = () => {
    const next = formal
      .replace(/\r\n/g, '\n')
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean)
      .join('\n\n');
    setFormal(next);
    Toast.success('已格式化正式文案');
  };

  const transcribeStub = () => {
    Toast.info('转录需音频/视频输入，当前编辑器未接转录后端');
  };

  const searchNovel = () => {
    const q = novelQ.trim();
    if (!q) {
      Toast.warning('请输入搜索词');
      return;
    }
    // 本地占位结果，不伪造网文抓取后端
    setNovelHits([
      `「${q}」相关开篇示例：那年雨夜，他终于推开那扇门……`,
      `「${q}」爽点提示：身份反转 + 当众打脸，三句内抛冲突。`,
      `「${q}」可借鉴结构：悬念提问 → 短答反转 → 立人设。`,
    ]);
    Toast.info('小说搜索为本地示例，未接外部书源');
  };

  const applyHitToOrig = (text: string) => {
    setOrig((prev) => (prev ? `${prev}\n\n${text}` : text));
    Toast.success('已写入原文文案');
  };

  const aiRewrite = useCallback(async () => {
    const src = orig.trim();
    if (!src) {
      Toast.warning('请先填写原文文案');
      return;
    }
    if (!llm.ok) {
      Toast.warning({ content: '请先在「文本模型」配置 base_url / model / API Key', duration: 4 });
      return;
    }
    setRewriting(true);
    try {
      const instruction = cmdInstruction(rewriteCmd, person, hero);
      const r = await api.llmChat({
        messages: [
          { role: 'system', content: instruction },
          { role: 'user', content: src },
        ],
        temperature: Number(settings.llm_temperature ?? 0.7) || 0.7,
        max_tokens: 2048,
      });
      if (!r.ok || !String(r.text || '').trim()) {
        Toast.error(String(r.desc || r.error || 'AI改写失败'));
        return;
      }
      setFormal(String(r.text).trim());
      Toast.success(`AI改写完成（${llm.model || '文本模型'}）`);
    } catch (e) {
      Toast.error('AI改写失败：' + ((e as Error).message || '未知错误'));
    } finally {
      setRewriting(false);
    }
  }, [orig, llm, rewriteCmd, person, hero, settings.llm_temperature]);

  const genHooks = useCallback(async () => {
    const src = (orig.trim() || formal.trim());
    if (!src) {
      Toast.warning('请先有原文或正式文案，再生成爆款开头');
      return;
    }
    if (!llm.ok) {
      Toast.warning({ content: '请先在「文本模型」配置后再生成爆款开头', duration: 4 });
      return;
    }
    setHooking(true);
    try {
      const structLabel = HOOK_STRUCTS.find((x) => x.value === hookStruct)?.label || hookStruct;
      const prompt =
        `请基于下文生成 ${hookCount} 条短视频「爆款开头」，结构倾向：${structLabel}。` +
        `每条独立一行，不要编号以外的解释。\n\n原文：\n${src.slice(0, 3000)}`;
      const r = await api.llmChat({
        messages: [{ role: 'user', content: prompt }],
        temperature: 0.9,
        max_tokens: 1024,
      });
      if (!r.ok || !String(r.text || '').trim()) {
        Toast.error(String(r.desc || r.error || '生成失败'));
        return;
      }
      const lines = String(r.text)
        .split(/\n+/)
        .map((l) => l.replace(/^\s*\d+[\.\)、]\s*/, '').trim())
        .filter(Boolean)
        .slice(0, hookCount);
      setHookResults(lines);
      Toast.success(`已生成 ${lines.length} 条开头`);
    } catch (e) {
      Toast.error('生成失败：' + ((e as Error).message || '未知错误'));
    } finally {
      setHooking(false);
    }
  }, [orig, formal, llm, hookStruct, hookCount]);

  const importToVideo = useCallback(async () => {
    const text = formal.trim();
    if (!text) {
      Toast.warning('正式文案为空，无法导入');
      return;
    }
    try {
      patchSettings({ script: text, drama_name: title || '新文案1' });
      setSetting('script', text);
      if (title) setSetting('drama_name', title);
      await saveSettings();
      Toast.success('已写入剧本并打开视频创作');
      say('文案已导入到视频创作（script）', 'ok', 4000);
      requestPage('video-create');
    } catch (e) {
      Toast.error('导入失败：' + ((e as Error).message || '未知错误'));
    }
  }, [formal, title, patchSettings, setSetting, saveSettings, say]);

  if (mode === 'landing') {
    return (
      <div className="drama-copy-landing">
        <button
          type="button"
          className="drama-copy-card"
          onClick={() => setMode('editor')}
        >
          <div className="drama-copy-card-art" aria-hidden="true">
            <IconEdit size="extra-large" />
          </div>
          <div className="drama-copy-card-title">新建文案</div>
          <div className="drama-copy-card-sub">神文在手，天下我有</div>
        </button>
      </div>
    );
  }

  return (
    <div className="drama-copy-editor">
      <div className="drama-copy-toolbar">
        <div className="drama-copy-toolbar-left">
          <Button
            type="danger"
            theme="solid"
            icon={<IconExit />}
            className="drama-copy-exit"
            onClick={exitEditor}
          >
            退出
          </Button>
          {editingTitle ? (
            <Input
              value={title}
              onChange={setTitle}
              onBlur={() => setEditingTitle(false)}
              onEnterPress={() => setEditingTitle(false)}
              style={{ width: 160 }}
              autoFocus
            />
          ) : (
            <button type="button" className="drama-copy-title-btn" onClick={() => setEditingTitle(true)}>
              <span>{title || '新文案1'}</span>
              <IconEdit size="small" />
            </button>
          )}
        </div>
        <div className="drama-copy-toolbar-right">
          <span className="drama-copy-tb-label">改文命令</span>
          <Select
            value={rewriteCmd}
            onChange={(v) => setRewriteCmd(String(v))}
            optionList={REWRITE_CMDS}
            style={{ width: 140 }}
            placeholder="选择改文命令"
          />
          <span className="drama-copy-tb-label">原文字号</span>
          <Select
            value={origFont}
            onChange={(v) => setOrigFont(Number(v))}
            optionList={FONT_OPTS}
            style={{ width: 88 }}
          />
          <span className="drama-copy-tb-label">正文字号</span>
          <Select
            value={bodyFont}
            onChange={(v) => setBodyFont(Number(v))}
            optionList={FONT_OPTS}
            style={{ width: 88 }}
          />
          <Button icon={<IconSearch />} onClick={() => setFindOpen(true)}>
            查找替换
          </Button>
        </div>
      </div>

      <div className={`drama-copy-body drama-copy-body--${sideTab}`}>
        <nav className="drama-copy-rail" aria-label="文案侧栏">
          <button
            type="button"
            className={sideTab === 'novel' ? 'is-active' : ''}
            onClick={() => setSideTab('novel')}
            title="小说搜索"
          >
            <IconFile />
            <span>小说搜索</span>
          </button>
          <button
            type="button"
            className={sideTab === 'hook' ? 'is-active' : ''}
            onClick={() => setSideTab('hook')}
            title="爆款开头"
          >
            <IconEdit />
            <span>爆款开头</span>
          </button>
        </nav>

        {sideTab === 'novel' ? (
          <section className="drama-copy-panel drama-copy-novel">
            <div className="drama-copy-panel-hd">小说搜索</div>
            <div className="drama-copy-novel-search">
              <Input
                prefix={<IconSearch />}
                value={novelQ}
                onChange={setNovelQ}
                placeholder="搜索小说 / 题材关键词"
                onEnterPress={searchNovel}
              />
              <Button theme="solid" type="primary" onClick={searchNovel}>搜索</Button>
            </div>
            <div className="drama-copy-novel-hits">
              {novelHits.length === 0 ? (
                <Text type="tertiary">输入关键词搜索（本地示例，无外部书源）</Text>
              ) : (
                novelHits.map((h, i) => (
                  <button key={i} type="button" className="drama-copy-hit" onClick={() => applyHitToOrig(h)}>
                    {h}
                  </button>
                ))
              )}
            </div>
          </section>
        ) : null}

        <section className="drama-copy-panel drama-copy-orig">
          <div className="drama-copy-panel-hd">原文文案<span>（{origN}字）</span></div>
          <TextArea
            value={orig}
            onChange={setOrig}
            placeholder="在此粘贴或写入原文…"
            style={{ fontSize: origFont }}
            className="drama-copy-textarea"
          />
          <div className="drama-copy-panel-ft">
            <Button icon={<IconDelete />} onClick={clearOrig}>清空</Button>
            <Button onClick={typesetOrig}>排版</Button>
            <Button onClick={transcribeStub}>转录</Button>
            <Select
              value={person}
              onChange={(v) => setPerson(String(v))}
              optionList={PERSON_OPTS}
              style={{ width: 110 }}
            />
            <Input
              value={hero}
              onChange={setHero}
              placeholder="输入主角名字"
              style={{ width: 120 }}
            />
            <Button
              theme="solid"
              type="primary"
              icon={<IconSync />}
              loading={rewriting}
              onClick={() => void aiRewrite()}
            >
              AI改写
            </Button>
          </div>
        </section>

        <section className="drama-copy-panel drama-copy-formal">
          <div className="drama-copy-panel-hd">正式文案<span>（{formalN}字）</span></div>
          <TextArea
            value={formal}
            onChange={setFormal}
            placeholder="AI改写或手工编辑后的正式文案…"
            style={{ fontSize: bodyFont }}
            className="drama-copy-textarea"
          />
          <div className="drama-copy-panel-ft">
            <Button icon={<IconDelete />} onClick={clearFormal}>清空</Button>
            <Button onClick={formatFormal}>格式化</Button>
            <Button
              theme="solid"
              type="primary"
              icon={<IconExport />}
              onClick={() => void importToVideo()}
            >
              导入到视频创作
            </Button>
          </div>
        </section>

        {sideTab === 'hook' ? (
          <section className="drama-copy-panel drama-copy-hook">
            <div className="drama-copy-panel-hd">爆款开头</div>
            <div className="drama-copy-hook-bar">
              <Select
                value={hookStruct}
                onChange={(v) => setHookStruct(String(v))}
                optionList={HOOK_STRUCTS}
                style={{ flex: 1 }}
              />
              <Select
                value={hookCount}
                onChange={(v) => setHookCount(Number(v))}
                optionList={HOOK_COUNTS}
                style={{ width: 110 }}
              />
              <Button theme="solid" type="primary" loading={hooking} onClick={() => void genHooks()}>
                生成
              </Button>
            </div>
            <div className="drama-copy-hook-list">
              {hookResults.length === 0 ? (
                <Text type="tertiary">选择结构与条数后点「生成」</Text>
              ) : (
                hookResults.map((h, i) => (
                  <button key={i} type="button" className="drama-copy-hit" onClick={() => applyHitToOrig(h)}>
                    {h}
                  </button>
                ))
              )}
            </div>
          </section>
        ) : null}
      </div>

      <Modal
        title="查找替换"
        visible={findOpen}
        onCancel={() => setFindOpen(false)}
        onOk={onFindReplace}
        okText="全部替换"
        cancelText="取消"
        width={420}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <Input prefix="查找" value={findText} onChange={setFindText} placeholder="查找内容" />
          <Input prefix="替换" value={replaceText} onChange={setReplaceText} placeholder="替换为" />
        </div>
      </Modal>
    </div>
  );
}
