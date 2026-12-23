/* ══════════════════════════════════════════════════════════════════
   精品资源 —— 优秀精品 LoRA 模型目录（非风格包管理）
   · 本页只展示 curated LoRA：名称 / 预览 / 标签 / 强度建议 / 下载或套用为风格 LoRA
   · A 档风格包（ckpt + i2v + 多 LoRA 组合）仍在「生图生视频 → A档风格包」；
     后端 stylepacks / bootstrap 不改、不删
   · 若 bootstrap/presets 尚未下发 curated_loras，展示骨架空态，不回退成托管风格包 UI
   ══════════════════════════════════════════════════════════════════ */
import { useMemo, useCallback } from 'react';
import { Button, Tag, Typography, Empty } from '@douyinfe/semi-ui';
import { IconTick, IconExternalOpen, IconFolder } from '@douyinfe/semi-icons';
import { useApp } from '../store/AppContext';
import { SectionCard } from '../components/Field';
import { requestPage } from '../layout/pages';
import { dispatchOpenSettings } from '../hotkeys';
import { SaveSettingsButton } from '../components/SaveSettingsButton';

const { Text } = Typography;

/** 精品 LoRA 条目（与风格包解耦；后端可后续下发同结构） */
export type CuratedLora = {
  id: string;
  name: string;
  file?: string;
  /** 建议强度，写入 style_lora_strength */
  strength_hint?: number;
  tags?: string[];
  trigger?: string;
  preview?: string;
  /** 外链下载（LibLib / Civitai 等）；空则仅本机套用 */
  download_url?: string;
  note?: string;
};

/** 套用为媒体设定中的风格 LoRA（不改 style_pack / ckpt / i2v） */
const LORA_APPLY_FIELDS = Object.freeze([
  'style_lora', 'style_lora_strength', 'style_loras',
]);

/**
 * 前端骨架目录：后端尚未下发 curated_loras 时使用。
 * 有意留空 —— 精品资源 ≠ 风格包列表；勿把 style_pack_detail 塞回本页。
 */
const SKELETON_CURATED: CuratedLora[] = [];

function normalizeCurated(raw: unknown): CuratedLora[] {
  if (!Array.isArray(raw)) return [];
  const out: CuratedLora[] = [];
  for (const item of raw) {
    if (!item || typeof item !== 'object') continue;
    const o = item as Record<string, unknown>;
    const name = String(o.name || o.file || '').trim();
    if (!name) continue;
    const id = String(o.id || o.file || name).trim();
    out.push({
      id,
      name,
      file: o.file != null ? String(o.file) : name,
      strength_hint: o.strength_hint != null ? Number(o.strength_hint)
        : o.strength != null ? Number(o.strength) : undefined,
      tags: Array.isArray(o.tags) ? o.tags.map((t) => String(t)) : undefined,
      trigger: o.trigger != null ? String(o.trigger) : undefined,
      preview: o.preview != null ? String(o.preview) : undefined,
      download_url: o.download_url != null ? String(o.download_url)
        : o.url != null ? String(o.url) : undefined,
      note: o.note != null ? String(o.note) : undefined,
    });
  }
  return out;
}

export function ResourcesPage() {
  const { boot, settings, setSetting, say } = useApp();
  const P = boot?.presets;

  const curated = useMemo(() => {
    const fromP = normalizeCurated((P as { curated_loras?: unknown } | undefined)?.curated_loras);
    const fromBoot = normalizeCurated((boot as { curated_loras?: unknown } | null)?.curated_loras);
    if (fromP.length) return fromP;
    if (fromBoot.length) return fromBoot;
    return SKELETON_CURATED;
  }, [P, boot]);

  const activeLora = String(settings.style_lora ?? '');

  const applyAsLora = useCallback((item: CuratedLora, goMedia = false) => {
    const file = String(item.file || item.name).trim();
    if (!file) {
      say('该条目缺少 LoRA 文件名，无法套用', 'warn', 4000);
      return;
    }
    const st = item.strength_hint != null && !Number.isNaN(Number(item.strength_hint))
      ? Number(item.strength_hint)
      : 0.7;
    const trigger = String(item.trigger || '').trim();

    setSetting('style_lora', file);
    setSetting('style_lora_strength', st);
    setSetting('style_loras', [{
      name: file,
      strength: st,
      trigger,
    }]);

    say(`已将精品 LoRA「${item.name}」套用到媒体设定（强度 ${st}，自动保存）`, 'ok', 4000);
    if (goMedia) dispatchOpenSettings({ tab: 'media' });
  }, [setSetting, say]);

  return (
    <div className="drama-resources" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <SectionCard
        title="优秀精品 LoRA"
        hint={curated.length
          ? `${curated.length} 个 · 精品模型目录（非风格包）`
          : '目录骨架已就绪 · 等待 curated_loras 下发'}
      >
        <Text type="tertiary" size="small" style={{ display: 'block', marginBottom: 10, lineHeight: 1.7 }}>
          精品资源 = 经过筛选的优秀 LoRA 模型（名称 / 预览 / 标签 / 强度建议）。
          「套用为风格 LoRA」只写入媒体设定中的风格 LoRA 字段，不会切换整套 A 档风格包，也不会改工作流 JSON。
        </Text>

        <div className="drama-resources-note">
          A 档风格包（ckpt + i2v + 组合 LoRA）请到
          {' '}
          <Button size="small" theme="borderless" type="tertiary" onClick={() => dispatchOpenSettings({ tab: 'media' })}>
            生图生视频 · A档风格包
          </Button>
          {' '}或侧栏
          {' '}
          <Button size="small" theme="borderless" type="tertiary" onClick={() => requestPage('style')}>
            画面风格
          </Button>
          ；本页不托管风格包。
        </div>

        {!curated.length ? (
          <EmptyCurated />
        ) : (
          <div className="drama-resources-grid">
            {curated.map((item) => {
              const file = String(item.file || item.name);
              const isActive = activeLora === file || activeLora === item.name;
              const tags = item.tags || [];
              return (
                <div
                  key={item.id}
                  className={`drama-resources-card${isActive ? ' is-active' : ''}`}
                >
                  <div className="drama-resources-card-head">
                    {item.preview ? (
                      <div className="drama-resources-preview">
                        <img src={item.preview} alt="" loading="lazy" />
                      </div>
                    ) : (
                      <div className="drama-resources-preview is-placeholder" aria-hidden>
                        <IconFolder size="large" />
                      </div>
                    )}
                    <div className="drama-resources-card-title">
                      <b>{item.name}</b>
                      {isActive ? <Tag size="small" color="green">当前</Tag> : null}
                    </div>
                    <div className="drama-resources-card-meta">
                      <div>文件　<code className="drama-mono">{file}</code></div>
                      {item.strength_hint != null ? (
                        <div>建议强度　{String(item.strength_hint)}</div>
                      ) : (
                        <div style={{ opacity: 0.65 }}>建议强度　0.7（默认）</div>
                      )}
                      {tags.length ? (
                        <div className="drama-resources-hints">
                          {tags.map((h) => <Tag key={h} size="small" color="grey">{h}</Tag>)}
                        </div>
                      ) : null}
                    </div>
                  </div>

                  <div className="drama-resources-card-body">
                    {item.trigger ? (
                      <div>
                        <b>Trigger</b>　<code className="drama-mono">{item.trigger}</code>
                      </div>
                    ) : null}
                    {item.note ? <div>{item.note}</div> : null}
                  </div>

                  <div className="drama-resources-card-actions">
                    <Button
                      theme={isActive ? 'light' : 'solid'}
                      type="primary"
                      icon={<IconTick />}
                      onClick={() => applyAsLora(item, false)}
                    >
                      套用为风格 LoRA
                    </Button>
                    <Button
                      theme="borderless"
                      type="tertiary"
                      onClick={() => applyAsLora(item, true)}
                    >
                      套用并打开生图生视频
                    </Button>
                    {item.download_url ? (
                      <Button
                        theme="borderless"
                        type="tertiary"
                        icon={<IconExternalOpen />}
                        onClick={() => window.open(item.download_url, '_blank', 'noopener,noreferrer')}
                      >
                        下载 / 外链
                      </Button>
                    ) : (
                      <Button
                        theme="borderless"
                        type="tertiary"
                        disabled
                        title="暂无下载链；可到实用工具 · SD模型下载"
                      >
                        下载（待接入）
                      </Button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        <SaveSettingsButton
          fields={LORA_APPLY_FIELDS}
          hint="风格 LoRA 相关设定已保存"
        />
      </SectionCard>
    </div>
  );
}

function EmptyCurated() {
  return (
    <div className="drama-resources-empty">
      <Empty
        image={<IconFolder size="extra-large" style={{ color: 'var(--semi-color-text-2)' }} />}
        title="精品 LoRA 目录为空"
        description={(
          <div style={{ lineHeight: 1.7, maxWidth: 420, margin: '0 auto' }}>
            后端尚未下发 <code className="drama-mono">curated_loras</code>。
            本页为优秀精品 LoRA 的骨架列表，不再展示「托管风格包」。
            组合式风格包请继续使用「生图生视频 → A档风格包」。
          </div>
        )}
      />
      <div className="drama-resources-skeleton" aria-hidden>
        {[0, 1, 2].map((i) => (
          <div key={i} className="drama-resources-card is-skeleton">
            <div className="drama-resources-preview is-placeholder" />
            <div className="drama-resources-skel-line w60" />
            <div className="drama-resources-skel-line w80" />
            <div className="drama-resources-skel-line w40" />
          </div>
        ))}
      </div>
    </div>
  );
}
