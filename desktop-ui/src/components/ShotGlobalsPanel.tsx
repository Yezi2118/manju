/* ══════════════════════════════════════════════════════════════════
   分镜参数条 —— 日常只留画幅 + 画面风格；引擎细节默认收进「高级」。
   「全部选项」仍打开系统设置·影像页，不是展开开关。
   有 settings 键的控件真实绑定；无后端的项做占位并 Toast。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useMemo, useState } from 'react';
import {
  Button, Input, InputNumber, Select, Space, Typography, Toast,
} from '@douyinfe/semi-ui';
import { useApp } from '../store/AppContext';
import * as api from '../api';
import { requestPage } from '../layout/pages';
import { dispatchOpenSettings } from '../hotkeys';

const { Text } = Typography;

/** Comfy 采样器 ID（value）↔ 面板显示名；settings 存 Comfy ID */
const SAMPLER_OPTS = [
  { label: 'DPM++ 2M', value: 'dpmpp_2m' },
  { label: 'DPM++ 2M Karras', value: 'dpmpp_2m_sde' },
  { label: 'Euler', value: 'euler' },
  { label: 'Euler a', value: 'euler_ancestral' },
  { label: 'DPM++ SDE', value: 'dpmpp_sde' },
  { label: 'DDIM', value: 'ddim' },
  { label: 'UniPC', value: 'uni_pc' },
];
const SAMPLER_LABEL_TO_ID: Record<string, string> = {
  Euler: 'euler',
  'Euler a': 'euler_ancestral',
  'DPM++ 2M': 'dpmpp_2m',
  'DPM++ 2M Karras': 'dpmpp_2m_sde',
  'DPM++ SDE': 'dpmpp_sde',
  DDIM: 'ddim',
  UniPC: 'uni_pc',
};
function normalizeSamplerId(raw: string | null | undefined): string {
  const v = String(raw || '').trim();
  if (!v) return 'dpmpp_2m';
  if (SAMPLER_OPTS.some((o) => o.value === v)) return v;
  if (SAMPLER_LABEL_TO_ID[v]) return SAMPLER_LABEL_TO_ID[v];
  const low = v.toLowerCase();
  if (low === 'euler') return 'euler';
  if (low === 'euler a' || low === 'euler_a') return 'euler_ancestral';
  return v;
}

const ASPECT_OPTS = [
  { label: '9:16', value: '9:16' },
  { label: '16:9', value: '16:9' },
  { label: '1:1', value: '1:1' },
  { label: '3:4', value: '3:4' },
  { label: '4:3', value: '4:3' },
];

const BATCH_N_OPTS = [
  { label: '1张', value: '1' },
  { label: '2张', value: '2' },
  { label: '4张', value: '4' },
];

const FALLBACK_STYLE_PACKS = [
  '日系赛璐璐', '韩式条漫风', '韩式暗黑复仇风', '国漫厚涂写实', '工笔重彩国风', '水墨国风', '港漫硬派',
  '90年代复古少女漫', '美式超英风', '暗黑哥特漫', 'NPR三渲二卡通渲染', '影视级全3D', 'Q版三头身',
  '像素漫风', '矢量扁平风', '蜡笔手绘风', '赛博霓虹风', '波普美式', '蒸汽朋克', '皮影剪纸风',
  '黑白线稿极简风', '双色套印风', '半真人写实漫', '胶片复古风',
];

type StylePackDetail = {
  ckpt?: string;
  lora?: string;
  lora_strength?: number;
  trigger?: string;
  i2v_engine?: string;
  style_preset_ui?: string;
  loras?: { name?: string; strength?: number; trigger?: string }[];
};

function applyStylePackSetting(
  name: string,
  setSetting: (key: string, value: unknown) => void,
  boot: {
    presets?: { style_pack_detail?: Record<string, StylePackDetail> };
    style_pack_detail?: Record<string, StylePackDetail>;
  } | null | undefined,
) {
  setSetting('style_pack', name);
  const fromPresets = boot?.presets?.style_pack_detail?.[name];
  const fromBoot = boot?.style_pack_detail?.[name];
  const detail = fromPresets || fromBoot;
  const packLoras = Array.isArray(detail?.loras) ? detail!.loras! : [];
  const loraName = detail?.lora || packLoras[0]?.name || '';
  const loraSt = detail?.lora_strength ?? packLoras[0]?.strength;
  if (detail?.ckpt) setSetting('ckpt', detail.ckpt);
  if (loraName) setSetting('style_lora', loraName);
  else setSetting('style_lora', '');
  if (loraSt != null && String(loraSt) !== '') setSetting('style_lora_strength', Number(loraSt));
  if (packLoras.length) {
    setSetting('style_loras', packLoras.map((x) => ({
      name: String(x?.name || ''),
      strength: Number(x?.strength ?? 0.7),
      trigger: String(x?.trigger || ''),
    })));
  } else {
    setSetting('style_loras', []);
  }
  if (detail?.i2v_engine) setSetting('i2v_engine', detail.i2v_engine);
  const trig = String(detail?.trigger || '').trim();
  if (trig) setSetting('style', trig);
  const presetUi = String(detail?.style_preset_ui || '').trim();
  if (presetUi) setSetting('style_preset', presetUi);
}

export function ShotGlobalsPanel() {
  const {
    settings, setSetting, saveSettings, collect, reloadShots, say, shots, busy, boot,
  } = useApp();
  const [applying, setApplying] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [translateBack, setTranslateBack] = useState('否');
  const [batchN, setBatchN] = useState('1');
  const [wfStub, setWfStub] = useState('默认工作流');
  const [posNode, setPosNode] = useState('自动');
  const [negNode, setNegNode] = useState('自动');
  const [i2iNode, setI2iNode] = useState('自动');
  const [otherParam, setOtherParam] = useState('禁止适配');
  const [translateOn, setTranslateOn] = useState('是');
  const total = shots.length;

  const modeOpts = useMemo(() => {
    const arr = (boot?.presets?.storyboard_modes || []).filter(Boolean);
    const cur = String(settings.storyboard_mode || '').trim();
    if (cur && !arr.includes(cur)) arr.unshift(cur);
    if (!arr.length) arr.push('默认');
    return arr.map((g) => ({ label: g, value: g }));
  }, [boot, settings.storyboard_mode]);

  const stylePackOpts = useMemo(() => {
    const raw = (boot?.presets as { style_packs?: string[] } | undefined)?.style_packs
      || (boot as { style_packs?: string[] } | null | undefined)?.style_packs
      || FALLBACK_STYLE_PACKS;
    const arr = raw.filter(Boolean).map(String);
    const cur = String(settings.style_pack || '').trim();
    if (cur && !arr.includes(cur)) arr.unshift(cur);
    return arr.map((g) => ({ label: g, value: g }));
  }, [boot, settings.style_pack]);

  const imgCh = String(settings.img_channel || '').trim().toLowerCase();
  const useCkpt = imgCh === 'remote' || imgCh === 'local' || !!settings.image_local;
  const activeModel = useCkpt
    ? String(settings.ckpt || '').trim()
    : String(settings.img_api_model || settings.ckpt || '').trim();

  const modelOpts = useMemo(() => {
    const list: string[] = [];
    if (activeModel) list.push(activeModel);
    if (useCkpt) {
      const ckpts = (boot?.presets as { ckpts?: string[] } | undefined)?.ckpts || [];
      ckpts.forEach((c) => { if (c && !list.includes(c)) list.push(c); });
    }
    return list.map((m) => ({ label: m, value: m }));
  }, [boot, activeModel, useCkpt]);

  const apply = useCallback(async (mode: 'all' | 'unset_only') => {
    if (!total) { say('没有分镜可应用', 'warn'); return; }
    if (busy || applying) { say('请稍候', 'warn'); return; }
    setApplying(true);
    try {
      try { await saveSettings(); } catch { /* still collect */ }
      const gm = String(settings.default_gen_mode || settings.shot_default_gen_mode || 't2i');
      setSetting('default_gen_mode', gm);
      setSetting('shot_default_gen_mode', gm);
      const values = {
        gen_mode: gm,
        img_aspect: String(settings.img_aspect ?? ''),
        img_direct_size: String(settings.img_direct_size ?? ''),
        img_api_model: useCkpt ? '' : String(settings.img_api_model ?? ''),
        ckpt: String(settings.ckpt ?? ''),
        seed: (settings.img_seed == null || String(settings.img_seed).trim() === '')
          ? null : Number(settings.img_seed),
        img_cfg: (settings.img_cfg == null || String(settings.img_cfg).trim() === '')
          ? 5 : Number(settings.img_cfg),
        img_steps: (settings.img_steps == null || String(settings.img_steps).trim() === '')
          ? 28 : Number(settings.img_steps),
        img_sampler: normalizeSamplerId(String(settings.img_sampler || 'dpmpp_2m')),
        i2i_denoise: (settings.i2i_denoise == null || String(settings.i2i_denoise).trim() === '')
          ? null : Number(settings.i2i_denoise),
        seconds: (settings.default_seconds == null || String(settings.default_seconds).trim() === '')
          ? 4 : Number(settings.default_seconds),
      };
      const j = await api.applyShotGlobals({
        mode,
        params: collect(),
        values,
      });
      await reloadShots({ force: true, silent: true });
      const label = mode === 'all' ? '全部镜' : '未单独设置的镜';
      say(
        `已应用到${label}：更新 ${j.updated}/${j.total} 镜`
        + (j.fields?.length ? `（字段 ${j.fields.join(', ')}）` : ''),
        'ok',
        6000,
      );
    } catch (e) {
      say('应用失败：' + (e as Error).message, 'err');
    } finally {
      setApplying(false);
    }
  }, [total, busy, applying, saveSettings, settings, collect, reloadShots, say, setSetting]);

  return (
    <div className="drama-sb-paramstrip" data-drama-sb-advanced={advancedOpen ? '1' : '0'}>
      <div className="drama-sb-paramstrip-row drama-sb-paramstrip-row--daily">
        <label className="drama-sb-param">
          <span>画幅</span>
          <Select
            size="small"
            style={{ width: 88 }}
            value={String(settings.img_aspect || '') || undefined}
            placeholder="比例"
            showClear
            optionList={ASPECT_OPTS}
            onChange={(v) => setSetting('img_aspect', v == null ? '' : String(v))}
          />
        </label>

        <label className="drama-sb-param">
          <span>画面风格</span>
          <Select
            size="small"
            style={{ width: 160 }}
            value={String(settings.style_pack || '') || undefined}
            placeholder="风格包"
            filter
            optionList={stylePackOpts}
            onChange={(v) => applyStylePackSetting(v == null ? '' : String(v), setSetting, boot)}
          />
        </label>

        <Button
          size="small"
          theme={advancedOpen ? 'solid' : 'light'}
          type="tertiary"
          className="drama-sb-paramstrip-advanced-toggle"
          onClick={() => setAdvancedOpen((v) => !v)}
        >{advancedOpen ? '收起高级' : '高级'}</Button>

        <Button
          size="small"
          theme="solid"
          type="primary"
          onClick={() => dispatchOpenSettings({ tab: 'media' })}
        >全部选项</Button>

        <span style={{ flex: '1 1 auto' }} />

        <Space spacing={6} wrap>
          <Button
            size="small"
            type="primary"
            theme="light"
            loading={applying}
            disabled={!total || busy}
            onClick={() => void apply('all')}
          >应用到全部镜</Button>
          <Button
            size="small"
            loading={applying}
            disabled={!total || busy}
            onClick={() => void apply('unset_only')}
          >仅未单独设置</Button>
          <Text type="tertiary" size="small">{total} 镜</Text>
        </Space>
      </div>

      {advancedOpen && (
      <div className="drama-sb-paramstrip-row drama-sb-paramstrip-row--advanced">
        <label className="drama-sb-param">
          <span>推理设定</span>
          <Select
            size="small"
            style={{ width: 120 }}
            value={String(settings.storyboard_mode || '') || undefined}
            placeholder="选择"
            optionList={modeOpts}
            showClear
            onChange={(v) => setSetting('storyboard_mode', v == null ? '' : String(v))}
          />
        </label>

        <label className="drama-sb-param">
          <span>翻译反推</span>
          <Select
            size="small"
            style={{ width: 72 }}
            value={translateBack}
            optionList={[
              { label: '否', value: '否' },
              { label: '是', value: '是' },
            ]}
            onChange={(v) => {
              const s = String(v);
              setTranslateBack(s);
              if (s === '是') {
                Toast.info('翻译反推暂未接入');
                setTranslateBack('否');
              }
            }}
          />
        </label>

        <label className="drama-sb-param">
          <span>模型</span>
          {modelOpts.length > 0 ? (
            <Select
              size="small"
              style={{ width: 140 }}
              value={activeModel || undefined}
              placeholder="模型"
              filter
              optionList={modelOpts}
              onChange={(v) => {
                const s = v == null ? '' : String(v);
                if (useCkpt) setSetting('ckpt', s);
                else setSetting('img_api_model', s);
              }}
            />
          ) : (
            <Input
              size="small"
              style={{ width: 140 }}
              value={activeModel}
              placeholder="空=通道默认"
              onChange={(v) => {
                if (useCkpt) setSetting('ckpt', v);
                else setSetting('img_api_model', v);
              }}
            />
          )}
        </label>

        <label className="drama-sb-param">
          <span>采样</span>
          <Select
            size="small"
            style={{ width: 130 }}
            value={normalizeSamplerId(String(settings.img_sampler || 'dpmpp_2m'))}
            filter
            optionList={SAMPLER_OPTS}
            onChange={(v) => setSetting('img_sampler', normalizeSamplerId(String(v || 'dpmpp_2m')))}
          />
        </label>

        <label className="drama-sb-param">
          <span>去噪</span>
          <InputNumber
            size="small"
            style={{ width: 72 }}
            value={settings.i2i_denoise == null ? 0.7 : Number(settings.i2i_denoise)}
            min={0.05} max={1} step={0.05}
            onChange={(v) => setSetting('i2i_denoise', v ?? 0.7)}
          />
        </label>

        <label className="drama-sb-param">
          <span>步数</span>
          <InputNumber
            size="small"
            style={{ width: 72 }}
            value={settings.img_steps == null ? 28 : Number(settings.img_steps)}
            min={1} max={150} step={1}
            onChange={(v) => setSetting('img_steps', v ?? 28)}
          />
        </label>

        <label className="drama-sb-param">
          <span>CFG</span>
          <InputNumber
            size="small"
            style={{ width: 64 }}
            value={settings.img_cfg == null ? 5 : Number(settings.img_cfg)}
            min={0.5} max={30} step={0.5}
            onChange={(v) => setSetting('img_cfg', v ?? 5)}
          />
        </label>

        <label className="drama-sb-param">
          <span>张数</span>
          <Select
            size="small"
            style={{ width: 72 }}
            value={batchN}
            optionList={BATCH_N_OPTS}
            onChange={(v) => {
              const s = String(v);
              setBatchN(s);
              if (s !== '1') {
                Toast.info('多张出图暂未接入，仍按 1 张执行');
                setBatchN('1');
              }
            }}
          />
        </label>

        <label className="drama-sb-param">
          <span>工作流</span>
          <Select
            size="small"
            style={{ width: 120 }}
            value={wfStub}
            optionList={[
              { label: '默认工作流', value: '默认工作流' },
              { label: '占位·未接', value: '占位·未接' },
            ]}
            onChange={(v) => {
              setWfStub(String(v));
              if (String(v) === '占位·未接') Toast.info('工作流切换暂未接入');
            }}
          />
        </label>

        <label className="drama-sb-param">
          <span>正向词节点</span>
          <Select size="small" style={{ width: 88 }} value={posNode}
            optionList={[{ label: '自动', value: '自动' }, { label: '手动', value: '手动' }]}
            onChange={(v) => { setPosNode(String(v)); if (String(v) === '手动') Toast.info('正向词节点暂未接入'); }}
          />
        </label>

        <label className="drama-sb-param">
          <span>反向词节点</span>
          <Select size="small" style={{ width: 88 }} value={negNode}
            optionList={[{ label: '自动', value: '自动' }, { label: '手动', value: '手动' }]}
            onChange={(v) => { setNegNode(String(v)); if (String(v) === '手动') Toast.info('反向词节点暂未接入'); }}
          />
        </label>

        <label className="drama-sb-param">
          <span>图生图节点</span>
          <Select size="small" style={{ width: 88 }} value={i2iNode}
            optionList={[{ label: '自动', value: '自动' }, { label: '手动', value: '手动' }]}
            onChange={(v) => { setI2iNode(String(v)); if (String(v) === '手动') Toast.info('图生图节点暂未接入'); }}
          />
        </label>

        <label className="drama-sb-param">
          <span>CKPT模型</span>
          {modelOpts.length > 0 ? (
            <Select
              size="small"
              style={{ width: 140 }}
              value={String(settings.ckpt || '') || undefined}
              placeholder="CKPT"
              filter
              optionList={modelOpts}
              onChange={(v) => setSetting('ckpt', v == null ? '' : String(v))}
            />
          ) : (
            <Input
              size="small"
              style={{ width: 140 }}
              value={String(settings.ckpt ?? '')}
              placeholder="空=通道默认"
              onChange={(v) => setSetting('ckpt', v)}
            />
          )}
        </label>

        <label className="drama-sb-param">
          <span>其它参数</span>
          <Select size="small" style={{ width: 100 }} value={otherParam}
            optionList={[{ label: '禁止适配', value: '禁止适配' }, { label: '允许适配', value: '允许适配' }]}
            onChange={(v) => { setOtherParam(String(v)); Toast.info('其它参数适配暂未接入'); }}
          />
        </label>

        <label className="drama-sb-param">
          <span>翻译</span>
          <Select size="small" style={{ width: 64 }} value={translateOn}
            optionList={[{ label: '是', value: '是' }, { label: '否', value: '否' }]}
            onChange={(v) => setTranslateOn(String(v))}
          />
        </label>
      </div>
      )}
    </div>
  );
}
