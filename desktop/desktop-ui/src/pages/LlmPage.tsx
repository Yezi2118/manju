/* ══════════════════════════════════════════════════════════════════
   文本解析模型（剧本 → 分镜表）
   · base_url / model / api_key / 温度 / 分镜模式 / 「空跑」开关
   ⭐ 「空跑」= 不调模型、出假分镜，用来先验流程（不花钱、不怕 Key 没配）
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useState } from 'react';
import { Button, Collapse, Input, InputNumber, Select, Switch, Tag, Typography } from '@douyinfe/semi-ui';
import { IconPlay, IconLink } from '@douyinfe/semi-icons';
import * as api from '../api';
import { useApp } from '../store/AppContext';
import { useRunner } from '../hooks/useRunner';
import { Field, FieldGrid, SectionCard } from '../components/Field';
import { SaveSettingsButton } from '../components/SaveSettingsButton';

const { Text } = Typography;

/* ⚠️ 模块级常量：避免每次渲染新建数组 → useEffect 死循环。 */
type TxtChannel = 'direct' | 'doubao' | 'deepseek' | 'mock';

const TXT_CHANNEL_LABEL: Record<TxtChannel, string> = {
  direct: 'OpenAI 兼容中转（本地中转站）',
  doubao: '豆包 Seed Evolving',
  deepseek: 'DeepSeek',
  mock: '空跑（不调模型）',
};

const LLM_FIELDS = Object.freeze([
  'txt_channel', 'llm_provider',
  'llm_base_url', 'llm_model', 'llm_api_key',
  'llm_temperature', 'storyboard_mode', 'mock',
  'vision_base_url', 'vision_model', 'vision_api_key',
]);

export function LlmPage() {
  const { boot, settings, setSetting, saveSettings, say, busy } = useApp();
  const { run } = useRunner();
  const P = boot?.presets;
  const mock = !!settings.mock;

  const [probing, setProbing] = useState(false);
  const [probe, setProbe] = useState<api.LlmProbeResult | null>(null);

  const doProbe = useCallback(async () => {
    setProbing(true);
    setProbe(null);
    try {
      /* ⚠️ 必须先落盘再测：probeLlm 读的是**后端已保存**的设置。
         用户刚改完 base_url / Key 还没到 600ms 防抖，直接测会测到旧值，
         得出「明明改对了却还报错」的假结论。 */
      await saveSettings();
      setProbe(await api.probeLlm());
    } catch (e) {
      setProbe({
        ok: false, stage: 'net', base: '',
        desc: (e as Error).message || '测试失败',
      });
    } finally {
      setProbing(false);
    }
  }, [saveSettings]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <SectionCard title="文本分析通道" hint="按需选择，不写死只走一端；与出图通道独立">
        <FieldGrid>
          <Field
            label="通道"
            tip="direct=本机/第三方 OpenAI 兼容中转；doubao / deepseek 为模板；mock=空跑先验流程。切换只改 llm_*，不碰出图通道。"
          >
            <Select
              value={((): TxtChannel => {
                const w = String(settings.txt_channel || settings.llm_provider || '').trim();
                if (w === 'direct' || w === 'doubao' || w === 'deepseek' || w === 'mock') return w;
                if (settings.mock) return 'mock';
                const base = String(settings.llm_base_url || '').toLowerCase();
                if (base.includes('volces.com')) return 'doubao';
                if (base.includes('deepseek')) return 'deepseek';
                return 'direct';
              })()}
              onChange={(v) => {
                const next = String(v) as TxtChannel;
                setSetting('txt_channel', next);
                setSetting('llm_provider', next);
                if (next === 'mock') {
                  setSetting('mock', true);
                  say('已切到空跑：区一不调模型', 'ok');
                  return;
                }
                setSetting('mock', false);
                if (next === 'doubao') {
                  setSetting('llm_base_url', String(settings.doubao_base_url || 'https://ark.cn-beijing.volces.com/api/v3'));
                  setSetting('llm_model', String(settings.doubao_llm_model || settings.llm_model || ''));
                  if (settings.doubao_api_key) setSetting('llm_api_key', settings.doubao_api_key);
                  say('已切到豆包文本通道（请确认 Key）', 'ok');
                } else if (next === 'deepseek') {
                  setSetting('llm_base_url', 'https://api.deepseek.com/v1');
                  setSetting('llm_model', 'deepseek-flash');
                  say('已切到 DeepSeek 模板（请自行填 Key）', 'ok');
                } else {
                  say('已切到 OpenAI 兼容中转：请确认下方 base_url / 模型 / Key', 'ok');
                }
              }}
              style={{ width: '100%' }}
              optionList={(Object.keys(TXT_CHANNEL_LABEL) as TxtChannel[]).map((k) => ({
                value: k,
                label: TXT_CHANNEL_LABEL[k],
              }))}
            />
          </Field>
        </FieldGrid>
        {String((boot as any)?.cloud?.txt_channel_fallback || '').trim() ? (
          <div style={{ marginTop: 8, fontSize: 12, color: 'var(--semi-color-warning)' }}>
            {String((boot as any).cloud.txt_channel_fallback)}
          </div>
        ) : null}
        <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 8 }}>
          选通道即可；Key / 地址在下方「高级」或生图页的豆包栏。与出图通道互不覆盖。
        </Text>
      </SectionCard>

      <SectionCard
        title="文本解析模型"
        hint="先选上方通道预设；多数情况不用改高级接口"
        actions={mock ? <Tag color="orange">空跑模式</Tag> : null}
      >
        <FieldGrid>
          <Field label="模型名" tip="例如 deepseek-flash / deepseek-v4-pro；切通道会自动填常用名">
            <Input
              value={String(settings.llm_model ?? '')}
              onChange={(v) => setSetting('llm_model', v)}
              placeholder="deepseek-flash"
            />
          </Field>

          <Field label="分镜模式" tip="不同模式对应不同的拆镜粒度与输出结构">
            <Select
              value={String(settings.storyboard_mode ?? '') || undefined}
              onChange={(v) => setSetting('storyboard_mode', v)}
              placeholder="选择分镜模式"
              style={{ width: '100%' }}
              optionList={(P?.storyboard_modes || []).map((g) => ({ label: g, value: g }))}
              filter
            />
          </Field>

          <Field
            label="空跑"
            tip="不调模型、出假分镜，用来先验通整条流程（不花钱、不需要 Key）"
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, height: 32 }}>
              <Switch
                checked={mock}
                onChange={(v) => setSetting('mock', v)}
              />
              <Text type="tertiary" size="small">
                {mock ? '已开启 —— 拆镜不会真的调用模型' : '已关闭 —— 会真实调用模型'}
              </Text>
            </div>
          </Field>
        </FieldGrid>

        <Collapse keepDOM style={{ marginTop: 12 }}>
          <Collapse.Panel header="高级 · 接口地址 / API Key / 温度" itemKey="llm-adv">
            <FieldGrid>
              <Field
                label="接口地址 (base_url)"
                tip="OpenAI 兼容端点，例如 https://api.deepseek.com/v1"
              >
                <Input
                  value={String(settings.llm_base_url ?? '')}
                  onChange={(v) => setSetting('llm_base_url', v)}
                  placeholder="https://api.deepseek.com/v1"
                />
              </Field>
              <Field
                label="API Key"
                tip={<>只存本机 <code className="drama-mono">data/settings.json</code>，不会写进工作流</>}
              >
                <Input
                  mode="password"
                  value={String(settings.llm_api_key ?? '')}
                  onChange={(v) => setSetting('llm_api_key', v)}
                  placeholder="sk-…"
                />
              </Field>
              <Field
                label="温度"
                tip="越高越随机。拆镜建议 0.3~0.7；太高会出现重复镜头"
              >
                <InputNumber
                  value={settings.llm_temperature == null ? undefined : Number(settings.llm_temperature)}
                  onChange={(v) => setSetting('llm_temperature', v ?? null)}
                  min={0} max={2} step={0.05}
                  style={{ width: '100%' }}
                  placeholder="0.7"
                />
              </Field>
            </FieldGrid>
          </Collapse.Panel>
        </Collapse>

        <div style={{ marginTop: 16, display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <Button
            theme="solid" type="primary" icon={<IconPlay />}
            disabled={busy}
            onClick={async () => {
              const ok = await run({ mode: 'stage', stage: 'zone1' }, { costShots: 0 });
              if (ok) say('已启动「剧本 → 分镜表」，完成后分镜会自动刷新', 'info', 6000);
            }}
          >执行：剧本 → 分镜表</Button>
          <Button
            icon={<IconLink />}
            loading={probing}
            onClick={() => void doProbe()}
            theme="light"
            type="tertiary"
          >测试模型连通</Button>
          <Text type="tertiary" size="small">
            区一是纯文本阶段，<b>不产生任何云端费用</b>。
          </Text>
        </div>

        <SaveSettingsButton fields={LLM_FIELDS} hint="文本模型配置已保存" />

        {/* ⭐ 测试结果直接展示（不是一闪而过的 toast）：
            「11128 渠道校验」和「401 Key 错」的修法完全不同，
            用户需要看到具体原因才知道改哪一格。 */}
        {probe && (
          <div style={{
            marginTop: 12, padding: '10px 12px', borderRadius: 4,
            fontSize: 12.5, lineHeight: 1.85,
            background: probe.ok
              ? 'var(--semi-color-success-light-default)'
              : 'var(--semi-color-danger-light-default)',
            border: `1px solid ${probe.ok
              ? 'var(--semi-color-success-light-active)'
              : 'var(--semi-color-danger-light-active)'}`,
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <Tag size="small" color={probe.ok ? 'green' : 'red'}>
                {probe.ok ? '可用' : '不可用'}
              </Tag>
              <b>{probe.desc}</b>
            </div>
            {probe.url && (
              <div style={{ marginTop: 6, color: 'var(--semi-color-text-2)' }}>
                实际请求：<code className="drama-mono">{probe.url}</code>
                {probe.model ? <>　·　模型：<code className="drama-mono">{probe.model}</code></> : null}
              </div>
            )}
            {probe.ok && probe.reply && (
              <div style={{ marginTop: 4, color: 'var(--semi-color-text-2)' }}>
                模型回复：{probe.reply}
              </div>
            )}
            {probe.stage === 'channel' && (
              <div style={{ marginTop: 6 }}>
                这是<b>上游服务的风控</b>，不是剧本或 Key 写错 ——
                换端点也未必能绕开，最稳的做法是先开上面的<b>「空跑」</b>把流程走通。
              </div>
            )}
            {probe.detail && (
              <div style={{
                marginTop: 6, color: 'var(--semi-color-text-3)', fontSize: 11.5,
                whiteSpace: 'pre-wrap', wordBreak: 'break-all',
              }}>上游原文：{probe.detail}</div>
            )}
          </div>
        )}
      </SectionCard>

      <SectionCard
        title="Vision 一致性模型（P1-5）"
        hint="生成后抽检角色/场景一致性；可与文本模型共用中转，但模型需支持图像"
      >
        <FieldGrid>
          <Field
            label="Vision 接口地址"
            tip="留空则尝试复用上方 llm_base_url（仅当模型本身支持图像时）"
          >
            <Input
              value={String(settings.vision_base_url ?? '')}
              onChange={(v) => setSetting('vision_base_url', v)}
              placeholder="https://api.openai.com/v1"
            />
          </Field>
          <Field label="Vision 模型名" tip="例如 gpt-4o / qwen-vl / gemini-2.0-flash">
            <Input
              value={String(settings.vision_model ?? '')}
              onChange={(v) => setSetting('vision_model', v)}
              placeholder="gpt-4o-mini"
            />
          </Field>
          <Field label="Vision API Key" tip="留空可复用 llm_api_key">
            <Input
              mode="password"
              value={String(settings.vision_api_key ?? '')}
              onChange={(v) => setSetting('vision_api_key', v)}
              placeholder="sk-…"
            />
          </Field>
        </FieldGrid>
        <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 10, lineHeight: 1.8 }}>
          未配置时，分镜页「Vision 抽检」会给出清晰错误；可用「离线 mock」验证接线。
          不扣出图/视频厂商费用；只打 chat/completions 多模态。
        </Text>
        <SaveSettingsButton fields={LLM_FIELDS} hint="文本/Vision 模型配置已保存" />
      </SectionCard>

      <SectionCard title="说明" hint="这一页的设置只影响拆镜，不影响出图">
        <Text type="tertiary" size="small" style={{ lineHeight: 2 }}>
          · 拆镜提示词会额外要求模型输出**情绪强度（1~5）**与**关键人物**两列，
            它们存在旁挂的 <code className="drama-mono">shots_meta.json</code> 里，
            用于「分镜工作台 → 剧情体检」的情绪曲线。<br />
          · <b>分镜表 CSV 的列顺序不可改</b>（下游按位置取列），所以新字段一律走 meta，不加列。<br />
          · 旧分镜表没有这两列时，重跑一次区一即可自动补上，不会报错。
        </Text>
      </SectionCard>
    </div>
  );
}
