/* ══════════════════════════════════════════════════════════════════
   模型配置（统一面板）
   文本 / 生图 / 生视频 三区：通道、端点、模型 id、密钥（密码框，不 echo）。
   入口：系统设置 →「模型配置」；旧 tab txt/media/img/vid/llm 均重定向至此。
   ══════════════════════════════════════════════════════════════════ */
import { Suspense, lazy, useEffect, useState } from 'react';
import { Select, Spin, Tabs, Typography } from '@douyinfe/semi-ui';
import { useApp } from '../store/AppContext';
import { SaveSettingsButton } from './SaveSettingsButton';

const LlmPage = lazy(() =>
  import('../pages/LlmPage').then((m) => ({ default: m.LlmPage })));
const MediaPage = lazy(() =>
  import('../pages/MediaPage').then((m) => ({ default: m.MediaPage })));
const AudioModelsPage = lazy(() =>
  import('../pages/AudioModelsPage').then((m) => ({ default: m.AudioModelsPage })));

const { TabPane } = Tabs;
const { Text } = Typography;

const GATE_FIELDS = Object.freeze(['person_action_gate'] as const);

const PERSON_ACTION_OPTS = [
  { value: 'on', label: '强制带角色推理' },
  { value: 'auto', label: '自动' },
  { value: 'off', label: '关闭' },
] as const;

export type ModelConfigSection = 'txt' | 'img' | 'vid' | 'audio';

export function ModelConfigPage({
  section,
  onSectionChange,
}: {
  /** 打开时定位的子区：文本 / 生图 / 生视频 */
  section?: ModelConfigSection;
  onSectionChange?: (s: ModelConfigSection) => void;
}) {
  const { settings, setSetting } = useApp();
  const [sub, setSub] = useState<ModelConfigSection>(section || 'txt');

  useEffect(() => {
    if (section && section !== sub) setSub(section);
  }, [section]); // eslint-disable-line react-hooks/exhaustive-deps

  const change = (k: string) => {
    const next = (k === 'img' || k === 'vid' || k === 'txt' || k === 'audio') ? k : 'txt';
    setSub(next);
    onSectionChange?.(next);
  };

  return (
    <div className="drama-model-config">
      <Text type="tertiary" size="small" style={{ display: 'block', marginBottom: 8, lineHeight: 1.6 }}>
        日常只选通道（生图再加风格包）。当前通道的 API Key 就在本页通道卡片里填（密码框，不会 toast 明文）；Checkpoint / 采样 / 一致性 / 编辑引擎收在「高级」。
        镜级图生视频参数仍可在分镜「图生视频设置」调整。
      </Text>
      <Tabs
        type="button"
        activeKey={sub}
        onChange={change}
        className="drama-model-config-tabs"
      >
        <TabPane tab="文本" itemKey="txt">
          <div className="drama-gs-embed" style={{ paddingTop: 8 }}>
            <div className="drama-gs-row" style={{ marginBottom: 12 }}>
              <div className="drama-gs-label">
                <span>分镜推理角色</span>
                <span className="drama-gs-tip">person_action_gate：on/auto/off</span>
              </div>
              <div className="drama-gs-control">
                <Select
                  value={String(settings.person_action_gate ?? 'on') || 'on'}
                  onChange={(v) => setSetting('person_action_gate', String(v))}
                  style={{ width: '100%', maxWidth: 320 }}
                  optionList={PERSON_ACTION_OPTS.map((o) => ({ label: o.label, value: o.value }))}
                />
                <div style={{ marginTop: 8 }}>
                  <SaveSettingsButton fields={GATE_FIELDS} hint="推理角色闸门已保存" />
                </div>
              </div>
            </div>
            <Suspense fallback={<div className="drama-gs-embed-loading"><Spin /> 加载文本模型…</div>}>
              <LlmPage />
            </Suspense>
          </div>
        </TabPane>
        <TabPane tab="生图" itemKey="img">
          <div className="drama-gs-embed" style={{ paddingTop: 8 }}>
            <Suspense fallback={<div className="drama-gs-embed-loading"><Spin /> 加载生图配置…</div>}>
              <MediaPage scope="img" />
            </Suspense>
          </div>
        </TabPane>
        <TabPane tab="生视频" itemKey="vid">
          <div className="drama-gs-embed" style={{ paddingTop: 8 }}>
            <Suspense fallback={<div className="drama-gs-embed-loading"><Spin /> 加载生视频配置…</div>}>
              <MediaPage scope="vid" />
            </Suspense>
          </div>
        </TabPane>
        <TabPane tab="配音配乐" itemKey="audio">
          <div className="drama-gs-embed" style={{ paddingTop: 8 }}>
            <Suspense fallback={<div className="drama-gs-embed-loading"><Spin /> 加载配音配乐配置…</div>}>
              <AudioModelsPage />
            </Suspense>
          </div>
        </TabPane>
      </Tabs>
    </div>
  );
}
