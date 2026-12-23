/* ══════════════════════════════════════════════════════════════════
   「图生视频设置」—— 开始原创 / 分镜台顶栏「图生视频设置」弹窗。
   视频引擎：Runway / 可灵 / Luma / Sora / Veo / Grok / ComfyUI。
   持久化：可灵/即梦 → 后端 video_channel=kling|jimeng（真通道）；其余仍 video_engine / localStorage。
   通道卫生：官方通道缺 Key 时 toast 并回落 ComfyUI/local，不静默卡死；不回显密钥。
   不写仙宫云 / secrets / 工作流 JSON；不改动后端 i2v_engine（wan/ltx）。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Button, Modal, Select, Typography } from '@douyinfe/semi-ui';
import { useApp } from '../store/AppContext';
import { buildChannelReady, msgVidNeedsKey } from '../channelHygiene';
import { dispatchOpenSettings } from '../hotkeys';

const { Text } = Typography;

const SETTINGS_KEY = 'video_engine';
const LS_KEY = 'drama.video_engine';

export const VIDEO_ENGINE_OPTIONS = [
  { value: 'runway', label: 'Runway' },
  { value: 'kling', label: '可灵' },
  { value: 'jimeng', label: '即梦' },
  { value: 'luma', label: 'Luma' },
  { value: 'sora', label: 'Sora' },
  { value: 'veo', label: 'Veo' },
  { value: 'grok', label: 'Grok' },
  { value: 'comfyui', label: 'ComfyUI' },
] as const;

export type VideoEngineValue = (typeof VIDEO_ENGINE_OPTIONS)[number]['value'] | '';

function settingsHasKey(settings: Record<string, unknown>, key: string): boolean {
  return Object.prototype.hasOwnProperty.call(settings, key);
}

function readLocal(): string {
  try {
    return String(localStorage.getItem(LS_KEY) || '');
  } catch {
    return '';
  }
}

function writeLocal(v: string): void {
  try {
    if (!v) localStorage.removeItem(LS_KEY);
    else localStorage.setItem(LS_KEY, v);
  } catch { /* ignore */ }
}

function normalizeEngine(raw: unknown): VideoEngineValue {
  const s = String(raw ?? '').trim().toLowerCase();
  if (!s) return '';
  const hit = VIDEO_ENGINE_OPTIONS.find((o) => o.value === s || o.label.toLowerCase() === s);
  return (hit?.value || '') as VideoEngineValue;
}

export function readVideoEngine(settings: Record<string, unknown>): VideoEngineValue {
  const ready = buildChannelReady(settings);
  // 后端已选可灵/即梦官方通道时，弹窗与之对齐；缺 Key 则不当作已选（通道卫生）
  const vc = String(settings.video_channel || '').trim().toLowerCase();
  if (vc === 'kling' && ready.kling) return 'kling';
  if (vc === 'jimeng' && ready.jimeng) return 'jimeng';
  if (settingsHasKey(settings, SETTINGS_KEY)) {
    return normalizeEngine(settings[SETTINGS_KEY]);
  }
  return normalizeEngine(readLocal());
}

export function Img2VidSettingsModal({
  visible,
  onClose,
}: {
  visible: boolean;
  onClose: () => void;
}) {
  const { settings, setSetting, say } = useApp();
  const ready = useMemo(
    () => buildChannelReady(settings as Record<string, unknown>),
    [settings],
  );
  const useSettings = useMemo(
    () => settingsHasKey(settings as Record<string, unknown>, SETTINGS_KEY),
    [settings],
  );
  const [engine, setEngine] = useState<VideoEngineValue>('');

  useEffect(() => {
    if (!visible) return;
    setEngine(readVideoEngine(settings as Record<string, unknown>));
  }, [visible, settings]);

  const persist = useCallback((next: VideoEngineValue) => {
    if (next === 'kling' && !ready.kling) {
      say(msgVidNeedsKey('kling'), 'warn', 8000);
      setEngine('comfyui');
      setSetting('video_channel', 'local');
      setSetting('video_local', true);
      if (useSettings) setSetting(SETTINGS_KEY, 'comfyui');
      else writeLocal('comfyui');
      return;
    }
    if (next === 'jimeng' && !ready.jimeng) {
      say(msgVidNeedsKey('jimeng'), 'warn', 8000);
      setEngine('comfyui');
      setSetting('video_channel', 'local');
      setSetting('video_local', true);
      if (useSettings) setSetting(SETTINGS_KEY, 'comfyui');
      else writeLocal('comfyui');
      return;
    }
    setEngine(next);
    if (next === 'kling' || next === 'jimeng') {
      setSetting('video_channel', next);
      setSetting('video_local', false);
      if (useSettings) setSetting(SETTINGS_KEY, next);
      else writeLocal(next);
      return;
    }
    const cur = String(settings.video_channel || '').trim().toLowerCase();
    if (cur === 'kling' || cur === 'jimeng') {
      // 离开官方通道：落到本地 Comfy，避免空串仍被其它逻辑误判
      setSetting('video_channel', 'local');
      setSetting('video_local', true);
    }
    if (useSettings) {
      setSetting(SETTINGS_KEY, next);
    } else {
      writeLocal(next);
    }
  }, [useSettings, setSetting, settings.video_channel, ready.kling, ready.jimeng, say]);

  const optionList = useMemo(() => VIDEO_ENGINE_OPTIONS.map((o) => {
    let label: string = o.label;
    if (o.value === 'kling' && !ready.kling) label = '可灵（未填 Key·选中将回落 ComfyUI）';
    if (o.value === 'jimeng' && !ready.jimeng) label = '即梦（未填 Key·选中将回落 ComfyUI）';
    return { value: o.value, label };
  }), [ready.kling, ready.jimeng]);

  return (
    <Modal
      title={'图生视频设置'}
      visible={visible}
      onCancel={onClose}
      footer={null}
      width={420}
      centered
      className="drama-i2v-settings-modal"
      maskClosable
    >
      <div className="drama-i2v-settings">
        <div className="drama-i2v-settings-row">
          <span className="drama-i2v-settings-label">{'视频引擎'}</span>
          <Select
            placeholder={'请选择'}
            value={engine || undefined}
            optionList={optionList}
            style={{ width: '100%' }}
            onChange={(v) => persist(normalizeEngine(v))}
            showClear
          />
        </div>
        {engine === 'kling' ? (
          <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 10 }}>
            已写入后端 video_channel=kling。通道 / 模型 / Key 请到系统设置 → 模型配置 → 生视频 填写（密码框，不回显）。
          </Text>
        ) : null}
        {engine === 'jimeng' ? (
          <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 10 }}>
            已写入后端 video_channel=jimeng。通道 / 模型 / Key 请到系统设置 → 模型配置 → 生视频 填写；默认视频 req_key=jimeng_ti2v_v30_pro（可改）。
          </Text>
        ) : null}
        {(!ready.kling || !ready.jimeng) ? (
          <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 10 }}>
            通道卫生：官方可灵/即梦未填 Key 时不可实跑；选中会提示并回落到 ComfyUI/本地，不会静默失败。
          </Text>
        ) : null}
        <div style={{ marginTop: 14 }}>
          <Button
            theme="light"
            type="primary"
            onClick={() => {
              onClose();
              dispatchOpenSettings({ tab: 'models', section: 'vid' });
            }}
          >打开模型配置 · 生视频</Button>
        </div>
      </div>
    </Modal>
  );
}
