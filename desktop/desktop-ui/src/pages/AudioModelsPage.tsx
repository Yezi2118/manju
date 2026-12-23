/* 模型配置 · 配音 / 配乐（不新增侧栏项）
   Qwen3-TTS 音色克隆 + MiniMax Music3 背景音乐。
   密钥为密码框，不 toast 明文。试合成默认走 dry_run=false 仅在用户点击时发真实请求。 */
import { useState } from 'react';
import { Banner, Button, Input, Select, TextArea, Toast, Typography } from '@douyinfe/semi-ui';
import { useApp } from '../store/AppContext';
import { Field } from '../components/Field';
import { SaveSettingsButton } from '../components/SaveSettingsButton';

const { Text } = Typography;

const TTS_FIELDS = Object.freeze([
  'tts_channel',
  'qwen_tts_api_key', 'qwen_tts_base_url', 'qwen_tts_model', 'qwen_tts_vc_model',
  'qwen_tts_voice', 'qwen_tts_language', 'qwen_tts_local_endpoint', 'qwen_tts_local_model_dir',
] as const);

const MUSIC_FIELDS = Object.freeze([
  'music_channel',
  'minimax_music_api_key', 'minimax_music_base_url', 'minimax_music_local_endpoint',
  'minimax_music_model', 'minimax_music_prefer',
] as const);

function SectionCard({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="drama-gs-card" style={{ marginTop: 16, marginBottom: 8 }}>
      <div style={{ marginBottom: 8 }}>
        <Text strong>{title}</Text>
        {hint ? <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 4, lineHeight: 1.6 }}>{hint}</Text> : null}
      </div>
      {children}
    </div>
  );
}

export function AudioModelsPage() {
  const { settings, setSetting, api } = useApp() as any;
  const [trialText, setTrialText] = useState('你好，这是一条漫剧对白试听。');
  const [refText, setRefText] = useState('');
  const [audioPath, setAudioPath] = useState('');
  const [lyrics, setLyrics] = useState('[Intro] (instrumental)\n[Instrumental]');
  const [style, setStyle] = useState('温暖细腻的国风器乐，适合古装漫剧过场');
  const [busy, setBusy] = useState('');

  const ttsCh = String(settings.tts_channel ?? 'default') || 'default';
  const musicCh = String(settings.music_channel ?? '') || '';

  const postJson = async (path: string, body: Record<string, unknown>) => {
    if (api && typeof api.post === 'function') return api.post(path, body);
    const r = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    return r.json();
  };

  const runTts = async (kind: 'synth' | 'clone') => {
    setBusy(kind);
    try {
      const res = await postJson(kind === 'clone' ? '/api/tts/qwen/clone' : '/api/tts/qwen/synthesize', {
        text: trialText,
        ref_text: refText,
        voice: settings.qwen_tts_voice,
        audio: audioPath,
        audio_path: audioPath,
        dry_run: false,
        confirm: true,
      });
      if (res && res.ok) {
        Toast.success(kind === 'clone' ? '音色克隆请求已完成' : '试合成已完成');
      } else {
        Toast.error(String(res?.error || res?.message || '请求失败'));
      }
    } catch (e: any) {
      Toast.error(String(e?.message || e));
    } finally {
      setBusy('');
    }
  };

  const runMusic = async () => {
    setBusy('music');
    try {
      const res = await postJson('/api/music/music3/generate', {
        lyrics,
        instructions: style,
        is_instrumental: true,
        dry_run: false,
        confirm: true,
      });
      if (res && res.ok) {
        Toast.success('配乐试生成已完成');
      } else {
        Toast.error(String(res?.error || res?.message || '请求失败'));
      }
    } catch (e: any) {
      Toast.error(String(e?.message || e));
    } finally {
      setBusy('');
    }
  };

  return (
    <div className="drama-audio-models">
      <Banner
        type="info"
        description="配音 / 配乐通道放在模型配置里，不占用侧栏。缺 Key 或本地地址时，点击生成会给出中文报错，不会卡死按钮。试合成 / 试生成会发起真实请求，可能产生费用。"
      />

      <SectionCard title="配音通道" hint="默认仍走原有 edge-tts / 系统 SAPI / 已配置的 OpenAI 兼容 TTS；选 Qwen3-TTS 后，设置与试合成走本页。现有整集配音工作流暂不强制改道，避免影响已跑通的出图出视频。">
        <Field label="配音通道" tip="tts_channel">
          <Select
            value={ttsCh}
            style={{ width: '100%', maxWidth: 360 }}
            onChange={(v) => setSetting('tts_channel', String(v || 'default'))}
            optionList={[
              { value: 'default', label: '默认（现有配音流程）' },
              { value: 'qwen3', label: 'Qwen3-TTS 音色克隆' },
            ]}
          />
        </Field>
      </SectionCard>

      {ttsCh === 'qwen3' && (
        <SectionCard
          title="Qwen3-TTS 音色克隆"
          hint="官方百炼：系统音色默认 qwen3-tts-flash，复刻模型 qwen3-tts-vc-2026-01-22。Key 可与 Qwen-Image 共用百炼 Key（本项留空则回退出图 Key）。本地只走已有服务地址，不自动下载权重。"
        >
          <Field label="百炼 API Key" tip="qwen_tts_api_key">
            <Input
              mode="password"
              value={String(settings.qwen_tts_api_key ?? '')}
              onChange={(v) => setSetting('qwen_tts_api_key', v)}
              placeholder={String(settings.qwen_tts_api_key ?? '').trim() ? '已设置' : '留空则回退 Qwen-Image Key'}
            />
          </Field>
          <Field label="接口地址" tip="qwen_tts_base_url">
            <Input
              value={String(settings.qwen_tts_base_url ?? '')}
              onChange={(v) => setSetting('qwen_tts_base_url', v)}
              placeholder="https://dashscope.aliyuncs.com"
            />
          </Field>
          <Field label="合成模型" tip="qwen_tts_model">
            <Input
              value={String(settings.qwen_tts_model ?? '')}
              onChange={(v) => setSetting('qwen_tts_model', v)}
              placeholder="qwen3-tts-flash"
            />
          </Field>
          <Field label="复刻模型" tip="qwen_tts_vc_model">
            <Input
              value={String(settings.qwen_tts_vc_model ?? '')}
              onChange={(v) => setSetting('qwen_tts_vc_model', v)}
              placeholder="qwen3-tts-vc-2026-01-22"
            />
          </Field>
          <Field label="系统音色 / 已克隆 voice_id" tip="qwen_tts_voice">
            <Input
              value={String(settings.qwen_tts_voice ?? '')}
              onChange={(v) => setSetting('qwen_tts_voice', v)}
              placeholder="Cherry 或克隆返回的 voice_id"
            />
          </Field>
          <Field label="语种" tip="qwen_tts_language">
            <Select
              value={String(settings.qwen_tts_language || 'Chinese')}
              style={{ width: '100%', maxWidth: 240 }}
              onChange={(v) => setSetting('qwen_tts_language', String(v || 'Chinese'))}
              optionList={[
                { value: 'Chinese', label: '中文' },
                { value: 'English', label: '英语' },
                { value: 'Auto', label: '自动' },
              ]}
            />
          </Field>
          <Field label="本地服务地址" tip="qwen_tts_local_endpoint">
            <Input
              value={String(settings.qwen_tts_local_endpoint ?? '')}
              onChange={(v) => setSetting('qwen_tts_local_endpoint', v)}
              placeholder="例如 http://127.0.0.1:30000（不自动下载权重）"
            />
          </Field>
          <Field label="本地模型目录（备忘）" tip="qwen_tts_local_model_dir">
            <Input
              value={String(settings.qwen_tts_local_model_dir ?? '')}
              onChange={(v) => setSetting('qwen_tts_local_model_dir', v)}
              placeholder="仅记录路径，不会自动下载或加载权重"
            />
          </Field>
          <Field label="试合成文本">
            <TextArea value={trialText} onChange={setTrialText} rows={3} />
          </Field>
          <Field label="参考音频路径">
            <Input value={audioPath} onChange={setAudioPath} placeholder="本机 wav/mp3 路径，或 data URI / 公网 URL" />
          </Field>
          <Field label="克隆转写文本（可选）">
            <TextArea value={refText} onChange={setRefText} rows={2} placeholder="参考音频对应的台词，有助于提高相似度" />
          </Field>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 8 }}>
            <Button loading={busy === 'synth'} onClick={() => runTts('synth')}>试合成</Button>
            <Button loading={busy === 'clone'} onClick={() => runTts('clone')}>试克隆（需已在角色页准备参考音频路径）</Button>
            <SaveSettingsButton fields={TTS_FIELDS} hint="Qwen3-TTS 配置已保存" />
          </div>
        </SectionCard>
      )}

      <SectionCard title="配乐通道" hint="MiniMax Music3 自 2026-08-20 起云 API 不再对新用户开放，主路请填本地 / 自建 SGLang-Omni。旧付费用户可继续试云端。">
        <Field label="配乐通道" tip="music_channel">
          <Select
            value={musicCh || 'off'}
            style={{ width: '100%', maxWidth: 360 }}
            onChange={(v) => setSetting('music_channel', String(v === 'off' ? '' : v))}
            optionList={[
              { value: 'off', label: '未启用' },
              { value: 'music3', label: 'MiniMax Music3' },
            ]}
          />
        </Field>
      </SectionCard>

      {musicCh === 'music3' && (
        <SectionCard title="MiniMax Music3" hint="本地主路：POST /v1/audio/speech，input=歌词，instructions=风格。Key 可与 MiniMax H3 共用（本项留空则回退）。">
          <Banner type="warning" description="云 API 自 2026-08-20 起不对新用户开放；请优先填写本地服务地址。" />
          <Field label="MiniMax Key（云可选）" tip="minimax_music_api_key">
            <Input
              mode="password"
              value={String(settings.minimax_music_api_key ?? '')}
              onChange={(v) => setSetting('minimax_music_api_key', v)}
              placeholder={String(settings.minimax_music_api_key ?? '').trim() ? '已设置' : '留空则回退 MiniMax H3 Key'}
            />
          </Field>
          <Field label="云端 Base" tip="minimax_music_base_url">
            <Input
              value={String(settings.minimax_music_base_url ?? '')}
              onChange={(v) => setSetting('minimax_music_base_url', v)}
              placeholder="https://api.minimax.io 或 https://api.minimax.cn"
            />
          </Field>
          <Field label="本地服务地址（主路）" tip="minimax_music_local_endpoint">
            <Input
              value={String(settings.minimax_music_local_endpoint ?? '')}
              onChange={(v) => setSetting('minimax_music_local_endpoint', v)}
              placeholder="例如 http://127.0.0.1:30000"
            />
          </Field>
          <Field label="模型" tip="minimax_music_model">
            <Input
              value={String(settings.minimax_music_model ?? '')}
              onChange={(v) => setSetting('minimax_music_model', v)}
              placeholder="music-3.0"
            />
          </Field>
          <Field label="优先" tip="minimax_music_prefer">
            <Select
              value={String(settings.minimax_music_prefer || 'local')}
              style={{ width: '100%', maxWidth: 240 }}
              onChange={(v) => setSetting('minimax_music_prefer', String(v || 'local'))}
              optionList={[
                { value: 'local', label: '本地 / 自建（推荐）' },
                { value: 'cloud', label: '官方云 API（仅旧付费用户）' },
              ]}
            />
          </Field>
          <Field label="风格描述">
            <Input value={style} onChange={setStyle} />
          </Field>
          <Field label="歌词 / 器乐结构">
            <TextArea value={lyrics} onChange={setLyrics} rows={4} />
          </Field>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 8 }}>
            <Button loading={busy === 'music'} onClick={runMusic}>试生成配乐</Button>
            <SaveSettingsButton fields={MUSIC_FIELDS} hint="Music3 配置已保存" />
          </div>
        </SectionCard>
      )}
    </div>
  );
}

export default AudioModelsPage;
