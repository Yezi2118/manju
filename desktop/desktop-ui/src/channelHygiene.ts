/** 通道卫生：官方可灵/即梦/Liblib 缺 Key 时提示并回落（不回显密钥）。 */
export type ImgChannel = 'cloud' | 'local' | 'direct' | 'remote' | 'doubao' | 'jimeng' | 'liblib' | 'qwen_image';

/** 出图通道短名：工作台下拉与设置页标签共用，避免再把 direct 误标成 ComfyUI。 */
export const IMG_CHANNEL_LABELS: Record<ImgChannel, string> = {
  cloud: 'ComfyUI 云端',
  local: '本地 Checkpoint',
  direct: '直连中转站',
  remote: '云服务器 ComfyUI',
  doubao: '豆包 Seedream',
  jimeng: '即梦官方',
  liblib: 'LiblibAI',
  qwen_image: 'Qwen-Image 2.1',
};

export const IMG_CHANNEL_ORDER: ImgChannel[] = [
  'cloud', 'local', 'direct', 'remote', 'doubao', 'jimeng', 'liblib', 'qwen_image',
];

export type VideoChannel = 'local' | 'remote' | 'doubao' | 'kling' | 'jimeng' | 'cloud' | 'vid_direct' | 'minimax_h3';

export type ChannelReady = {
  cloud: boolean;
  local: boolean;
  direct: boolean;
  remote: boolean;
  doubao: boolean;
  kling: boolean;
  jimeng: boolean;
  liblib: boolean;
  qwen_image: boolean;
  minimax_h3: boolean;
  qwen3_tts: boolean;
  music3: boolean;
};

export function buildChannelReady(settings: Record<string, unknown>): ChannelReady {
  return {
    cloud: !!String(settings.api_key ?? '').trim()
      || !!String(settings.api_token ?? '').trim(),
    local: !!String(settings.ckpt ?? '').trim(),
    direct: !!String(settings.img_api_base ?? '').trim()
      && !!String(settings.img_api_key ?? '').trim()
      && !!String(settings.img_api_model ?? '').trim(),
    remote: !!String(settings.comfy_url ?? '').trim(),
    doubao: !!String(settings.doubao_api_key ?? '').trim()
      || !!settings.doubao_dry_run || !!settings.mock,
    kling: !!String(settings.kling_api_key ?? '').trim()
      || (!!String(settings.kling_access_key ?? '').trim()
        && !!String(settings.kling_secret_key ?? '').trim())
      || !!settings.kling_dry_run || !!settings.mock,
    jimeng: (!!String(settings.jimeng_access_key ?? '').trim()
        && !!String(settings.jimeng_secret_key ?? '').trim())
      || !!settings.jimeng_dry_run || !!settings.mock,
    liblib: (!!String(settings.liblib_access_key ?? '').trim()
        && !!String(settings.liblib_secret_key ?? '').trim())
      || !!settings.liblib_dry_run || !!settings.mock,
    qwen_image: !!String(settings.qwen_img_api_key ?? '').trim()
      || !!String(settings.qwen_img_local_endpoint ?? '').trim()
      || !!settings.qwen_img_dry_run || !!settings.mock,
    minimax_h3: !!String(settings.minimax_api_key ?? '').trim()
      || !!String(settings.minimax_h3_local_endpoint ?? '').trim()
      || !!settings.minimax_h3_dry_run || !!settings.mock,
    qwen3_tts: !!String(settings.qwen_tts_api_key ?? '').trim()
      || !!String(settings.qwen_img_api_key ?? '').trim()
      || !!String(settings.qwen_tts_local_endpoint ?? '').trim()
      || !!settings.qwen_tts_dry_run || !!settings.mock,
    music3: !!String(settings.minimax_music_local_endpoint ?? '').trim()
      || !!String(settings.minimax_music_api_key ?? '').trim()
      || !!String(settings.minimax_api_key ?? '').trim()
      || !!settings.minimax_music_dry_run || !!settings.mock,
  };
}

/** 出图缺官方 Key 时的回落：优先 direct，否则 local（Comfy）。 */
export function preferImgFallback(ready: ChannelReady): 'direct' | 'local' {
  return ready.direct ? 'direct' : 'local';
}

/** 出视频缺官方 Key 时的回落：本地 Comfy Wan/LTX。 */
export function preferVidFallback(): 'local' {
  return 'local';
}

export function msgImgNeedsKey(ch: 'jimeng' | 'liblib', fb: 'direct' | 'local'): string {
  const name = ch === 'jimeng' ? '即梦官方' : 'LiblibAI';
  const fbLabel = fb === 'direct' ? '直连中转站' : '本地 Checkpoint';
  return `${name}未填 AccessKey/SecretKey，已回落到${fbLabel}。请到设置填写后再选（不会回显密钥）。`;
}

export function msgVidNeedsKey(ch: 'kling' | 'jimeng'): string {
  const name = ch === 'kling' ? '可灵官方' : '即梦官方';
  return `${name}未填 AccessKey/SecretKey（可灵亦可填 API Key），已回落到本地 Wan/LTX。请到设置填写后再选（不会回显密钥）。`;
}

/**
 * 尝试选用出图通道；缺 Key 的官方通道 → 回落 + 文案。
 * 返回实际应写入的通道与可选 warn。
 */
export function resolveImgChannelSelect(
  next: string,
  ready: ChannelReady,
): { channel: ImgChannel; warn?: string } {
  const ch = String(next || '') as ImgChannel;
  if (ch === 'jimeng' && !ready.jimeng) {
    const fb = preferImgFallback(ready);
    return { channel: fb, warn: msgImgNeedsKey('jimeng', fb) };
  }
  if (ch === 'liblib' && !ready.liblib) {
    const fb = preferImgFallback(ready);
    return { channel: fb, warn: msgImgNeedsKey('liblib', fb) };
  }
  return { channel: ch };
}

export function resolveVidChannelSelect(
  next: string,
  ready: ChannelReady,
): { channel: VideoChannel; warn?: string; videoLocal?: boolean; vidDirectEnable?: boolean } {
  const ch = String(next || '') as VideoChannel;
  if (ch === 'kling' && !ready.kling) {
    return { channel: preferVidFallback(), warn: msgVidNeedsKey('kling'), videoLocal: true };
  }
  if (ch === 'jimeng' && !ready.jimeng) {
    return { channel: preferVidFallback(), warn: msgVidNeedsKey('jimeng'), videoLocal: true };
  }
  const videoLocal = ch === 'local' || ch === 'remote'
    ? true
    : (ch === 'cloud' || ch === 'kling' || ch === 'jimeng' || ch === 'doubao' || ch === 'vid_direct' || ch === 'minimax_h3')
      ? false
      : undefined;
  const vidDirectEnable = ch === 'vid_direct' ? true : undefined;
  return { channel: ch, videoLocal, vidDirectEnable };
}

/** 选项标签：缺 Key 时标注不可用原因（不禁用，选中会回落+toast）。 */
export function vidOptionLabel(k: VideoChannel, label: string, ready: ChannelReady): string {
  if (k === 'kling' && !ready.kling) return `${label}（未填 Key·选中将回落本地）`;
  if (k === 'jimeng' && !ready.jimeng) return `${label}（未填 Key·选中将回落本地）`;
  if (k === 'doubao' && !ready.doubao) return `${label}（未填 Key）`;
  if (k === 'minimax_h3' && !ready.minimax_h3) return `${label}（未填 Key / 本地地址）`;
  return label;
}

export type EngineBadge = { ok: boolean; label: string; title: string };

/** Official direct channels must not show Comfy "disconnected". */
export function resolveEngineBadge(input: {
  channel: string;
  channelsReady?: Partial<ChannelReady> | Record<string, boolean> | null;
  comfyOk?: boolean;
  comfyDesc?: string;
}): EngineBadge {
  const ch = String(input.channel || '').trim();
  const ready = (input.channelsReady || {}) as Record<string, boolean>;
  const official: Record<string, string> = {
    direct: IMG_CHANNEL_LABELS.direct,
    doubao: '豆包 Seedream 官方直连',
    jimeng: '即梦官方直连',
    liblib: 'LiblibAI 直连',
    qwen_image: 'Qwen-Image 2.1',
    minimax_h3: 'MiniMax H3',
  };
  if (ch in official) {
    const ok = !!ready[ch];
    const name = official[ch];
    return {
      ok,
      label: ok ? '已就绪' : '未配置',
      title: ok
        ? (name + '已配置，出图不依赖 ComfyUI 连接')
        : (ch === 'direct'
          ? (name + '未配置完整（请到系统设置 → 模型配置填写模型名；不会改走 Comfy）')
          : (name + '密钥未就绪（与 ComfyUI「未连接」无关，不会因徽章改走 Comfy）')),
    };
  }
  return {
    ok: !!input.comfyOk,
    label: input.comfyOk ? '已就绪' : '未连接',
    title: input.comfyDesc || '出图引擎（写入 settings.img_channel）',
  };
}

/** 用户选了直连中转站但模型名/地址/Key 未齐。 */
export function isDirectImgIncomplete(settings?: Record<string, unknown> | null): boolean {
  const ch = String(settings?.img_channel ?? '').trim();
  if (ch !== 'direct') return false;
  return !buildChannelReady(settings || {}).direct;
}

export const DIRECT_IMG_INCOMPLETE_HINT =
  '直连中转站还缺模型名（地址和 Key 已填也不算就绪）。请到系统设置 → 模型配置，在「生图 · OpenAI 兼容接口」补上模型名并保存；不会改走已关机的 Comfy。';
