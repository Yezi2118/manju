import { describe, it, expect } from 'vitest';
import {
  buildChannelReady,
  resolveImgChannelSelect,
  resolveVidChannelSelect,
  msgImgNeedsKey,
  resolveEngineBadge,
  IMG_CHANNEL_LABELS,
  IMG_CHANNEL_ORDER,
  isDirectImgIncomplete,
  DIRECT_IMG_INCOMPLETE_HINT,
} from './channelHygiene';

describe('channelHygiene official vendors', () => {
  it('jimeng requires AK+SK; missing falls back without leaking secrets', () => {
    const ready = buildChannelReady({
      jimeng_access_key: '',
      jimeng_secret_key: '',
      img_api_base: 'https://x',
      img_api_key: 'k',
      img_api_model: 'm',
    });
    expect(ready.jimeng).toBe(false);
    const r = resolveImgChannelSelect('jimeng', ready);
    expect(r.channel).toBe('direct');
    expect(r.warn).toContain('即梦官方');
    expect(r.warn).toContain('AccessKey/SecretKey');
    expect(r.warn).not.toMatch(/sk-|AKLT/i);
  });

  it('jimeng ready when AK+SK present', () => {
    const ready = buildChannelReady({
      jimeng_access_key: 'ak',
      jimeng_secret_key: 'sk',
    });
    expect(ready.jimeng).toBe(true);
    expect(resolveImgChannelSelect('jimeng', ready).channel).toBe('jimeng');
  });

  it('kling missing key falls back to local', () => {
    const ready = buildChannelReady({});
    const r = resolveVidChannelSelect('kling', ready);
    expect(r.channel).toBe('local');
    expect(r.videoLocal).toBe(true);
    expect(r.warn).toContain('可灵官方');
  });

  it('liblib missing key falls back', () => {
    const ready = buildChannelReady({ ckpt: 'a.safetensors' });
    const r = resolveImgChannelSelect('liblib', ready);
    expect(r.channel).toBe('local');
    expect(msgImgNeedsKey('liblib', 'local')).toContain('LiblibAI');
  });
});

describe('resolveEngineBadge official vs Comfy', () => {
  it('doubao stays ready when Comfy is disconnected but doubao key is ready', () => {
    const b = resolveEngineBadge({
      channel: 'doubao',
      channelsReady: { doubao: true, local: true },
      comfyOk: false,
      comfyDesc: 'Comfy ping failed',
    });
    expect(b.ok).toBe(true);
    expect(b.label).toBe('已就绪');
    expect(b.title).toContain('豆包');
    expect(b.title).not.toMatch(/sk-|AKLT|api-key/i);
    expect(b.label).not.toBe('未连接');
  });

  it('doubao shows not-configured when key missing, still not Comfy disconnected', () => {
    const b = resolveEngineBadge({
      channel: 'doubao',
      channelsReady: { doubao: false },
      comfyOk: false,
    });
    expect(b.ok).toBe(false);
    expect(b.label).toBe('未配置');
    expect(b.label).not.toBe('未连接');
  });


  it('direct stays ready when Comfy is disconnected but relay config is ready', () => {
    const b = resolveEngineBadge({
      channel: 'direct',
      channelsReady: { direct: true, local: true },
      comfyOk: false,
      comfyDesc: 'Comfy ping failed',
    });
    expect(b.ok).toBe(true);
    expect(b.label).toBe('已就绪');
    expect(b.title).toContain(IMG_CHANNEL_LABELS.direct);
    expect(b.label).not.toBe('未连接');
  });

  it('direct shows not-configured when model/key missing, still not Comfy disconnected', () => {
    const b = resolveEngineBadge({
      channel: 'direct',
      channelsReady: { direct: false },
      comfyOk: false,
    });
    expect(b.ok).toBe(false);
    expect(b.label).toBe('未配置');
    expect(b.label).not.toBe('未连接');
  });

  it('cloud/local/remote still use Comfy ping', () => {
    const b = resolveEngineBadge({
      channel: 'remote',
      channelsReady: { remote: true, doubao: true },
      comfyOk: false,
      comfyDesc: 'down',
    });
    expect(b.ok).toBe(false);
    expect(b.label).toBe('未连接');
  });
});

describe('IMG_CHANNEL_LABELS', () => {
  it('calls the relay channel 直连中转站, never ComfyUI', () => {
    expect(IMG_CHANNEL_LABELS.direct).toBe('直连中转站');
    expect(IMG_CHANNEL_LABELS.direct).not.toMatch(/ComfyUI/i);
    expect(IMG_CHANNEL_ORDER).toContain('direct');
    expect(IMG_CHANNEL_ORDER.length).toBe(Object.keys(IMG_CHANNEL_LABELS).length);
  });
});

it('isDirectImgIncomplete is true only when channel is direct and model/base/key missing', () => {
  expect(isDirectImgIncomplete({ img_channel: 'direct', img_api_base: 'https://x/v1', img_api_key: 'k' })).toBe(true);
  expect(isDirectImgIncomplete({
    img_channel: 'direct', img_api_base: 'https://x/v1', img_api_key: 'k', img_api_model: 'm',
  })).toBe(false);
  expect(isDirectImgIncomplete({ img_channel: 'doubao', img_api_key: 'k' })).toBe(false);
  expect(DIRECT_IMG_INCOMPLETE_HINT).toContain('模型名');
});


describe('oss optional channels (no fallback, no secret echo)', () => {
  it('qwen_image ready with key or local endpoint or dry_run', () => {
    expect(buildChannelReady({}).qwen_image).toBe(false);
    expect(buildChannelReady({ qwen_img_api_key: 'k' }).qwen_image).toBe(true);
    expect(buildChannelReady({ qwen_img_local_endpoint: 'http://127.0.0.1:8000' }).qwen_image).toBe(true);
    expect(buildChannelReady({ qwen_img_dry_run: true }).qwen_image).toBe(true);
  });

  it('selecting qwen_image without key does not silently fall back', () => {
    const r = resolveImgChannelSelect('qwen_image', buildChannelReady({}));
    expect(r.channel).toBe('qwen_image');
    expect(r.warn).toBeFalsy();
  });

  it('minimax_h3 ready with key or local endpoint; select stays on channel', () => {
    expect(buildChannelReady({}).minimax_h3).toBe(false);
    expect(buildChannelReady({ minimax_api_key: 'k' }).minimax_h3).toBe(true);
    const r = resolveVidChannelSelect('minimax_h3', buildChannelReady({}));
    expect(r.channel).toBe('minimax_h3');
    expect(r.videoLocal).toBe(false);
  });

  it('IMG labels include Qwen-Image 2.1 and order matches labels', () => {
    expect(IMG_CHANNEL_LABELS.qwen_image).toBe('Qwen-Image 2.1');
    expect(IMG_CHANNEL_ORDER).toContain('qwen_image');
    expect(IMG_CHANNEL_ORDER.length).toBe(Object.keys(IMG_CHANNEL_LABELS).length);
  });

  it('qwen_image engine badge is official, not Comfy disconnected', () => {
    const b = resolveEngineBadge({
      channel: 'qwen_image',
      channelsReady: { qwen_image: false },
      comfyOk: false,
    });
    expect(b.label).toBe('未配置');
    expect(b.label).not.toBe('未连接');
  });
});
