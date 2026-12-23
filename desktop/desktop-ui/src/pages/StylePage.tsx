/* ══════════════════════════════════════════════════════════════════
   画面风格 = 漫剧视觉风格（A档风格包 + 画风串）
   · 与「题材」严格分开：题材在「剧本与设定」，只影响拆镜文案气质
   · 风格包装 ckpt / LoRA / i2v；画风预设/画风串进提示词后缀
   ══════════════════════════════════════════════════════════════════ */
import { Banner, Button, Select, Tag, TextArea, Typography } from '@douyinfe/semi-ui';
import { IconRefresh } from '@douyinfe/semi-icons';
import { useApp } from '../store/AppContext';
import { Field, FieldGrid, SectionCard } from '../components/Field';

const { Text } = Typography;

export function StylePage() {
  const { boot, settings, setSetting, say } = useApp();
  const styles = boot?.presets?.styles || [];
  const styleMap = boot?.style_map || {};
  const packs = (boot?.presets?.style_packs || boot?.style_packs || []) as string[];
  const packDetail = (boot?.presets?.style_pack_detail || (boot as { style_pack_detail?: Record<string, unknown> } | null)?.style_pack_detail || {}) as Record<string, {
    trigger?: string;
    visual_tags?: string[]; genre_hints?: string[];
    lora?: string;
    loras?: { name?: string; strength?: number; trigger?: string }[];
    ckpt?: string;
    style_preset_ui?: string;
  }>;

  const pack = String(settings.style_pack ?? '');
  const preset = String(settings.style_preset ?? '');
  const styleStr = String(settings.style ?? '');
  const mapped = styleMap[preset];
  const diverged = !!mapped && !!styleStr && styleStr !== mapped;
  const detail = pack ? packDetail[pack] : undefined;
  const hints = (detail?.visual_tags || detail?.genre_hints || []).filter(Boolean);

  const applyPack = (name: string) => {
    setSetting('style_pack', name);
    const d = packDetail[name];
    if (!d) return;
    const packLoras = Array.isArray(d.loras) ? d.loras : [];
    const loraName = d.lora || packLoras[0]?.name || '';
    if (d.ckpt) setSetting('ckpt', d.ckpt);
    if (loraName) setSetting('style_lora', loraName);
    if (packLoras.length) {
      setSetting('style_loras', packLoras.map((x) => ({
        name: String(x?.name || ''),
        strength: Number(x?.strength ?? 0.7),
        trigger: String(x?.trigger || ''),
      })));
    }
    const trig = String(d.trigger || '').trim();
    if (trig) setSetting('style', trig);
    // 画风预设跟着风格包自动跳转（与后端 apply_pack_to_params 一致）
    const presetUi = String(d.style_preset_ui || '').trim();
    if (presetUi) setSetting('style_preset', presetUi);
    say(`已切换画面风格包「${name}」（已同步 ckpt / 画风预设）`, 'ok', 4000);
  };

  const applyPreset = (name: string) => {
    setSetting('style_preset', name);
    if (styleMap[name]) setSetting('style', styleMap[name]);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <Banner
        type="info"
        closeIcon={null}
        description="画面风格 = 漫剧怎么画（风格包 / 画风串）。题材 = 故事类型（都市/古言…），在「剧本与设定」。二者不要混选。"
      />

      <SectionCard
        title="漫剧风格包（主路径）"
        hint={`${packs.length} 个 A 档视觉包 · 切换同步 ckpt / LoRA`}
      >
        <Field
          label={<>画面风格包 <Tag size="small" color="violet">{packs.length}</Tag></>}
          tip="纯视觉画风包（赛璐璐/厚涂/水墨…）。与「题材」无关；题材请到剧本与设定。"
        >
          <Select
            value={pack || undefined}
            onChange={(v) => applyPack(String(v ?? ''))}
            placeholder="选择漫剧画面风格包"
            style={{ width: '100%' }}
            filter
            showClear
            optionList={packs.map((s) => ({ label: s, value: s }))}
          />
        </Field>
        {pack && (
          <div style={{
            marginTop: 10, padding: '8px 10px', borderRadius: 4, fontSize: 12,
            background: 'var(--semi-color-fill-0)', lineHeight: 1.7,
            color: 'var(--semi-color-text-2)',
          }}>
            {detail?.ckpt ? <div>ckpt：<code className="drama-mono">{detail.ckpt}</code></div> : null}
            {detail?.trigger || (detail?.loras || []).some((x) => x?.trigger) ? (
              <div>
                trigger：
                <code className="drama-mono">
                  {String(detail?.trigger || (detail?.loras || []).map((x) => x?.trigger).filter(Boolean).join(', '))}
                </code>
              </div>
            ) : null}
            {hints.length ? (
              <div>
                视觉标签：{hints.join('、')}
              </div>
            ) : null}
            {(detail as { note?: string })?.note ? (
              <div>说明：{(detail as { note?: string }).note}</div>
            ) : null}
          </div>
        )}
      </SectionCard>

      <SectionCard
        title="画风串（进阶）"
        hint={`${styles.length} 种文本预设 · 选中即写入提示词风格段`}
        actions={(
          <Button
            size="small" icon={<IconRefresh />} theme="borderless" type="tertiary"
            disabled={!mapped}
            onClick={() => { setSetting('style', mapped); say('已把画风串恢复成预设原文', 'ok', 3000); }}
          >用预设覆盖画风串</Button>
        )}
      >
        <FieldGrid>
          <Field
            label={<>画风预设 <Tag size="small" color="blue">{styles.length} 种</Tag></>}
            tip={diverged
              ? '画风串已被手动修改，与所选预设不一致 —— 实际生效的是下面的画风串。'
              : '文本层风格描述；与上方风格包互补，不是题材。'}
          >
            <Select
              value={preset || undefined}
              onChange={(v) => applyPreset(String(v))}
              placeholder="选择画风预设"
              style={{ width: '100%' }}
              filter
              optionList={styles.map((s) => ({ label: s, value: s }))}
            />
          </Field>
        </FieldGrid>

        {diverged && (
          <div style={{
            marginTop: 10, padding: '6px 10px', borderRadius: 4, fontSize: 12,
            background: 'var(--semi-color-warning-light-default)',
            color: 'var(--semi-color-text-1)',
          }}>
            预设「{preset}」的原文是：<code className="drama-mono">{mapped}</code>
          </div>
        )}

        <div style={{ marginTop: 16 }}>
          <Field
            label="画风串（进阶，可手改）"
            tip="真正进提示词的风格描述。可加光影、材质、镜头语言；不要把「都市逆袭」这类题材写在这里。"
          >
            <TextArea
              value={styleStr}
              onChange={(v) => setSetting('style', v)}
              autosize={{ minRows: 5, maxRows: 14 }}
              placeholder="chinese comic style, thick paint rendering, ..."
            />
          </Field>
        </div>
        <Text type="tertiary" size="small" style={{ marginTop: 8, display: 'block' }}>
          生图通道里的「A档风格包」与本页同源（style_pack）。改一处即可。
        </Text>
      </SectionCard>
    </div>
  );
}
