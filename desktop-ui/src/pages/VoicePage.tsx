/* ══════════════════════════════════════════════════════════════════
   配音制作
   · 配音后端 / 音色
   · 配音云端接口（预留 · 不填走 edge-tts / SAPI，行为与以前逐字节一致）
   · 从原「输出与配音」页拆出；输出根目录 / 成片尺寸仍在「输出设定」
   ══════════════════════════════════════════════════════════════════ */
import { Input, Select, Tag, Typography, Button } from '@douyinfe/semi-ui';
import { useApp } from '../store/AppContext';
import { Field, FieldGrid, SectionCard } from '../components/Field';
import { requestPage } from '../layout/pages';
import { dispatchOpenSettings } from '../hotkeys';

const { Text } = Typography;

export function VoicePage() {
  const { boot, settings, setSetting } = useApp();
  const P = boot?.presets;
  const ttsReady = !!String(settings.tts_api_base ?? '').trim()
    && !!String(settings.tts_api_key ?? '').trim();

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <SectionCard
        title="配音"
        hint="成片每镜时长 = 该镜配音音频长度"
        actions={ttsReady ? <Tag color="green">云端配音已启用</Tag> : <Tag color="grey">离线配音</Tag>}
      >
        <FieldGrid>
          <Field label="配音后端" tip="「自动」会按环境挑可用的后端">
            <Select
              value={String(settings.voice_backend ?? '') || undefined}
              onChange={(v) => setSetting('voice_backend', v)}
              style={{ width: '100%' }}
              placeholder="自动"
              optionList={(P?.voice_backends || []).map((g) => ({ label: g, value: g }))}
            />
          </Field>
          <Field
            label="音色"
            tip="不同后端的音色命名不同。留空用后端默认音色"
          >
            <Select
              value={String(settings.voice ?? '') || undefined}
              onChange={(v) => setSetting('voice', v)}
              style={{ width: '100%' }}
              placeholder="选择音色"
              filter
              showClear
              optionList={(P?.voices || []).map((g) => ({ label: g, value: g }))}
            />
          </Field>
        </FieldGrid>

        {/* 配音云端接口（预留） */}
        <div style={{
          marginTop: 16, paddingTop: 14, borderTop: '1px solid var(--semi-color-border)',
        }}>
          <Text strong size="small">配音云端接口（预留）</Text>
          <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 4 }}>
            走 OpenAI 兼容的 <code className="drama-mono">POST /audio/speech</code>。
            <b>填了地址与 Key 才启用</b>；不填则完全走 edge-tts（联网免费）/ 系统 SAPI（离线），行为与以前一致。
          </Text>
          <div style={{ marginTop: 12 }}>
            <FieldGrid>
              <Field label="接口地址 (base_url)">
                <Input
                  value={String(settings.tts_api_base ?? '')}
                  onChange={(v) => setSetting('tts_api_base', v)}
                  placeholder="https://api.openai.com/v1"
                />
              </Field>
              <Field label="API Key" tip="留空 = 不启用云端配音">
                <Input
                  mode="password"
                  value={String(settings.tts_api_key ?? '')}
                  onChange={(v) => setSetting('tts_api_key', v)}
                  placeholder="留空 = 不启用"
                />
              </Field>
              <Field label="模型名">
                <Input
                  value={String(settings.tts_model ?? '')}
                  onChange={(v) => setSetting('tts_model', v)}
                  placeholder="tts-1"
                />
              </Field>
              <Field label="音色">
                <Input
                  value={String(settings.tts_voice ?? '')}
                  onChange={(v) => setSetting('tts_voice', v)}
                  placeholder="alloy"
                />
              </Field>
            </FieldGrid>
          </div>
        </div>
      </SectionCard>

      <SectionCard title="节奏提醒" hint="控制成片总时长的唯一有效手段">
        <Text type="tertiary" size="small" style={{ lineHeight: 2 }}>
          · 成片里 <b>每镜时长 = 该镜配音音频长度</b>（有配音时 CSV 的「时长」列被忽略）。<br />
          · 所以想压总时长，唯一有效的手段是 <b>压台词字数</b>。<br />
          · 后端会按「60 秒 ÷ 镜数」自动推出每镜台词上限：
          20 镜 ≈ 10 字 / 25 镜 ≈ 8 字 / 30 镜 ≈ 6 字（语速 {boot?.cps ?? 4.5} 字/秒）。<br />
          · 输出根目录 / 成片尺寸在「输出设定」页；生成与合成彻底解耦，点「合成成片」只拼接现有产物。
        </Text>
        <div style={{ marginTop: 10 }}>
          <Button size="small" onClick={() => dispatchOpenSettings({ tab: 'output' })}>去输出设定</Button>
        </div>
      </SectionCard>
    </div>
  );
}
