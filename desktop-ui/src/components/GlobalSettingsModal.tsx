/* ══════════════════════════════════════════════════════════════════
   系统设置弹窗（创客AI 风格：标题 + Tab + 左标签右控件）
   原侧栏「剧本与设定 / 画面风格 / 文本模型 / 生图生视频 / 云服务器 / 输出设定 / 当前剧集」并入 Tab；
   文本+生图+生视频模型配置合并为单一「模型配置」页（子区：文本/生图/生视频）。
   旧 tab txt/media/img/vid/llm 重定向到 models；更新记录仅首页面板，不并入设置。
   ══════════════════════════════════════════════════════════════════ */
import { Suspense, lazy, useCallback, useEffect, useState, type ReactNode } from 'react';
import {
  Button, Input, Modal, Select, Spin, Tabs, Typography,
} from '@douyinfe/semi-ui';
import { IconFolderOpen, IconExternalOpen } from '@douyinfe/semi-icons';
import * as api from '../api';
import { useApp } from '../store/AppContext';
import { SaveSettingsButton } from './SaveSettingsButton';
import { requestPage } from '../layout/pages';
import {
  HOTKEY_DEFS, type HotkeyMap, readHotkeys, writeHotkeys, normalizeChord,
} from '../hotkeys';

const ScriptSetupPage = lazy(() =>
  import('../pages/ScriptSetupPage').then((m) => ({ default: m.ScriptSetupPage })));
const StylePage = lazy(() =>
  import('../pages/StylePage').then((m) => ({ default: m.StylePage })));
const CloudPage = lazy(() =>
  import('../pages/CloudPage').then((m) => ({ default: m.CloudPage })));
const OutputPage = lazy(() =>
  import('../pages/OutputPage').then((m) => ({ default: m.OutputPage })));
const EpisodePage = lazy(() =>
  import('../pages/EpisodePage').then((m) => ({ default: m.EpisodePage })));
const ModelConfigPage = lazy(() =>
  import('./ModelConfigPage').then((m) => ({ default: m.ModelConfigPage })));

const { Text } = Typography;
const { TabPane } = Tabs;

const SFX_KEY = 'drama.sfx';
const SFX_DEFAULT = '打开';

const SYS_FIELDS = Object.freeze(['root', 'comfy_url'] as const);

function readSfx(): string {
  try {
    const v = localStorage.getItem(SFX_KEY);
    if (v === '打开' || v === '关闭') return v;
  } catch { /* ignore */ }
  return SFX_DEFAULT;
}

function writeSfx(v: string) {
  try { localStorage.setItem(SFX_KEY, v); } catch { /* ignore */ }
}

function GsRow({ label, tip, children }: {
  label: string;
  tip?: string;
  children: ReactNode;
}) {
  return (
    <div className="drama-gs-row">
      <div className="drama-gs-label">
        <span>{label}</span>
        {tip ? <span className="drama-gs-tip">{tip}</span> : null}
      </div>
      <div className="drama-gs-control">{children}</div>
    </div>
  );
}

/** 并入设置的页面 Tab（与侧栏 key 对齐，便于 dispatchOpenSettings） */
const EMBED_TABS = new Set(['script', 'style', 'models', 'cloud', 'output', 'episode']);

/** 旧入口 → 模型配置子区 */
const LEGACY_MODEL_TABS: Record<string, 'txt' | 'img' | 'vid' | 'audio'> = {
  txt: 'txt', llm: 'txt',
  img: 'img', media: 'img',
  vid: 'vid',
};

function resolveOpenTab(raw?: string): { tab: string; section?: 'txt' | 'img' | 'vid' | 'audio' } {
  const k = String(raw || '').trim();
  if (!k) return { tab: 'sys' };
  if (k === 'models' || k === 'model') return { tab: 'models', section: 'txt' };
  if (k in LEGACY_MODEL_TABS) return { tab: 'models', section: LEGACY_MODEL_TABS[k] };
  // models:txt / models:img / models:vid
  if (k.startsWith('models:')) {
    const sec = k.split(':')[1];
    if (sec === 'txt' || sec === 'img' || sec === 'vid' || sec === 'audio') return { tab: 'models', section: sec };
    return { tab: 'models', section: 'txt' };
  }
  return { tab: k };
}

export function GlobalSettingsModal({
  visible, onClose, initialTab, initialSection,
}: {
  visible: boolean;
  onClose: () => void;
  /** 打开时定位到的 Tab（sys/models/quick/script/style/cloud；兼容 img/vid/llm/txt/media） */
  initialTab?: string;
  /** 模型配置子区：txt/img/vid */
  initialSection?: 'txt' | 'img' | 'vid' | 'audio';
}) {
  const { boot, settings, setSetting, say } = useApp();
  const [pickingRoot, setPickingRoot] = useState(false);
  const [sfx, setSfx] = useState(SFX_DEFAULT);
  const [tab, setTab] = useState('sys');
  const [modelSection, setModelSection] = useState<'txt' | 'img' | 'vid' | 'audio'>('txt');
  const [hotkeys, setHotkeys] = useState<HotkeyMap>(() => readHotkeys());

  useEffect(() => {
    if (visible) {
      setSfx(readSfx());
      setHotkeys(readHotkeys());
      if (initialTab || initialSection) {
        const r = resolveOpenTab(initialTab);
        setTab(r.tab);
        const sec = initialSection || r.section;
        if (sec) setModelSection(sec);
      } else {
        // 顶栏「全局设置」无指定 Tab：落到有实体控件的系统设置，避免停留在空态/上次已卸载页
        setTab('sys');
      }
    }
  }, [visible, initialTab, initialSection]);

  const browseRoot = useCallback(async () => {
    setPickingRoot(true);
    try {
      const r = await api.pickDir(String(settings.root ?? ''));
      const path = String(r.path || '').trim();
      if (path) setSetting('root', path);
    } catch (e) {
      say('选择目录失败：' + (e as Error).message, 'err');
    } finally {
      setPickingRoot(false);
    }
  }, [settings.root, setSetting, say]);

  const openRoot = useCallback(async () => {
    const path = String(settings.root ?? '').trim();
    if (!path) { say('请先设置默认项目保存位置', 'warn'); return; }
    try { await api.openPath(path); }
    catch (e) { say('打开失败：' + (e as Error).message, 'err'); }
  }, [settings.root, say]);

  /** pingComfy 读已存 settings.comfy_url，故先落盘当前值再 ping。 */
  const persistHotkey = useCallback((action: keyof HotkeyMap, raw: string) => {
    const next = { ...hotkeys, [action]: normalizeChord(raw) || hotkeys[action] };
    const saved = writeHotkeys(next);
    setHotkeys(saved);
  }, [hotkeys]);

  const comfyDesc = boot?.comfy?.desc || '';
  const comfyUrl = String(settings.comfy_url ?? boot?.comfy?.url ?? '').trim();

  return (
    <Modal
      title="系统设置"
      visible={visible}
      onCancel={onClose}
      footer={null}
      width={EMBED_TABS.has(tab) ? 980 : 760}
      maskClosable
      className="drama-gs-modal"
      bodyStyle={{ paddingTop: 8 }}
    >
      <Tabs
        type="line"
        collapsible
        activeKey={tab}
        onChange={(k) => setTab(String(k))}
        className="drama-gs-tabs"
      >
        <TabPane tab="剧本与设定" itemKey="script">
          <div className="drama-gs-embed drama-gs-embed--script">
            <Suspense fallback={<div className="drama-gs-embed-loading"><Spin /> 加载剧本与设定…</div>}>
              <ScriptSetupPage intent="assets" onGotoStoryboard={() => { requestPage('storyboard'); onClose(); }} />
            </Suspense>
          </div>
        </TabPane>
        <TabPane tab="模型配置" itemKey="models">
          <div className="drama-gs-embed">
            <Suspense fallback={<div className="drama-gs-embed-loading"><Spin /> 加载模型配置…</div>}>
              <ModelConfigPage
                section={modelSection}
                onSectionChange={setModelSection}
              />
            </Suspense>
          </div>
        </TabPane>
        <TabPane tab="画面风格" itemKey="style">
          <div className="drama-gs-embed">
            <Suspense fallback={<div className="drama-gs-embed-loading"><Spin /> 加载画面风格…</div>}>
              <StylePage />
            </Suspense>
          </div>
        </TabPane>
        <TabPane tab="快捷键" itemKey="quick">
          <div className="drama-gs-body">
            {HOTKEY_DEFS.map((d) => (
              <GsRow key={d.action} label={d.label} tip={`默认 ${d.defaultChord}`}>
                <Input
                  value={hotkeys[d.action]}
                  onChange={(v) => setHotkeys((prev) => ({ ...prev, [d.action]: v }))}
                  onBlur={(e) => persistHotkey(d.action, (e.target as HTMLInputElement).value)}
                  placeholder={d.defaultChord}
                  style={{ maxWidth: 220 }}
                />
              </GsRow>
            ))}
            <div style={{ marginTop: 8 }}>
              <Button
                theme="solid"
                type="primary"
                onClick={() => {
                  const saved = writeHotkeys(hotkeys);
                  setHotkeys(saved);
                  say('快捷键已保存到本机', 'ok', 3000);
                }}
              >保存快捷键</Button>
              <Text type="tertiary" size="small" style={{ marginLeft: 10 }}>
                存 localStorage（drama.hotkeys）；输入框内打字不会触发全局快捷键
              </Text>
            </div>
          </div>
        </TabPane>
        <TabPane tab="云服务器" itemKey="cloud">
          <div className="drama-gs-embed">
            <Suspense fallback={<div className="drama-gs-embed-loading"><Spin /> 加载云服务器…</div>}>
              <CloudPage />
            </Suspense>
          </div>
        </TabPane>
        <TabPane tab="输出设定" itemKey="output">
          <div className="drama-gs-embed">
            <Suspense fallback={<div className="drama-gs-embed-loading"><Spin /> 加载输出设定…</div>}>
              <OutputPage />
            </Suspense>
          </div>
        </TabPane>
        <TabPane tab="当前剧集" itemKey="episode">
          <div className="drama-gs-embed">
            <Suspense fallback={<div className="drama-gs-embed-loading"><Spin /> 加载当前剧集…</div>}>
              <EpisodePage onOpenLog={() => {
                onClose();
                try { window.dispatchEvent(new Event('drama:open-log')); } catch { /* ignore */ }
              }} />
            </Suspense>
          </div>
        </TabPane>
        <TabPane tab="系统设置" itemKey="sys">
          <div className="drama-gs-body">
            <GsRow label="默认项目保存位置" tip="对应 settings.root；产物落在 根目录/剧名/">
              <div className="drama-gs-inline">
                <Input
                  value={String(settings.root ?? '')}
                  onChange={(v) => setSetting('root', v)}
                  placeholder="E:/…/output/漫剧"
                  style={{ flex: 1, minWidth: 0 }}
                />
                <Button
                  icon={<IconFolderOpen />}
                  loading={pickingRoot}
                  onClick={() => void browseRoot()}
                >浏览</Button>
                <Button
                  icon={<IconExternalOpen />}
                  theme="borderless"
                  type="tertiary"
                  onClick={() => void openRoot()}
                  disabled={!String(settings.root ?? '').trim()}
                >打开</Button>
              </div>
            </GsRow>

            <GsRow label="ComfyUI 地址" tip="settings.comfy_url；本机/远端共用">
              <Input
                value={comfyUrl}
                onChange={(v) => setSetting('comfy_url', v)}
                placeholder="http://127.0.0.1:8188"
              />
              {comfyDesc ? (
                <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 4 }}>
                  当前探测：{comfyDesc}
                </Text>
              ) : null}
            </GsRow>

            <GsRow label="编排端口" tip="drama_desktop 当前固定监听">
              <Input value="8760" disabled style={{ maxWidth: 160 }} />
            </GsRow>

            <GsRow
              label="本机 ComfyUI 地址"
              tip="comfy_url_local：配音 / 字幕 / 合成等强制在本机跑的阶段用它。留空则自动：comfy_url 是本机环回就用它，否则回落 127.0.0.1:8188"
            >
              <Input
                value={String(settings.comfy_url_local ?? '')}
                onChange={(v) => setSetting('comfy_url_local', v)}
                placeholder="留空＝自动"
              />
            </GsRow>

            <GsRow label="系统音效" tip="仅前端 localStorage：drama.sfx">
              <Select
                value={sfx}
                style={{ width: 160 }}
                optionList={[
                  { label: '打开', value: '打开' },
                  { label: '关闭', value: '关闭' },
                ]}
                onChange={(v) => {
                  const next = String(v) === '关闭' ? '关闭' : '打开';
                  setSfx(next);
                  writeSfx(next);
                }}
              />
            </GsRow>

            <GsRow label="提示说明">
              <Text type="tertiary" size="small" style={{ lineHeight: 1.7 }}>
                提示词英化走内置翻译（不依赖有道等第三方）。剪映草稿、Discord 上传、系统插件端口等创客专有能力本产品未接入，故不展示。
              </Text>
            </GsRow>

            <SaveSettingsButton fields={SYS_FIELDS} hint="系统设置已保存" />
          </div>
        </TabPane>
      </Tabs>
    </Modal>
  );
}