/* ══════════════════════════════════════════════════════════════════
   生图 / 生视频模型（可由系统设置 → 模型配置 统一入口嵌入；scope=img|vid|all）
   · 云端 API 接口（生图 / 生视频 / 配音共用一套 Key）
   · 云端 ↔ 本地开关（出图 / 静转动 各一个）
   · 厂商面板（按接线自动发现，参数随厂商档位联动）
   · 生图主路径：出图通道 + A档风格包；云服务器 Comfy URL / Checkpoint / 步数·像素 →「高级」
   ⚠️ 出图模型下拉必须**过滤视频模型** —— ComfyUI 把所有 checkpoint 列在
      同一个下拉里，包括 LTX（128 通道，选了必失败，报错是 channel mismatch
      完全看不出原因）。后端 _ckpt_options 已标注 kind，这里按 kind 过滤。
   ══════════════════════════════════════════════════════════════════ */
import { useMemo, useState } from 'react';
import {
  Banner, Button, Checkbox, Collapse, Input, InputNumber, Select, Switch, Tag, Typography,
} from '@douyinfe/semi-ui';
import { useApp } from '../store/AppContext';
import { preflight, migrateChecklist, type PreflightResult } from '../api';
import { Field, FieldGrid, SectionCard } from '../components/Field';
import { VendorPanel } from '../components/VendorPanel';
import { ApiProbeButton } from '../components/ApiProbe';
import { ImgModelField } from '../components/ImgModelField';
import { SaveSettingsButton } from '../components/SaveSettingsButton';
import {
  buildChannelReady, resolveImgChannelSelect, resolveVidChannelSelect, vidOptionLabel,
} from '../channelHygiene';

const { Text } = Typography;

/* ⭐ 判断「云服务器 ComfyUI 地址」是不是其实指向本机。
 *
 *  ── 为什么必须显式提示（真实踩过）────────────────────────────────
 *  用户选了「④ 云服务器 ComfyUI」，但地址栏里留着默认的
 *  `http://127.0.0.1:8188`（那就是本机）。界面一切正常、通道标签也写
 *  「云服务器」，实际却在本机 CPU 上跑 SDXL —— 表现为「卡死不动」，
 *  而且**没有任何报错**。用户根本想不到是地址指错了。
 *
 *  这类「配置看起来对、实际连的是另一台」的静默错误，比报错难查十倍。
 */
export function isLocalHostUrl(raw: string): boolean {
  const v = String(raw || '').trim();
  if (!v) return false;
  try {
    const u = new URL(/^[a-z]+:\/\//i.test(v) ? v : `http://${v}`);
    // ⚠️ IPv6 的 hostname 带方括号（`[::1]`），必须一并匹配，
    //    否则 `http://[::1]:8188` 会被当成公网地址放过去。
    const h = u.hostname.toLowerCase().replace(/^\[|\]$/g, '');
    return h === 'localhost' || h === '127.0.0.1' || h === '::1'
      || h === '0.0.0.0' || h.endsWith('.localhost');
  } catch {
    return false;
  }
}

/** ⭐ 出图通道（四选一）。与后端 app.py:img_channel 的值一一对应。
 *  写死成联合类型而不是 string：拼错一个字母会在编译期报错，
 *  而不是运行时静默走到「云端」去扣钱。 */
type ImageChannel = 'cloud' | 'local' | 'direct' | 'remote' | 'doubao' | 'jimeng' | 'liblib' | 'qwen_image';
type VideoChannel = 'local' | 'remote' | 'doubao' | 'kling' | 'jimeng' | 'cloud' | 'vid_direct' | 'minimax_h3';

/** 通道 → 中文名（与后端 app.py:IMG_CHANNELS 保持一致） */
const CHANNEL_LABEL: Record<ImageChannel, string> = {
  cloud: 'ComfyUI 云端厂商',
  local: '本地 Checkpoint',
  direct: '直连中转站',
  remote: '云服务器 ComfyUI',
  doubao: '豆包 Seedream',
  jimeng: '即梦官方',
  liblib: 'LiblibAI',
  qwen_image: 'Qwen-Image 2.1',
};
const VIDEO_CHANNEL_LABEL: Record<VideoChannel, string> = {
  local: '本地 Wan/LTX',
  remote: '仙宫云 Wan/LTX',
  doubao: '豆包 Seedance',
  kling: '可灵官方',
  jimeng: '即梦官方',
  cloud: 'Comfy 云端 Kling等',
  minimax_h3: 'MiniMax H3',
  vid_direct: '直连中转站',
};

/* ⚠️ 必须是**模块级常量**：如果把数组字面量写进 JSX（fields={['a','b']}），
   每次渲染都是新引用，SaveSettingsButton 里的 useEffect 依赖它会每帧触发 → 死循环。
   冻结一下，顺便防止被误改。 */
const IMG_FIELDS = Object.freeze(['img_api_base', 'img_api_key', 'img_api_model', 'img_aspect', 'img_direct_size']);
const VID_FIELDS = Object.freeze(['vid_api_base', 'vid_api_key', 'vid_api_model', 'vid_direct_enable']);
const KLING_FIELDS = Object.freeze(['kling_access_key','kling_secret_key','kling_api_key','kling_base_url','kling_model','kling_mode','kling_duration','video_channel']);
const JIMENG_FIELDS = Object.freeze(['jimeng_access_key','jimeng_secret_key','jimeng_base_url','jimeng_img_req_key','jimeng_vid_req_key','jimeng_vid_frames','jimeng_vid_aspect_ratio','img_channel','video_channel']);
const LIBLIB_FIELDS = Object.freeze(['liblib_access_key','liblib_secret_key','liblib_base_url','liblib_template_uuid','img_channel']);
const QWEN_IMG_FIELDS = Object.freeze(['qwen_img_api_key','qwen_img_base_url','qwen_img_model','qwen_img_protocol','qwen_img_local_endpoint','img_channel']);
const MINIMAX_H3_FIELDS = Object.freeze(['minimax_api_key','minimax_base_url','minimax_h3_model','minimax_h3_resolution','minimax_h3_local_endpoint','video_channel']);

/** ⭐ 本地出图的耗时估算。
    ── 模型怎么来的（2026-10-10/11 实测，SD1.5 / dpmpp_2m / karras / 8 线程）──
      0.527 MP → 47.4 s/步（12 步实测 569.3s，节点真实 544×968）
      0.379 MP → 26.7 s/步（12 步实测 319.9s，节点真实 464×816）
      拟合：每步秒数 ≈ 146 × MP^1.74（**超线性**：像素一大就超出可用内存、开始换页）。
      这只是估算，用于让用户有个量级感 —— 点下去可能是几小时，**点之前必须让他看见**。
    ⚠️ 尺寸算法必须与 ResolutionSelector **完全一致**：
      total = megapixels × 1024²（**不是 10⁶**），w = round(ratio × scale / multiple) × multiple。
      比例与 multiple 由后端下发（bootstrap.local_img），前端不写死 9:16 / 8。 */
function useLocalSpeed() {
  const { boot, settings } = useApp();
  const mp = Number(settings.img_megapixels);
  const steps = Number(settings.img_steps);
  const nShots = Number(settings.shots) || 0;

  return useMemo(() => {
    if (!isFinite(mp) || mp <= 0 || !isFinite(steps) || steps <= 0) return null;
    const LRES = boot?.local_img || {};
    const m = String(LRES.aspect_ratio || '9:16').match(/(\d+)\s*:\s*(\d+)/);
    const wr = m ? parseInt(m[1], 10) : 9;
    const hr = m ? parseInt(m[2], 10) : 16;
    const mult = parseInt(String(LRES.multiple ?? 8), 10) || 8;
    const scale = Math.sqrt((mp * 1024 * 1024) / (wr * hr));
    const w = Math.round((wr * scale) / mult) * mult;
    const h = Math.round((hr * scale) / mult) * mult;
    const realMp = (w * h) / 1e6;
    const perStep = 146 * Math.pow(realMp, 1.74);
    const shot = perStep * steps;
    const total = shot * nShots;
    const fmt = (s: number) => s < 90 ? `${Math.round(s)} 秒`
      : s < 5400 ? `${(s / 60).toFixed(1)} 分钟` : `${(s / 3600).toFixed(1)} 小时`;
    return {
      w, h, realMp, perStep, shot, total, nShots,
      fmt,
      heavy: shot > 1800,
      suggestFast: realMp > 0.6 || steps > 14,
    };
  }, [boot?.local_img, mp, steps, nShots]);
}

export type MediaPageScope = 'img' | 'vid' | 'all';

export function MediaPage({ scope = 'all' }: { scope?: MediaPageScope }) {
  const showImg = scope === 'all' || scope === 'img';
  const showVid = scope === 'all' || scope === 'vid';

  const { boot, settings, setSetting, missingRole, say } = useApp();
  const P = boot?.presets;
  const cloud = boot?.cloud;
  const groups = P?.engine_groups || [];
  const speed = useLocalSpeed();

  /* ⭐ 两组的「未保存」状态：由 SaveSettingsButton 回调上来，
     显示在卡片右上角 —— 用户改完 Key 一眼就能看到「还没保存」。 */
  const [imgDirty, setImgDirty] = useState(false);
  /* ⭐ 环境体检：这份工作流在当前这台 ComfyUI 上缺什么。
     结果不缓存 —— 用户可能是刚在模型管理器里装完文件回来重查的。 */
  const [pf, setPf] = useState<PreflightResult | null>(null);
  const [pfBusy, setPfBusy] = useState(false);
  /* 导出迁移清单：换电脑时照着这份单子配。⚠️ 后端已剔掉所有密钥。 */
  const exportChecklist = async () => {
    try {
      const r = await migrateChecklist();
      const blob = new Blob([r.markdown], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = '漫剧迁移清单.md';
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      say((e as Error).message || '导出失败', 'err');
    }
  };
  const runPreflight = async () => {
    setPfBusy(true);
    try {
      setPf(await preflight());
    } catch (e) {
      say((e as Error).message || '体检失败', 'err');
    } finally {
      setPfBusy(false);
    }
  };
  const [vidDirty, setVidDirty] = useState(false);
  /* ⭐ 出图通道（四选一）。以本地设置为准，不依赖 bootstrap 快照 ——
     否则用户切了通道、标签还是旧的，会以为没生效。
     ⚠️ 必须与后端 img_channel() 的裁决规则一致，否则界面说的和实际跑的会不一样。 */
  const channelReady = useMemo(() => buildChannelReady(settings as Record<string, unknown>), [settings]);
  const imgChannel = useMemo<ImageChannel>(() => {
    const want = String(settings.img_channel ?? '').trim();
    if (want === 'cloud' || want === 'local' || want === 'direct'
      || want === 'remote' || want === 'doubao' || want === 'jimeng' || want === 'liblib' || want === 'qwen_image') return want;
    /* 兼容旧配置：没有 img_channel 时按两个老开关推导 */
    if (settings.image_local) return 'local';
    if (settings.img_direct_off) return 'cloud';
    return channelReady.direct ? 'direct' : 'cloud';
  }, [settings.img_channel, settings.image_local, settings.img_direct_off, channelReady.direct]);

  const imgDirect = imgChannel === 'direct';
  /* ⭐ remote 也是「本地 checkpoint 链路」，只是 ComfyUI 在远端。
     所以所有「本地才显示/才生效」的 UI 判断都要用这个变量，
     不要直接写 imgChannel === 'local'。 */
  const imageLocal = imgChannel === 'local' || imgChannel === 'remote';
  const videoLocal = !!settings.video_local;
  /* ⭐ 静转动是否真的跑在远端：LTX 链路 + comfy_url 不是本机。
     和出图通道**共用同一个 comfy_url** —— 所以不能用 imgChannel 判断
     （用户可能把出图切到 direct，但静转动仍走 remote 地址）。 */
  const remoteVideo = videoLocal && !isLocalHostUrl(String(settings.comfy_url ?? ''));
  const hasKey = !!String(settings.api_key ?? '').trim();
  const hasToken = !!String(settings.api_token ?? '').trim();
  const apiReady = hasKey || hasToken;

  const imgGroup = groups.find((g) => g.prefix === 'img');
  const otherGroups = groups.filter((g) => g.prefix !== 'img');

  /* 出图模型下拉：过滤掉视频模型（后端已标 kind） */
  const ckptOpts = useMemo(() => {
    const opts = P?.ckpt_opts;
    if (Array.isArray(opts) && opts.length) {
      return opts.filter((o) => o.kind !== 'video');
    }
    return (P?.ckpts || []).map((v) => ({ value: v, label: v, kind: 'image' as const }));
  }, [P?.ckpt_opts, P?.ckpts]);

  const isMissing = (key: string) => !!missingRole(key);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {/* ⭐ 云端 API 接口：填一次 → 所有 **ComfyUI partner 节点**自动用上，
          不用逐节点填、不用改工作流。
          ⚠️⚠️ 作用范围要写准，这里最容易让人误解：
              · 管：工作流里的 Krea / Flux2 / Gemini / Kling 等 partner/* 云端节点；
              · 不管：③ 直连中转站（那是下面「生图 · OpenAI 兼容接口」的 Key）；
              · 不管：配音（在「配音制作」页有自己的 tts_api_key）；
              · 不管：生视频直连（需显式开启 vid_direct_enable）。
          以前这里写「生图/生视频/配音共用」是错的 —— 配音根本不读这个 Key。 */}
      {/* 主路径不用看这组：仅出图通道=cloud 时展开；remote/local 走风格包。 */}
      {showImg && imgChannel === 'cloud' && (
      <SectionCard
        title="云端 API 接口"
        hint="ComfyUI 云端节点鉴权（Krea / Flux / Gemini 等）"
        actions={(
          <Tag color={apiReady ? 'green' : 'orange'}>
            {apiReady ? '已配置' : '未配置'}
          </Tag>
        )}
      >
        <FieldGrid>
          <Field label={<>API Key <Tag size="small">X-API-KEY</Tag></>} tip="多数厂商用这个">
            <Input
              mode="password"
              value={String(settings.api_key ?? '')}
              onChange={(v) => setSetting('api_key', v)}
              placeholder="多数厂商用这个"
            />
          </Field>
          <Field label={<>账号 Token <Tag size="small">Bearer</Tag></>} tip="Comfy 账号 token（可选）">
            <Input
              mode="password"
              value={String(settings.api_token ?? '')}
              onChange={(v) => setSetting('api_token', v)}
              placeholder="Comfy 账号 token（可选）"
            />
          </Field>
        </FieldGrid>
        <div style={{ marginTop: 10, fontSize: 12, lineHeight: 1.8, color: 'var(--semi-color-text-2)' }}>
          只存本机 <code className="drama-mono">data/settings.json</code>，随提交请求注入，不写入工作流。
          <br />
          {apiReady
            ? <>已注入提交请求，<b>{cloud?.billing_nodes ?? 0}</b> 个云端引擎会自动带上鉴权。</>
            : (cloud?.billing_nodes
              ? <span style={{ color: 'var(--semi-color-warning)' }}>
                ⚠ 未配置 —— 选中的云端引擎会跑到一半失败。当前工作流里有 <b>{cloud.billing_nodes}</b> 个计费节点。
              </span>
              : '未配置。选了云端引擎再填。')}
          <br />
          {/* ⭐ 必须点破「不归这里管」的三件事，否则用户会拿它去填中转站 Key 或配音 Key，
              然后困惑「为什么填了还是失败」。 */}
          <span style={{ color: 'var(--semi-color-text-3)' }}>
            不适用：③ 直连中转站（用下方「生图 · OpenAI 兼容接口」）、
            配音（在「配音制作」页单独填）、生视频直连（需显式开启 vid_direct_enable）。
          </span>
        </div>
      </SectionCard>
      )}

      {/* ⭐ OpenAI 兼容生图接口（预留，含第三方中转）
          ⚠️ 与上面「云端 API 接口」是**两条独立的路**：
             上面那套 Key 交给 ComfyUI 的 partner/* 节点（走 Comfy 官方通道）；
             这里这套是「直连任何 OpenAI 兼容端点」，可填中转站。
          留空时完全不影响现有行为。 */}
      {/* gpt-image / 中转站：仅直连通道显示，避免 remote 时顶栏噪声 */}
      {showImg && imgChannel === 'direct' && (
      <SectionCard
        title="生图 · OpenAI 兼容接口"
        hint="P1-6 · 显式开启后走 stage=vid_direct"
        actions={(
          <>
            {imgDirty && <Tag color="orange">未保存</Tag>}
            <Tag color={imgDirect ? 'green' : (cloud?.img_api_ready ? 'amber' : 'grey')}>
              {imgDirect ? '直连已启用' : (cloud?.img_api_ready ? '已关直连' : '未配置')}
            </Tag>
          </>
        )}
      >
        <FieldGrid>
          <Field label="模型名" tip="如 gpt-image-1 / dall-e-3；中转站用自己的模型名。可下拉选择，也可手填">
            <ImgModelField
              value={String(settings.img_api_model ?? '')}
              onChange={(v) => setSetting('img_api_model', v)}
              channel="direct"
              base={String(settings.img_api_base ?? '')}
              apiKey={String(settings.img_api_key ?? '')}
              placeholder="gpt-image-1"
            />
          </Field>
          <Field
            label="直连出图比例"
            tip="区二直连与「生图测试」共用。空则回退厂商面板比例 / 成片竖横屏，默认 9:16"
          >
            <Select
              value={String(settings.img_aspect || '') || undefined}
              placeholder="默认 9:16（竖屏漫剧）"
              style={{ width: '100%' }}
              showClear
              optionList={[
                { label: '9:16 竖屏', value: '9:16' },
                { label: '16:9 横屏', value: '16:9' },
                { label: '1:1 方图', value: '1:1' },
                { label: '3:4', value: '3:4' },
                { label: '4:3', value: '4:3' },
                { label: '2:3', value: '2:3' },
                { label: '3:2', value: '3:2' },
              ]}
              onChange={(v) => setSetting('img_aspect', v == null ? '' : String(v))}
            />
          </Field>
          <Field
            label="直连显式像素"
            tip="可选。如 1024x1792；非空时覆盖上面的比例映射（需中转支持该档）"
          >
            <Input
              value={String(settings.img_direct_size ?? '')}
              onChange={(v) => setSetting('img_direct_size', v)}
              placeholder="留空=按比例映射"
            />
          </Field>
        </FieldGrid>
        <Collapse keepDOM style={{ marginTop: 8 }}>
          <Collapse.Panel header="高级 · 直连 base_url / API Key" itemKey="img-direct-adv">
            <FieldGrid>
              <Field
                label="接口地址 (base_url)"
                tip="如 https://api.openai.com/v1；第三方中转填它给你的地址。只写域名会自动补 /v1"
              >
                <Input
                  value={String(settings.img_api_base ?? '')}
                  onChange={(v) => setSetting('img_api_base', v)}
                  placeholder="https://api.openai.com/v1"
                />
              </Field>
              <Field label="API Key" tip="只存本机 data/settings.json，不会写进工作流">
                <Input
                  mode="password"
                  value={String(settings.img_api_key ?? '')}
                  onChange={(v) => setSetting('img_api_key', v)}
                  placeholder="sk-..."
                />
              </Field>
            </FieldGrid>
          </Collapse.Panel>
        </Collapse>

        <ApiProbeButton
          kind="img"
          base={String(settings.img_api_base ?? '')}
          apiKey={String(settings.img_api_key ?? '')}
          disabled={!String(settings.img_api_base ?? '').trim()
            || !String(settings.img_api_key ?? '').trim()}
          /* ⭐ 保存按钮必须和「测试连通」同一行：
             测试结果面板一展开就有 ~400px 高，放在面板之后会被推到屏幕外，
             用户填完 Key 根本看不到「保存」。 */
          extra={<SaveSettingsButton
            fields={IMG_FIELDS}
            hint="生图接口配置已保存"
            inline
            onChange={(s) => setImgDirty(s.changed)}
          />}
        />

        <div style={{
          marginTop: 10, fontSize: 12, lineHeight: 1.8,
          color: 'var(--semi-color-text-2)',
        }}>
          {imgChannel === 'direct'
            ? <span style={{ color: 'var(--semi-color-success)' }}>
                ✅ <b>当前通道</b>：区二逐镜出图会<b>直接调用这个端点</b>，
                不经过 ComfyUI，也<b>不消耗 Comfy 额度</b>。
              </span>
            : <span>
                这组配置<b>已保留</b>，随时可用：到上方「出图通道」选
                「③ 直连中转站」即可切换，不需要重填。
              </span>}
        </div>
      </SectionCard>
      )}

      {/* ⭐ 环境体检：让这份工作流「放哪台电脑都能用」的那一步。
          换机器时不该只丢一句 bad_combo —— 直接说清：哪个节点、
          缺什么文件、放哪个目录、影响哪些阶段、这台机器能换成什么。 */}
      <SectionCard
        title="环境体检（这台机器缺什么）"
        hint="检查工作流里写的模型/采样器等取值，在这台 ComfyUI 上是否真的存在"
        actions={(
          <>
            <Button loading={pfBusy} onClick={() => void runPreflight()}>
              {pf ? '重新体检' : '开始体检'}
            </Button>
            <Button theme="borderless" onClick={() => void exportChecklist()}>
              导出迁移清单
            </Button>
          </>
        )}
      >
        {pf?.gpu_warning && (
          <Banner type="warning" description={pf.gpu_warning} />
        )}
        {pf?.gpu && (
          <Text type="tertiary" size="small">本机显卡：{pf.gpu}</Text>
        )}
        {!pf ? (
          <Text type="tertiary" size="small">
            点「开始体检」扫一遍。它只读、不改工作流、不下载任何东西。
          </Text>
        ) : !pf.ok ? (
          <Text type="danger" size="small">{pf.error || '体检失败'}</Text>
        ) : (pf.missing_packs?.length || 0) + (pf.missing_core?.length || 0) + pf.missing.length === 0 ? (
          <Text size="small">
            ✅ 全部通过：插件齐全，检查了 {pf.checked} 处模型/参数取值，这个工作流在这台机器上可以直接跑。
          </Text>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {/* ⭐ 插件层必须排最前：缺插件时 ComfyUI 会把节点整块丢掉、
                连线全断，用户看到的是一张残缺的图，比缺模型更难定位。 */}
            {(pf.missing_packs || []).length > 0 && (
              <>
                <Text size="small">
                  <b>缺插件 {pf.missing_packs!.length} 个</b>（不装的话工作流里这些节点会直接消失）：
                </Text>
                {pf.missing_packs!.map((pk) => (
                  <div
                    key={pk.pack}
                    style={{
                      padding: '6px 8px',
                      borderRadius: 4,
                      background: 'var(--semi-color-danger-light-default)',
                      fontSize: 12,
                      lineHeight: 1.7,
                    }}
                  >
                    <div>
                      <b>{pk.pack}</b> · {pk.label}
                      {pk.partial ? '（部分节点已装）' : ''}
                    </div>
                    <div>缺：<code className="drama-mono">{pk.missing_types.join(', ')}</code></div>
                    <div>怎么装：{pk.install}</div>
                  </div>
                ))}
              </>
            )}
            {(pf.missing_core || []).length > 0 && (
              <>
                <Text size="small">
                  <b>ComfyUI 版本偏旧</b>（这些是自带的，不是插件）：
                </Text>
                {(pf.missing_core || []).map((c) => (
                  <div key={c.type} style={{ padding: '4px 8px', fontSize: 12 }}>
                    <code className="drama-mono">{c.type}</code> → 需要 {c.hint}
                  </div>
                ))}
              </>
            )}
            {pf.missing.length > 0 && (
            <Text size="small">
              检查了 {pf.checked} 处，有 <b>{pf.missing.length}</b> 处模型/参数这台机器上没有：
            </Text>
            )}
            {pf.missing.map((m) => (
              <div
                key={`${m.node}-${m.field}`}
                style={{
                  padding: '6px 8px',
                  borderRadius: 4,
                  background: 'var(--semi-color-fill-0)',
                  fontSize: 12,
                  lineHeight: 1.7,
                }}
              >
                <div>
                  <b>#{m.node}</b> {m.type}
                  {m.title ? `（${m.title}）` : ''} · <code className="drama-mono">{m.field}</code>
                  {' = '}
                  <code className="drama-mono" style={{ color: 'var(--semi-color-danger)' }}>{m.value}</code>
                </div>
                {m.dir ? <div>放到：<code className="drama-mono">{m.dir}</code></div> : null}
                {m.stages?.length ? (
                  <div>影响阶段：<b>{m.stages.join(' / ')}</b>{m.stages.length === 1 ? '' : '（全部）'}</div>
                ) : null}
                {m.alternatives?.length ? (
                  <div style={{ color: 'var(--semi-color-text-2)' }}>
                    这台机器上可替代：{m.alternatives.slice(0, 3).join('、')}
                  </div>
                ) : null}
              </div>
            ))}
            <Text type="tertiary" size="small">
              两选一：把文件装进对应目录；或者在上面的「生视频模型」里换成这台机器已有的。
            </Text>
          </div>
        )}
      </SectionCard>

      {/* ⭐⭐ 生视频模型三件套：**可配置**，不写死在工作流里。
          ⚠️ 之前 UNETLoader / CLIPLoader / VAELoader 的取值是硬编码在
             工作流 JSON 里的（wan2.2_ti2v_5B / umt5_xxl / wan2.2_vae）。
             换一台没有这套模型的机器，i2v 直接报 bad_combo，而界面上
             **没有任何地方能改** —— 只能手改 JSON。
          选项来自这台 ComfyUI 的真实文件列表（拉不到就空着，不会让你选到
          不存在的模型）；留空＝保持工作流原值，不强制覆盖。 */}
      {showVid && (
      <SectionCard
        title="生视频模型（本机 / 云机 ComfyUI）"
        hint="Wan 静转动三件套；留空则用工作流里写的值"
        actions={(
          <Tag color={(P?.unet_opts?.length || 0) > 0 ? 'green' : 'orange'}>
            {(P?.unet_opts?.length || 0) > 0 ? '已读取模型列表' : '未连上 ComfyUI'}
          </Tag>
        )}
      >
        <FieldGrid>
          <Field label="UNet（主模型）" tip="来自 ComfyUI 的 diffusion_models / unet 目录">
            <Select
              value={String(settings.vid_unet ?? '') || undefined}
              onChange={(v) => setSetting('vid_unet', v ?? '')}
              style={{ width: '100%' }}
              placeholder={P?.unet_opts?.length ? '不覆盖（用工作流里的值）' : '未从 ComfyUI 取到'}
              filter
              showClear
              optionList={(P?.unet_opts || []).map((v) => ({ label: v, value: v }))}
            />
          </Field>
          <Field label="文本编码器 CLIP" tip="Wan 系列配 umt5-xxl">
            <Select
              value={String(settings.vid_clip ?? '') || undefined}
              onChange={(v) => setSetting('vid_clip', v ?? '')}
              style={{ width: '100%' }}
              placeholder={P?.clip_opts?.length ? '不覆盖（用工作流里的值）' : '未从 ComfyUI 取到'}
              filter
              showClear
              optionList={(P?.clip_opts || []).map((v) => ({ label: v, value: v }))}
            />
          </Field>
          <Field
            label="静转动走哪条链路"
            tip="1 = Wan2.2-5B（要 Wan 三件套，画质好但模型大）／2 = LTX 草稿（只要 LTX 模型，本机已有）"
          >
            <Select
              value={String(settings.vid_local_engine ?? 1)}
              onChange={(v) => setSetting('vid_local_engine', Number(v))}
              style={{ width: '100%' }}
              optionList={[
                { label: '1 · Wan2.2-5B（需要 Wan 三件套）', value: '1' },
                { label: '2 · LTX 草稿（只需 LTX 模型）', value: '2' },
              ]}
            />
          </Field>
          <Field label="VAE" tip="留空＝用工作流里写的值">
            <Select
              value={String(settings.vid_vae ?? '') || undefined}
              onChange={(v) => setSetting('vid_vae', v ?? '')}
              style={{ width: '100%' }}
              placeholder={P?.vae_opts?.length ? '不覆盖（用工作流里的值）' : '未从 ComfyUI 取到'}
              filter
              showClear
              optionList={(P?.vae_opts || []).map((v) => ({ label: v, value: v }))}
            />
          </Field>
        </FieldGrid>
      </SectionCard>
      )}

      {/* ⭐ OpenAI 兼容生视频接口（预留，含第三方中转） */}
      {/* vid_direct 术语收进本卡；仅直连生视频时显示 */}
      {showVid && (String(settings.video_channel || '') === 'vid_direct' || Boolean(settings.vid_direct_enable)) && (
      <SectionCard
        title="生视频 · OpenAI 兼容接口"
        hint="直连中转 · base_url / Key 在此填写"
        actions={(
          <>
            {vidDirty && <Tag color="orange">未保存</Tag>}
            {/* P1-6：vid_direct = enable 开关 ∧ 配置齐；未开不得显示已启用 */}
            <Tag color={cloud?.vid_direct ? 'green' : 'grey'}>
              {cloud?.vid_direct ? '已启用' : (cloud?.vid_api_ready ? '已填齐·未开启' : '未配置')}
            </Tag>
          </>
        )}
      >
        <FieldGrid>
          <Field
            label="接口地址 (base_url)"
            tip="如 https://api.openai.com/v1；第三方中转填它给你的地址。只写域名会自动补 /v1"
          >
            <Input
              value={String(settings.vid_api_base ?? '')}
              onChange={(v) => setSetting('vid_api_base', v)}
              placeholder="https://api.openai.com/v1"
            />
          </Field>
          <Field label="API Key" tip="只存本机 data/settings.json，不会写进工作流">
            <Input
              mode="password"
              value={String(settings.vid_api_key ?? '')}
              onChange={(v) => setSetting('vid_api_key', v)}
              placeholder="sk-..."
            />
          </Field>
          <Field label="模型名" tip="如 sora-2；中转站用自己的模型名">
            <Input
              value={String(settings.vid_api_model ?? '')}
              onChange={(v) => setSetting('vid_api_model', v)}
              placeholder="sora-2"
            />
          </Field>
        </FieldGrid>

        <div style={{ marginBottom: 10, display: 'flex', alignItems: 'center', gap: 10 }}>
          <Text size="small">启用生视频直连（stage=vid_direct）</Text>
          <Switch
            checked={Boolean(settings.vid_direct_enable)}
            onChange={(v) => setSetting('vid_direct_enable', v)}
          />
        </div>

        <ApiProbeButton
          kind="vid"
          base={String(settings.vid_api_base ?? '')}
          apiKey={String(settings.vid_api_key ?? '')}
          disabled={!String(settings.vid_api_base ?? '').trim()
            || !String(settings.vid_api_key ?? '').trim()}
          extra={<SaveSettingsButton
            fields={VID_FIELDS}
            hint="生视频接口配置已保存"
            inline
            onChange={(s) => setVidDirty(s.changed)}
          />}
        />

        {/* ⭐ 明确说清「填了也不会生效」——
            用户最怕的就是「填了一堆、结果没用上还不告诉我」。 */}
        <div style={{
          marginTop: 10, padding: '8px 10px', borderRadius: 4, fontSize: 12, lineHeight: 1.8,
          background: 'var(--semi-color-fill-0)',
          color: 'var(--semi-color-text-1)',
        }}>
          <b>P1-6：直连需显式开启，并跑 stage=vid_direct（不经 Comfy）。</b>
          <br />
          默认仍走下方「静转动 / 文生 / 参考生」Comfy 引擎。异步-only 中转会诚实失败并提示厂商协议依赖。
          <br />
        </div>
      </SectionCard>
      )}

      {/* ── 出图 ── */}
      {showImg && (
      <SectionCard
        title="出图"
        hint="日常：出图通道 + 画面风格包（≠题材）；其余收在「高级」"
        actions={(
          /* ⭐ 选着「云服务器」但地址指向本机时，标签必须变成警告色并改写文案。
             否则标签写着「云服务器 ComfyUI」、实际在本机 CPU 上跑，
             用户会一直以为云端在干活（不报错，只是卡住）。 */
          imgChannel === 'remote' && isLocalHostUrl(String(settings.comfy_url ?? ''))
            ? <Tag color="red">云服务器 · 地址是本机 ⚠</Tag>
            : (
              <Tag color={imgChannel === 'direct' ? 'green' : imgChannel === 'local' ? 'orange' : 'blue'}>
                {CHANNEL_LABEL[imgChannel]}
              </Tag>
            )
        )}
      >
        {isMissing('image_local') && (
          <Banner
            type="danger"
            description="⚠ 工作流里找不到「出图本地⇄云端」开关 —— 界面上的选择不会写进工作流，实际会按工作流默认值执行，可能直接消耗云端额度。"
            style={{ marginBottom: 12 }}
          />
        )}

        {/* ⭐ 出图通道：四选一，而不是「一个开关 + 一个备用开关」。
            旧写法有两个布尔开关，四种组合里有一种没意义，用户根本猜不出
            当前走哪条；而且「直连 / 本地 / 云端」三者互斥，用单选最贴事实。
            三个选项的配置**各自独立保存**（ckpt / img_api_*），
            切走再切回来，原来填的值都还在 —— 这就是「预留 1 和 2」。 */}
        <FieldGrid>
          <Field
            label="出图通道"
            tip="按需选择，不写死：本机 Checkpoint / 直连中转站 / 仙宫云 remote / Comfy 云端 / 豆包。切换不清空其它通道配置；云端验收时再手动选 remote 即可。"
          >
            <Select
              value={imgChannel}
              onChange={(v) => {
                const raw = String(v);
                const { channel: next, warn } = resolveImgChannelSelect(raw, channelReady);
                setSetting('img_channel', next);
                if (warn) say(warn, 'warn', 8000);
                if (next === 'remote' && !settings.video_local) {
                  setSetting('video_local', true);
                }
              }}
              style={{ width: '100%' }}
              optionList={[
                {
                  value: 'cloud',
                  label: channelReady.cloud
                    ? '① ComfyUI 云端厂商（Gemini / Krea / Flux …）'
                    : '① ComfyUI 云端厂商（未填 Comfy 账号 Key，暂不可用）',
                },
                {
                  value: 'local',
                  label: channelReady.local
                    ? '② 本地 Checkpoint（不花钱，CPU 上较慢）'
                    : '② 本地 Checkpoint（未选模型，暂不可用）',
                },
                {
                  value: 'direct',
                  label: channelReady.direct
                    ? '③ 直连中转站（不扣 Comfy 额度）'
                    : '③ 直连中转站（未填齐配置，暂不可用）',
                },
                {
                  value: 'doubao',
                  label: channelReady.doubao
                    ? '⑤ 豆包 Seedream（火山方舟，不扣 Comfy 额度）'
                    : '⑤ 豆包 Seedream（未填 ARK Key，暂不可用）',
                },
                {
                  value: 'remote',
                  label: channelReady.remote
                    ? '④ 云服务器 ComfyUI（自己租的 GPU，不扣 Comfy 额度）'
                    : '④ 云服务器 ComfyUI（未填 ComfyUI 地址，暂不可用）',
                },
                {
                  value: 'jimeng',
                  label: channelReady.jimeng
                    ? '⑥ 即梦官方（火山视觉，不扣 Comfy 额度）'
                    : '⑥ 即梦官方（未填 AK/SK，暂不可用）',
                },
                {
                  value: 'liblib',
                  label: channelReady.liblib
                    ? '⑦ LiblibAI（OpenAPI，不扣 Comfy 额度）'
                    : '⑦ LiblibAI（未填 AK/SK，暂不可用）',
                },
                {
                  value: 'qwen_image',
                  label: channelReady.qwen_image
                    ? '⑧ Qwen-Image 2.1（百炼 / 本地开源）'
                    : '⑧ Qwen-Image 2.1（未填 Key / 本地地址）',
                },
              ]}
            />
          </Field>
          {/* ⭐ 中转失败 → 本地兜底。方案 C 的落点：
              优先走中转（快、中文原生），中转挂了（欠费/网络）再退回本地 CPU。
              ⚠️ 只兜底到**本地**，不兜底到云端 —— 云端会真扣 Comfy 额度，
                 没经用户同意就切过去属于「偷偷花钱」。
              ⚠️ 默认关：出图方式被悄悄换掉会让人困惑，必须用户显式同意。 */}
          {imgDirect && (
            <Field
              label="中转失败时用本地兜底"
              tip="打开后：中转报错（如余额不足）会自动改用本机 CPU 出图。只烧 CPU，不花钱，但很慢（约 10 分钟/镜）。"
            >
              <Switch
                checked={!!settings.img_fallback_local}
                onChange={(v) => setSetting('img_fallback_local', v)}
              />
            </Field>
          )}
        </FieldGrid>

        {/* 通道状态一句话说明 —— 用户最想知道的是「会不会花钱」。 */}
        <div style={{
          marginTop: 10, fontSize: 12, lineHeight: 1.8,
          color: 'var(--semi-color-text-2)',
        }}>
          {imgChannel === 'cloud' && (
            <span style={{ color: 'var(--semi-color-warning)' }}>
              ⚠ 走 ComfyUI 云端厂商：<b>会消耗 Comfy 额度</b>，
              跑之前会弹成本确认。
            </span>
          )}
          {imgChannel === 'cloud' && !channelReady.cloud && (
            <div style={{ color: 'var(--semi-color-danger)', marginTop: 4 }}>
              ⚠ 还没填 <b>Comfy 账号 Key / Token</b> —— Krea、Gemini 这些云端节点
              会在执行时报鉴权失败。请到页面顶部的云端账号区填写，
              或改选「② 本地 Checkpoint」。
            </div>
          )}
          {imgChannel === 'local' && (
            <span>
              ✅ 走本地 Checkpoint：<b>不消耗 Comfy 额度</b>，
              但占用本机算力（本机 CUDA 不可用时用 CPU 采样，很慢）。
            </span>
          )}
          {imgChannel === 'direct' && (
            <span style={{ color: 'var(--semi-color-success)' }}>
              ✅ 走直连中转站：<b>不经过 ComfyUI，也不消耗 Comfy 额度</b>，
              直接调用下方「生图 · OpenAI 兼容接口」里填的地址。
            </span>
          )}
          {imgChannel === 'direct' && !channelReady.direct && (
            <div style={{ color: 'var(--semi-color-danger)', marginTop: 4 }}>
              ⚠ 直连配置还没填齐（需同时有接口地址、API Key、中转模型名）。
              缺任何一项都不会改走 ComfyUI / 仙宫云，出图会被拦住。
              上方厂商档位（如 Nano Banana / Seedream）不是中转模型名；请到下方「生图 · OpenAI 兼容接口」补上并保存。
            </div>
          )}
          {imgChannel === 'local' && !channelReady.local && (
            <div style={{ color: 'var(--semi-color-danger)', marginTop: 4 }}>
              ⚠ 还没选本地 Checkpoint，请先在下方选一个模型。
            </div>
          )}
          {imgChannel === 'doubao' && (
        <Banner type="info" description="出图走火山方舟 Seedream；不扣 Comfy 额度，按方舟计费。" />
      )}
      {imgChannel === 'jimeng' && (
        <Banner type="info" description="出图走即梦官方；不扣 Comfy 额度；缺 AK/SK 明确报错，不静默改道。" />
      )}
      {imgChannel === 'jimeng' && !channelReady.jimeng && (
        <Banner type="warning" description="还没填即梦 AccessKey / SecretKey — 请到下方「即梦官方」卡片或全局设置填写。" />
      )}
      {imgChannel === 'liblib' && (
        <Banner type="info" description="出图走 LiblibAI OpenAPI（HMAC-SHA1）；不扣 Comfy 额度；缺 AK/SK 明确报错，不静默改道。" />
      )}
      {imgChannel === 'liblib' && !channelReady.liblib && (
        <Banner type="warning" description="还没填 Liblib AccessKey / SecretKey — 请到下方「LiblibAI 官方」卡片或全局设置填写。" />
      )}
      {imgChannel === 'qwen_image' && (
        <Banner type="info" description="出图走 Qwen-Image 2.1（百炼同步 DashScope，默认 dashscope.aliyuncs.com；也可填本地开源服务）。图生图挂人物定妆照 + 无人场景参考，最多 10 张。prompt_extend 默认关闭，避免改写破坏五条铁律。缺 Key / 本地地址时明确报错，不改道。" />
      )}
      {imgChannel === 'qwen_image' && !channelReady.qwen_image && (
        <Banner type="warning" description="还没填百炼 API Key 或本地服务地址 — 请到下方「Qwen-Image 2.1」卡片填写。" />
      )}

      {(imgChannel === 'doubao') && (
      <SectionCard title="豆包 / 火山方舟" hint="Seedream 出图 · Seedance 生视频 · 可与仙宫云按需切换">
        <Field label="ARK API Key" tip="控制台 API Key 管理；密码框，不进日志">
          <Input
            mode="password"
            value={String(settings.doubao_api_key ?? '')}
            onChange={(v) => setSetting('doubao_api_key', v)}
            placeholder="粘贴 ARK API Key"
          />
        </Field>
        <Field label="Base URL" tip="默认 https://ark.cn-beijing.volces.com/api/v3">
          <Input
            value={String(settings.doubao_base_url ?? '')}
            onChange={(v) => setSetting('doubao_base_url', v)}
            placeholder="https://ark.cn-beijing.volces.com/api/v3"
          />
        </Field>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8 }}>
          <Field label="文本模型">
            <Input value={String(settings.doubao_llm_model ?? '')}
              onChange={(v) => setSetting('doubao_llm_model', v)} />
          </Field>
          <Field label="出图模型" tip="Seedream 推理接入点；可下拉或手填 ep-…">
            <ImgModelField
              value={String(settings.doubao_img_model ?? '')}
              onChange={(v) => setSetting('doubao_img_model', v)}
              channel="doubao"
              base={String(settings.doubao_base_url ?? '')}
              apiKey={String(settings.doubao_api_key ?? '')}
              placeholder="ep-…"
            />
          </Field>
          <Field label="视频模型">
            <Input value={String(settings.doubao_vid_model ?? '')}
              onChange={(v) => setSetting('doubao_vid_model', v)} />
          </Field>
        </div>
        {!!String(settings.doubao_api_key ?? '').trim()
          && (!String(settings.doubao_img_model ?? '').trim()
            || !String(settings.doubao_vid_model ?? '').trim()) && (
          <Banner
            type="warning"
            description="接入点 ID 还是空的：到火山方舟控制台 → 在线推理 → 创建推理接入点，把 ep-… 分别填到「出图模型」和「视频模型」。不填会在出图时报 InvalidEndpoint。"
          />
        )}
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 6 }}>
          <Switch
            checked={!!settings.doubao_dry_run}
            onChange={(v) => setSetting('doubao_dry_run', v)}
          />
          <Text size="small">干跑（不发付费请求，冒烟用）</Text>
          <Tag color={channelReady.doubao ? 'green' : 'amber'}>
            {channelReady.doubao ? 'Key 已填' : '缺 Key'}
          </Tag>
        </div>
        <SaveSettingsButton
          fields={['doubao_api_key','doubao_base_url','doubao_llm_model','doubao_img_model','doubao_vid_model','doubao_dry_run','img_channel','video_channel']}
          hint="豆包配置已保存"
        />
      </SectionCard>
      )}

      {(imgChannel === 'jimeng') && (
      <SectionCard title="即梦官方（火山视觉）" hint="文生图 jimeng_t2i_v40 / 图生视频可配 req_key；缺 AK/SK 不静默改道">
        <SaveSettingsButton
          fields={JIMENG_FIELDS}
          hint="即梦配置已保存"
        />
      </SectionCard>
      )}

      {(imgChannel === 'liblib') && (
      <SectionCard title="LiblibAI 官方" hint="OpenAPI HMAC-SHA1 · text2img / img2img / status；缺 AK/SK 不静默改道">
        <div style={{ marginBottom: 8 }}>
          <Tag color={channelReady.liblib ? 'green' : 'amber'}>
            {channelReady.liblib ? 'Key 已填' : '缺 Key'}
          </Tag>
        </div>
        <SaveSettingsButton
          fields={LIBLIB_FIELDS}
          hint="Liblib 配置已保存"
        />
      </SectionCard>
      )}
      {(imgChannel === 'qwen_image') && (
      <SectionCard title="Qwen-Image 2.1" hint="官方百炼默认 qwen-image-2.1-turbo；图生图最多 10 张参考。不自动下载权重。">
        <Field label="百炼 API Key" tip="qwen_img_api_key">
          <Input mode="password" value={String(settings.qwen_img_api_key ?? '')}
            onChange={(v) => setSetting('qwen_img_api_key', v)}
            placeholder={String(settings.qwen_img_api_key ?? '').trim() ? '已设置' : 'Bearer Key'} />
        </Field>
        <Field label="接口地址" tip="qwen_img_base_url">
          <Input value={String(settings.qwen_img_base_url ?? '')}
            onChange={(v) => setSetting('qwen_img_base_url', v)}
            placeholder="https://dashscope.aliyuncs.com" />
        </Field>
        <Field label="模型" tip="qwen_img_model">
          <Select value={String(settings.qwen_img_model || 'qwen-image-2.1-turbo')} style={{ width: '100%' }}
            optionList={[
              { value: 'qwen-image-2.1-turbo', label: 'qwen-image-2.1-turbo（默认，性价比最优）' },
              { value: 'qwen-image-2.1-pro', label: 'qwen-image-2.1-pro（图生图最多 10 张）' },
            ]}
            onChange={(v) => setSetting('qwen_img_model', String(v || 'qwen-image-2.1-turbo'))} />
        </Field>
        <Field label="协议" tip="qwen_img_protocol">
          <Select value={String(settings.qwen_img_protocol || 'dashscope')} style={{ width: '100%' }}
            optionList={[
              { value: 'dashscope', label: 'DashScope 同步（推荐）' },
              { value: 'openai', label: 'OpenAI 兼容' },
            ]}
            onChange={(v) => setSetting('qwen_img_protocol', String(v || 'dashscope'))} />
        </Field>
        <Field label="本地服务地址" tip="qwen_img_local_endpoint">
          <Input value={String(settings.qwen_img_local_endpoint ?? '')}
            onChange={(v) => setSetting('qwen_img_local_endpoint', v)}
            placeholder="可选，不自动下载权重" />
        </Field>
        <SaveSettingsButton
          fields={QWEN_IMG_FIELDS}
          hint="Qwen-Image 2.1 配置已保存"
        />
      </SectionCard>
      )}

      {imgChannel === 'remote' && (
            isLocalHostUrl(String(settings.comfy_url ?? ''))
              ? <span style={{ color: 'var(--semi-color-danger)' }}>
                  ⚠ 走的是<b>本机 ComfyUI</b>（地址填成了 127.0.0.1）——
                  不是云服务器，也不会用到远端 GPU。见下方地址栏的说明。
                </span>
              : <span style={{ color: 'var(--semi-color-success)' }}>
                  ✅ 走云服务器 ComfyUI：<b>不消耗 Comfy 额度</b>，
                  用的是你自己租的 GPU（按开机时长计费，记得用完关机）。
                </span>
          )}
          {/* ⭐ 后端裁决给出的原因必须显示出来。
              以前这个字段只存在接口里、界面从不渲染 ——
              于是「选了 A 实际跑 B」这类问题用户永远看不到（真实踩过）。 */}
          {String(cloud?.img_channel_fallback ?? '').trim() && (
            <div style={{ color: 'var(--semi-color-warning)', marginTop: 4 }}>
              ⚠ {String(cloud?.img_channel_fallback)}
            </div>
          )}
          {imgChannel === 'remote' && !channelReady.remote && (
            <div style={{ color: 'var(--semi-color-danger)', marginTop: 4 }}>
              ⚠ 还没填云服务器的 <b>ComfyUI 地址</b> —— 请到「云服务器」页开机后，
              把 Jupyter / 端口映射给出的地址填到下面。
            </div>
          )}
          {/* ⭐ 中转失败兜底：只允许回落**本地**（烧 CPU 不花钱）。
              不提供「回落云端」—— 那会真扣 Comfy 额度，必须用户自己切通道。 */}
          {imgChannel === 'direct' && (
            <div style={{ marginTop: 8 }}>
              <Checkbox
                checked={!!settings.img_fallback_local}
                onChange={(e) => setSetting('img_fallback_local', e.target.checked)}
              >
                中转失败时用本地兜底出图
              </Checkbox>
              <div style={{ fontSize: 12, color: 'var(--semi-color-text-2)', marginTop: 2 }}>
                只烧本机 CPU、不花钱；本机没有 GPU 时会很慢（约 10 分钟/镜）。
                关闭时中转失败就停下，不会擅自换通道。
              </div>
            </div>
          )}
        </div>

        {/* 三个通道的配置区**同时保留**，只显示当前选中的那个。
            没选中的不渲染，但值一直在 settings 里，切回来即可用。 */}
        {imgChannel === 'cloud' && imgGroup && <VendorPanel group={imgGroup} />}

        {imageLocal && (
          <>
            {/* 主路径：风格包（通道已在上方）。云服务器 URL / Checkpoint 等收入「高级」。 */}
            <FieldGrid>
              <Field
                label="画面风格包（A档·漫剧视觉）"
                tip="漫剧画面风格（style_pack），与「题材」无关。切换同步 ckpt / LoRA / trigger / i2v。题材请到剧本与设定。"
              >
                <Select
                  value={String(settings.style_pack ?? '') || undefined}
                  onChange={(v) => {
                    const name = String(v ?? '');
                    setSetting('style_pack', name);
                    const fromPresets = (P?.style_pack_detail || {})[name] as
                      | { ckpt?: string; lora?: string; lora_strength?: number; trigger?: string; i2v_engine?: string; style_preset_ui?: string; loras?: { name?: string; strength?: number; trigger?: string }[] }
                      | undefined;
                    const fromBoot = ((boot as { style_pack_detail?: Record<string, typeof fromPresets> } | null)
                      ?.style_pack_detail || {})[name];
                    const detail = fromPresets || fromBoot;
                    const packLoras = Array.isArray(detail?.loras) ? detail!.loras! : [];
                    const loraName = detail?.lora
                      || packLoras[0]?.name
                      || '';
                    const loraSt = detail?.lora_strength
                      ?? packLoras[0]?.strength;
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
                    // 画面风格 SSOT：换包时同步自由字段 style，避免与旧国漫/他包 trigger 叠味
                    const trig = String(detail?.trigger || '').trim();
                    if (trig) setSetting('style', trig);
                  const presetUi = String((detail as { style_preset_ui?: string } | undefined)?.style_preset_ui || '').trim();
                  if (presetUi) setSetting('style_preset', presetUi);
                  }}
                  style={{ width: '100%' }}
                  placeholder="选择画面风格包（不是题材）"
                  optionList={(P?.style_packs || boot?.style_packs || ['日系赛璐璐', '韩式条漫风', '韩式暗黑复仇风', '国漫厚涂写实', '工笔重彩国风', '水墨国风', '港漫硬派', '90年代复古少女漫', '美式超英风', '暗黑哥特漫', 'NPR三渲二卡通渲染', '影视级全3D', 'Q版三头身', '像素漫风', '矢量扁平风', '蜡笔手绘风', '赛博霓虹风', '波普美式', '蒸汽朋克', '皮影剪纸风', '黑白线稿极简风', '双色套印风', '半真人写实漫', '胶片复古风']).map((v: string) => ({
                    label: v,
                    value: v,
                  }))}
                />
              </Field>
              {(() => {
                const packName = String(settings.style_pack || '');
                const detail = packName
                  ? ((P?.style_pack_detail || {})[packName]
                    || ((boot as { style_pack_detail?: Record<string, unknown> } | null)?.style_pack_detail || {})[packName]) as
                    | { trigger?: string; lora?: string; lora_strength?: number; loras?: { name?: string; strength?: number; trigger?: string }[] }
                    | undefined
                  : undefined;
                const fromSetting = Array.isArray(settings.style_loras) ? (settings.style_loras as { name?: string; strength?: number; trigger?: string }[]) : [];
                const fromDetail = Array.isArray(detail?.loras) ? detail!.loras! : [];
                const rows = (fromSetting.length ? fromSetting : fromDetail).filter((x) => String(x?.name || '').trim());
                const trigFromRows = rows.map((x) => String(x?.trigger || '').trim()).filter(Boolean);
                const triggerText = String(detail?.trigger || '').trim()
                  || (trigFromRows.length ? Array.from(new Set(trigFromRows)).join(', ') : '');
                const primary = String(settings.style_lora || '').trim() || String(detail?.lora || rows[0]?.name || '');
                if (!packName && !primary && !rows.length && !triggerText) return null;
                return (
                  <div style={{
                    fontSize: 12, color: 'var(--semi-color-text-2)', marginTop: -4, marginBottom: 10,
                    padding: '8px 10px', borderRadius: 4, background: 'var(--semi-color-fill-0)', lineHeight: 1.7,
                  }}>
                    {triggerText ? (
                      <div>
                        <b style={{ color: 'var(--semi-color-text-1)' }}>Trigger</b>
                        {'　'}
                        <code className="drama-mono">{triggerText}</code>
                      </div>
                    ) : null}
                    {primary ? (
                      <div>
                        主 LoRA（运行时注入）
                        {'　'}
                        <code className="drama-mono">{primary}</code>
                        {settings.style_lora_strength != null ? <>　·　强度 {String(settings.style_lora_strength)}</> : null}
                      </div>
                    ) : null}
                    {rows.length ? (
                      <div style={{ marginTop: 4 }}>
                        <div style={{ color: 'var(--semi-color-text-1)', marginBottom: 2 }}>
                          托管 LoRA 列表{rows.length > 1 ? `（${rows.length}）` : ''}
                          <span style={{ opacity: 0.75 }}> — 只读；第 2+ 条待多 LoraLoader 支持</span>
                        </div>
                        <ul style={{ margin: 0, paddingLeft: 18 }}>
                          {rows.map((row, i) => (
                            <li key={`${row.name}-${i}`}>
                              <code className="drama-mono">{String(row.name)}</code>
                              {row.strength != null ? <>　·　强度 {String(row.strength)}</> : null}
                              {String(row.trigger || '').trim() ? (
                                <>　·　trigger <code className="drama-mono">{String(row.trigger)}</code></>
                              ) : null}
                              {i === 0 ? <span style={{ opacity: 0.7 }}>　(主)</span> : null}
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                  </div>
                );
              })()}
            </FieldGrid>

            {/* remote 且地址指本机：主路径也要警告（不必先展开高级） */}
            {imgChannel === 'remote' && isLocalHostUrl(String(settings.comfy_url ?? '')) && (
              <div style={{
                marginTop: 8, marginBottom: 8, padding: '8px 10px', borderRadius: 4,
                background: 'var(--semi-color-danger-light-default)',
                fontSize: 12, lineHeight: 1.8,
              }}>
                <b style={{ color: 'var(--semi-color-danger)' }}>
                  ⚠ 云服务器 ComfyUI 地址指向本机，不是远端。
                </b>
                <br />
                <code className="drama-mono">{String(settings.comfy_url)}</code> 就是这台电脑。
                请到下方「高级」改正为公网地址，或改选出图通道。
              </div>
            )}

            <Collapse keepDOM style={{ marginTop: 8 }}>
              <Collapse.Panel
                header="高级"
                itemKey="img-local-advanced"
              >
                <div style={{ fontSize: 12, color: 'var(--semi-color-text-2)', marginBottom: 10, lineHeight: 1.7 }}>
                  日常只用上方「出图通道 + A档风格包」。此处含 Comfy 地址 / Checkpoint / 采样、
                  一致性·ControlNet、图像编辑引擎；不删工作流节点。
                </div>
                {imgChannel === 'remote' && (
                  <div style={{ marginBottom: 12 }}>
                    <FieldGrid>
                      <Field
                        label="云服务器 ComfyUI 地址"
                        tip="仙宫云实例开机后，把 ComfyUI 的访问地址填这里，例如 http://1.2.3.4:8188。必须是这台机器上真的跑着 ComfyUI。也可在「云服务器」页管理。"
                      >
                        <Input
                          value={String(settings.comfy_url ?? '')}
                          onChange={(v) => setSetting('comfy_url', v)}
                          placeholder="http://1.2.3.4:8188"
                        />
                      </Field>
                    </FieldGrid>
                    {isLocalHostUrl(String(settings.comfy_url ?? '')) ? (
                      <div style={{
                        marginTop: 8, padding: '8px 10px', borderRadius: 4,
                        background: 'var(--semi-color-danger-light-default)',
                        fontSize: 12, lineHeight: 1.8,
                      }}>
                        <b style={{ color: 'var(--semi-color-danger)' }}>
                          ⚠ 这个地址指向本机，不是云服务器。
                        </b>
                        <br />
                        <code className="drama-mono">{String(settings.comfy_url)}</code> 就是这台电脑。
                        现在虽然选着「云服务器 ComfyUI」，实际仍在本机 CPU 上出图
                        —— 慢到几乎卡死，而且不会报错。
                        <br />
                        → 填云服务器实例的<b>公网地址</b>（如 <code className="drama-mono">http://1.2.3.4:8188</code>），
                        或改选「③ 直连中转站」。
                      </div>
                    ) : (
                      <div style={{ fontSize: 12, color: 'var(--semi-color-text-2)', marginTop: 6 }}>
                        模型列表来自这台远端 ComfyUI —— 没连上之前下面的 Checkpoint 下拉会是空的。
                      </div>
                    )}
                  </div>
                )}
                <FieldGrid>
                  <Field
                    label={imgChannel === 'remote' ? 'Checkpoint（远端机器上的）' : '本地 Checkpoint'}
                    tip={imgChannel === 'remote'
                      ? '来自云服务器上的 ComfyUI。列表为空说明还没连上远端 —— 先确认地址和端口映射。风格包切换通常会同步 ckpt。'
                      : '只列可出图的模型（视频模型会直接失败，已过滤）。风格包切换通常会同步 ckpt。'}
                  >
                    <Select
                      value={String(settings.ckpt ?? '') || undefined}
                      onChange={(v) => setSetting('ckpt', v)}
                      style={{ width: '100%' }}
                      placeholder="选择 checkpoint"
                      filter
                      optionList={ckptOpts.map((o) => ({ label: o.label, value: o.value }))}
                    />
                  </Field>
                  <Field
                    label="采样步数"
                    tip="越少越快。SDXL 蒸馏/动漫模型 12 步通常够用"
                  >
                    <InputNumber
                      value={settings.img_steps == null ? undefined : Number(settings.img_steps)}
                      onChange={(v) => setSetting('img_steps', v ?? null)}
                      min={4} max={60} step={1}
                      style={{ width: '100%' }}
                      placeholder="12"
                    />
                  </Field>
                  <Field
                    label="像素量（MP）"
                    tip="越小越快。⚠ 本机是纯 CPU，这是头号瓶颈"
                  >
                    <InputNumber
                      value={settings.img_megapixels == null ? undefined : Number(settings.img_megapixels)}
                      onChange={(v) => setSetting('img_megapixels', v ?? null)}
                      min={0.2} max={2} step={0.1}
                      style={{ width: '100%' }}
                      placeholder="0.5"
                    />
                  </Field>
                </FieldGrid>

                <div style={{
                  marginTop: 12, padding: '10px 12px', borderRadius: 4, fontSize: 12.5,
                  lineHeight: 1.9,
                  background: speed?.heavy
                    ? 'var(--semi-color-danger-light-default)'
                    : 'var(--semi-color-fill-0)',
                }}>
                  {speed ? (
                    <>
                      预计输出 <b>{speed.w}×{speed.h}</b>　·　
                      约 <b>{speed.fmt(speed.perStep)}/步</b>　·　
                      单镜约 <b>{speed.fmt(speed.shot)}</b>
                      {speed.total ? <>　·　全部 {speed.nShots} 镜约 <b>{speed.fmt(speed.total)}</b></> : null}
                      <br />
                      <span style={{ color: 'var(--semi-color-text-3)' }}>
                        按本机（无 GPU / CPU 采样）实测估算，仅供参考。
                        {speed.suggestFast
                          ? '要快很多就把像素量降到 0.5、步数降到 12。'
                          : '这已经接近本机（无 GPU）的实用下限了。'}
                      </span>
                    </>
                  ) : (
                    <span style={{ color: 'var(--semi-color-text-3)' }}>
                      填「像素量」和「采样步数」后会在这里估算单镜耗时。
                    </span>
                  )}
                </div>

                <div style={{ marginTop: 16, marginBottom: 8, fontWeight: 600, fontSize: 13 }}>
                  一致性 / ControlNet
                  <span style={{ marginLeft: 8, fontWeight: 400, opacity: 0.7, fontSize: 12 }}>
                    种子 · CFG · 步数 · LoRA · IPA
                  </span>
                </div>
        <FieldGrid>
          <Field label="出图种子" tip="固定整数可复现；填 -1 随机。镜卡可单独覆盖">
            <InputNumber
              value={settings.img_seed == null ? undefined : Number(settings.img_seed)}
              onChange={(v) => setSetting('img_seed', v ?? null)}
              step={1}
              style={{ width: '100%' }}
              placeholder="20261103"
            />
          </Field>
          <Field label="视频种子" tip="静转动 / Seedance 等尽力传；-1=随机">
            <InputNumber
              value={settings.vid_seed == null ? undefined : Number(settings.vid_seed)}
              onChange={(v) => setSetting('vid_seed', v ?? null)}
              step={1}
              style={{ width: '100%' }}
              placeholder="20261103"
            />
          </Field>
          <Field label="CFG / 引导" tip="Liblib 截图默认 3.5（Flux-like）；本地 SD 可调高到 ~7">
            <InputNumber
              value={settings.img_cfg == null ? undefined : Number(settings.img_cfg)}
              onChange={(v) => setSetting('img_cfg', v ?? null)}
              min={0.5} max={30} step={0.5}
              style={{ width: '100%' }}
              placeholder="5"
            />
          </Field>
          <Field label="采样步数" tip="全通道显示；本地 Comfy 实际吃到。默认 28（与 settings img_steps 一致）">
            <InputNumber
              value={settings.img_steps == null ? undefined : Number(settings.img_steps)}
              onChange={(v) => setSetting('img_steps', v ?? null)}
              min={4} max={60} step={1}
              style={{ width: '100%' }}
              placeholder="28"
            />
          </Field>
          <Field label="采样器" tip="Liblib 默认 Euler；本地 Comfy 会映射为 euler 等">
            <Input
              value={String(settings.img_sampler ?? '')}
              onChange={(v) => setSetting('img_sampler', v)}
              placeholder="Euler"
            />
          </Field>
          <Field label="图生图降噪" tip="i2i denoise，默认 0.75；越低越贴参考">
            <InputNumber
              value={settings.i2i_denoise == null ? undefined : Number(settings.i2i_denoise)}
              onChange={(v) => setSetting('i2i_denoise', v ?? null)}
              min={0.05} max={1} step={0.05}
              style={{ width: '100%' }}
              placeholder="0.75"
            />
          </Field>
          <Field label="风格 LoRA" tip="默认随 A档风格包托管切换；填了非托管名则保存时保留，不被包覆盖。空=用包内名">
            <Input
              value={String(settings.style_lora ?? '')}
              onChange={(v) => setSetting('style_lora', v)}
              placeholder="留空=风格包默认"
            />
          </Field>
          <Field label="LoRA 强度" tip="默认 0.7">
            <InputNumber
              value={settings.style_lora_strength == null ? undefined : Number(settings.style_lora_strength)}
              onChange={(v) => setSetting('style_lora_strength', v ?? null)}
              min={0} max={1.5} step={0.05}
              style={{ width: '100%' }}
              placeholder="0.7"
            />
          </Field>
          <Field label="IPA 角色权重" tip="easy ipadapterApply 第一路，默认 0.85">
            <InputNumber
              value={settings.ipa_weight_char == null ? undefined : Number(settings.ipa_weight_char)}
              onChange={(v) => setSetting('ipa_weight_char', v ?? null)}
              min={0} max={1.5} step={0.05}
              style={{ width: '100%' }}
              placeholder="0.85"
            />
          </Field>
          <Field label="IPA 场景权重" tip="第二路，默认 0.55">
            <InputNumber
              value={settings.ipa_weight_scene == null ? undefined : Number(settings.ipa_weight_scene)}
              onChange={(v) => setSetting('ipa_weight_scene', v ?? null)}
              min={0} max={1.5} step={0.05}
              style={{ width: '100%' }}
              placeholder="0.55"
            />
          </Field>
          <Field label="randn 源" tip="0=CPU（Liblib）；1=GPU。本地 Comfy 可忽略">
            <InputNumber
              value={settings.randn_source == null ? undefined : Number(settings.randn_source)}
              onChange={(v) => setSetting('randn_source', v ?? null)}
              min={0} max={1} step={1}
              style={{ width: '100%' }}
              placeholder="0"
            />
          </Field>
        </FieldGrid>
        <Field
          label="负向提示词"
          tip="短安全负向；直连/豆包尽力传，本地写入负向 CLIP"
        >
          <Input
            value={String(settings.negative_prompt ?? '')}
            onChange={(v) => setSetting('negative_prompt', v)}
            placeholder="如：blurry, low quality, watermark, deformed hands"
          />
        </Field>

        <Field
          label="一致性锚点"
          tip="拼进每镜正向提示词末尾，跨镜锁定角色外观；本地/直连/豆包同源。有参考/CN 时提示词还应含人物+动作；缺省会软警告并自动补齐对齐词"
        >
          <Input
            value={String(settings.consistency_anchor ?? '')}
            onChange={(v) => setSetting('consistency_anchor', v)}
            placeholder="如：保持人物主体一致性，发色服饰不变"
          />
        </Field>
        <Text type="tertiary" size="small" style={{ display: 'block', marginTop: -4, marginBottom: 8 }}>
          人物+动作：分镜卡有参考或本页开启 ControlNet 时，缺人物/动作词会在镜卡提示；生成时后端自动补「清晰人物主体 / 明确动作姿态」。
        </Text>


        {/* Phase-2 ControlNet */}
        <div style={{ marginTop: 14, marginBottom: 6, fontWeight: 600, fontSize: 13 }}>
          ControlNet
          <span style={{ marginLeft: 8, fontWeight: 400, opacity: 0.7, fontSize: 12 }}>
            仅本地/云 Comfy 工作流含 CN 节点时注入；直连/豆包会记日志并跳过
          </span>
        </div>
        <FieldGrid>
          <Field label="启用 ControlNet" tip="关闭时不注入；无 CN 节点也不崩溃">
            <Switch
              checked={Boolean(settings.cn_enabled)}
              onChange={(v) => setSetting('cn_enabled', Boolean(v))}
            />
          </Field>
          <Field label="类型" tip="canny / softedge / depth / openpose；切换后建议用教学默认权重">
            <Select
              value={String(settings.cn_type || 'depth')}
              onChange={(v) => {
                const typ = String(v || 'depth');
                setSetting('cn_type', typ);
                const defaults: Record<string, { w: number; e: number }> = {
                  canny: { w: 0.7, e: 0.6 },
                  softedge: { w: 0.65, e: 0.65 },
                  depth: { w: 0.65, e: 0.6 },
                  openpose: { w: 0.85, e: 0.85 },
                };
                const d = defaults[typ] || defaults.depth;
                setSetting('cn_weight', d.w);
                setSetting('cn_end', d.e);
              }}
              style={{ width: '100%' }}
              optionList={[
                { label: 'Depth（深度）', value: 'depth' },
                { label: 'Canny（边缘）', value: 'canny' },
                { label: 'SoftEdge', value: 'softedge' },
                { label: 'OpenPose（姿态）', value: 'openpose' },
              ]}
            />
          </Field>
          <Field label="权重" tip="Canny0.7 SoftEdge0.65 Depth0.65 OpenPose0.85">
            <InputNumber
              value={settings.cn_weight == null ? undefined : Number(settings.cn_weight)}
              onChange={(v) => setSetting('cn_weight', v ?? null)}
              min={0} max={2} step={0.05}
              style={{ width: '100%' }}
              placeholder="0.65"
            />
          </Field>
          <Field label="结束步 cn_end" tip="endingControlStep；Canny/Depth0.6 SoftEdge0.65 OpenPose0.85">
            <InputNumber
              value={settings.cn_end == null ? undefined : Number(settings.cn_end)}
              onChange={(v) => setSetting('cn_end', v ?? null)}
              min={0} max={1} step={0.05}
              style={{ width: '100%' }}
              placeholder="0.6"
            />
          </Field>
          <Field label="起始步 cn_start" tip="默认 0">
            <InputNumber
              value={settings.cn_start == null ? undefined : Number(settings.cn_start)}
              onChange={(v) => setSetting('cn_start', v ?? null)}
              min={0} max={1} step={0.05}
              style={{ width: '100%' }}
              placeholder="0"
            />
          </Field>
        </FieldGrid>

                <div style={{ marginTop: 16, marginBottom: 8, fontWeight: 600, fontSize: 13 }}>
                  图像编辑引擎
                  <span style={{ marginLeft: 8, fontWeight: 400, opacity: 0.7, fontSize: 12 }}>
                    可选 · 不选则保持工作流默认
                  </span>
                </div>
                {otherGroups
                  .filter((g) => g.prefix === 'edit' || g.prefix === 'img_edit')
                  .map((g) => (
                    <div key={g.prefix} style={{ marginBottom: 10 }}>
                      <VendorPanel group={g} />
                    </div>
                  ))}
              </Collapse.Panel>
            </Collapse>
          </>
        )}
      </SectionCard>
      )}


      {/* ── Phase-1 一致性参数：已并入出图「高级」单面板 ── */}
      {false && showImg && (
      <SectionCard
        title="一致性参数（高级）"
        hint="种子 / CFG / 步数 / LoRA·IPA / ControlNet — 日常用上方「通道 + 风格包」即可"
      >
        <Collapse keepDOM>
          <Collapse.Panel header="展开高级一致性 / ControlNet" itemKey="img-consistency-adv">
        <FieldGrid>
          <Field label="出图种子" tip="固定整数可复现；填 -1 随机。镜卡可单独覆盖">
            <InputNumber
              value={settings.img_seed == null ? undefined : Number(settings.img_seed)}
              onChange={(v) => setSetting('img_seed', v ?? null)}
              step={1}
              style={{ width: '100%' }}
              placeholder="20261103"
            />
          </Field>
          <Field label="视频种子" tip="静转动 / Seedance 等尽力传；-1=随机">
            <InputNumber
              value={settings.vid_seed == null ? undefined : Number(settings.vid_seed)}
              onChange={(v) => setSetting('vid_seed', v ?? null)}
              step={1}
              style={{ width: '100%' }}
              placeholder="20261103"
            />
          </Field>
          <Field label="CFG / 引导" tip="Liblib 截图默认 3.5（Flux-like）；本地 SD 可调高到 ~7">
            <InputNumber
              value={settings.img_cfg == null ? undefined : Number(settings.img_cfg)}
              onChange={(v) => setSetting('img_cfg', v ?? null)}
              min={0.5} max={30} step={0.5}
              style={{ width: '100%' }}
              placeholder="5"
            />
          </Field>
          <Field label="采样步数" tip="全通道显示；本地 Comfy 实际吃到。默认 28（与 settings img_steps 一致）">
            <InputNumber
              value={settings.img_steps == null ? undefined : Number(settings.img_steps)}
              onChange={(v) => setSetting('img_steps', v ?? null)}
              min={4} max={60} step={1}
              style={{ width: '100%' }}
              placeholder="28"
            />
          </Field>
          <Field label="采样器" tip="Liblib 默认 Euler；本地 Comfy 会映射为 euler 等">
            <Input
              value={String(settings.img_sampler ?? '')}
              onChange={(v) => setSetting('img_sampler', v)}
              placeholder="Euler"
            />
          </Field>
          <Field label="图生图降噪" tip="i2i denoise，默认 0.75；越低越贴参考">
            <InputNumber
              value={settings.i2i_denoise == null ? undefined : Number(settings.i2i_denoise)}
              onChange={(v) => setSetting('i2i_denoise', v ?? null)}
              min={0.05} max={1} step={0.05}
              style={{ width: '100%' }}
              placeholder="0.75"
            />
          </Field>
          <Field label="风格 LoRA" tip="默认随 A档风格包托管切换；填了非托管名则保存时保留，不被包覆盖。空=用包内名">
            <Input
              value={String(settings.style_lora ?? '')}
              onChange={(v) => setSetting('style_lora', v)}
              placeholder="留空=风格包默认"
            />
          </Field>
          <Field label="LoRA 强度" tip="默认 0.7">
            <InputNumber
              value={settings.style_lora_strength == null ? undefined : Number(settings.style_lora_strength)}
              onChange={(v) => setSetting('style_lora_strength', v ?? null)}
              min={0} max={1.5} step={0.05}
              style={{ width: '100%' }}
              placeholder="0.7"
            />
          </Field>
          <Field label="IPA 角色权重" tip="easy ipadapterApply 第一路，默认 0.85">
            <InputNumber
              value={settings.ipa_weight_char == null ? undefined : Number(settings.ipa_weight_char)}
              onChange={(v) => setSetting('ipa_weight_char', v ?? null)}
              min={0} max={1.5} step={0.05}
              style={{ width: '100%' }}
              placeholder="0.85"
            />
          </Field>
          <Field label="IPA 场景权重" tip="第二路，默认 0.55">
            <InputNumber
              value={settings.ipa_weight_scene == null ? undefined : Number(settings.ipa_weight_scene)}
              onChange={(v) => setSetting('ipa_weight_scene', v ?? null)}
              min={0} max={1.5} step={0.05}
              style={{ width: '100%' }}
              placeholder="0.55"
            />
          </Field>
          <Field label="randn 源" tip="0=CPU（Liblib）；1=GPU。本地 Comfy 可忽略">
            <InputNumber
              value={settings.randn_source == null ? undefined : Number(settings.randn_source)}
              onChange={(v) => setSetting('randn_source', v ?? null)}
              min={0} max={1} step={1}
              style={{ width: '100%' }}
              placeholder="0"
            />
          </Field>
        </FieldGrid>
        <Field
          label="负向提示词"
          tip="短安全负向；直连/豆包尽力传，本地写入负向 CLIP"
        >
          <Input
            value={String(settings.negative_prompt ?? '')}
            onChange={(v) => setSetting('negative_prompt', v)}
            placeholder="如：blurry, low quality, watermark, deformed hands"
          />
        </Field>

        <Field
          label="一致性锚点"
          tip="拼进每镜正向提示词末尾，跨镜锁定角色外观；本地/直连/豆包同源。有参考/CN 时提示词还应含人物+动作；缺省会软警告并自动补齐对齐词"
        >
          <Input
            value={String(settings.consistency_anchor ?? '')}
            onChange={(v) => setSetting('consistency_anchor', v)}
            placeholder="如：保持人物主体一致性，发色服饰不变"
          />
        </Field>
        <Text type="tertiary" size="small" style={{ display: 'block', marginTop: -4, marginBottom: 8 }}>
          人物+动作：分镜卡有参考或本页开启 ControlNet 时，缺人物/动作词会在镜卡提示；生成时后端自动补「清晰人物主体 / 明确动作姿态」。
        </Text>


        {/* Phase-2 ControlNet */}
        <div style={{ marginTop: 14, marginBottom: 6, fontWeight: 600, fontSize: 13 }}>
          ControlNet
          <span style={{ marginLeft: 8, fontWeight: 400, opacity: 0.7, fontSize: 12 }}>
            仅本地/云 Comfy 工作流含 CN 节点时注入；直连/豆包会记日志并跳过
          </span>
        </div>
        <FieldGrid>
          <Field label="启用 ControlNet" tip="关闭时不注入；无 CN 节点也不崩溃">
            <Switch
              checked={Boolean(settings.cn_enabled)}
              onChange={(v) => setSetting('cn_enabled', Boolean(v))}
            />
          </Field>
          <Field label="类型" tip="canny / softedge / depth / openpose；切换后建议用教学默认权重">
            <Select
              value={String(settings.cn_type || 'depth')}
              onChange={(v) => {
                const typ = String(v || 'depth');
                setSetting('cn_type', typ);
                const defaults: Record<string, { w: number; e: number }> = {
                  canny: { w: 0.7, e: 0.6 },
                  softedge: { w: 0.65, e: 0.65 },
                  depth: { w: 0.65, e: 0.6 },
                  openpose: { w: 0.85, e: 0.85 },
                };
                const d = defaults[typ] || defaults.depth;
                setSetting('cn_weight', d.w);
                setSetting('cn_end', d.e);
              }}
              style={{ width: '100%' }}
              optionList={[
                { label: 'Depth（深度）', value: 'depth' },
                { label: 'Canny（边缘）', value: 'canny' },
                { label: 'SoftEdge', value: 'softedge' },
                { label: 'OpenPose（姿态）', value: 'openpose' },
              ]}
            />
          </Field>
          <Field label="权重" tip="Canny0.7 SoftEdge0.65 Depth0.65 OpenPose0.85">
            <InputNumber
              value={settings.cn_weight == null ? undefined : Number(settings.cn_weight)}
              onChange={(v) => setSetting('cn_weight', v ?? null)}
              min={0} max={2} step={0.05}
              style={{ width: '100%' }}
              placeholder="0.65"
            />
          </Field>
          <Field label="结束步 cn_end" tip="endingControlStep；Canny/Depth0.6 SoftEdge0.65 OpenPose0.85">
            <InputNumber
              value={settings.cn_end == null ? undefined : Number(settings.cn_end)}
              onChange={(v) => setSetting('cn_end', v ?? null)}
              min={0} max={1} step={0.05}
              style={{ width: '100%' }}
              placeholder="0.6"
            />
          </Field>
          <Field label="起始步 cn_start" tip="默认 0">
            <InputNumber
              value={settings.cn_start == null ? undefined : Number(settings.cn_start)}
              onChange={(v) => setSetting('cn_start', v ?? null)}
              min={0} max={1} step={0.05}
              style={{ width: '100%' }}
              placeholder="0"
            />
          </Field>
        </FieldGrid>
          </Collapse.Panel>
        </Collapse>
      </SectionCard>
      )}

      {/* ── 其余引擎组（文生视频 / 图生视频 / 图像编辑 / 参考生视频）── */}
      {/* 厂商引擎组：生图页只留图像编辑；生视频页留 t2v/i2v/r2v */}
      {/* 日常不摊开引擎组：生图编辑引擎收进「高级」；生视频 t2v/i2v/r2v 收进生视频「高级」。 UI 隐藏 ≠ 删工作流节点。 */}
      {false && (showImg || showVid) && otherGroups
        .filter((g) => {
          if (showImg && !showVid) return g.prefix === 'edit' || g.prefix === 'img_edit';
          if (showVid && !showImg) return g.prefix === 't2v' || g.prefix === 'i2v' || g.prefix === 'r2v';
          return true;
        })
        .map((g) => (
        <SectionCard
          key={g.prefix}
          title={g.group_label || g.prefix}
          hint={g.prefix === 't2v'
            ? 'P0-D 已接「文生视频落盘」→clips/；需 Flux3/Seedance/Grok 额度。无额度会失败（可 API degrade 降级）'
            : (g.prefix === 'i2v'
              ? 'P1-6：图生视频引擎（Kling/Seedance）已接到静转动落盘；video_local=True 时仍走本地 Wan/LTX'
              : (g.prefix === 'r2v'
                ? 'P1-6：stage=r2v →「参考生视频落盘」refvid/；需每镜参考视频；不进全流程默认顺序'
                : '可选 · 不选则保持工作流默认'))}
        >
          <VendorPanel group={g} />
        </SectionCard>
      ))}

      {/* ── 静转动（图生视频）──
          ⚠️⚠️ 这里的「本地 LTX」是**链路名**，不是「跑在哪台机器」。
             它和出图通道共用 `comfy_url`：
               · comfy_url = 127.0.0.1  → 真的在你这台机器上跑（慢）
               · comfy_url = 云服务器    → 跑在远端 4090 上（快）
             所以标签必须按**实际地址**改写，否则用户看到「本地 LTX」
             会以为没用上云服务器（实测踩到，截图里显示「本地·采样器（CPU 上很慢）」
             其实当时地址确实还是 127.0.0.1）。
             出图通道选 remote 时，静转动默认也应该走远端 —— 两处必须一致，
             否则会出现「图在云端出、视频在本机跑」的割裂。 */}
      {/* 静转动 / 生视频通道：只在「生视频」页露出 */}
      {showVid && (
      <SectionCard
        title="静转动 · 出视频片段"
        hint="日常：选生视频通道；其余参数收在「高级」"
        actions={(
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Text size="small" type="tertiary">走本地 LTX</Text>
            <Switch
              checked={videoLocal}
              disabled={isMissing('video_local')}
              onChange={(v) => setSetting('video_local', v)}
            />
            <Tag color={videoLocal ? (remoteVideo ? 'green' : 'orange') : 'blue'}>
              {videoLocal ? (remoteVideo ? '云服务器 LTX' : '本地 LTX') : '云端 Kling'}
            </Tag>
          </div>
        )}
      >
        {/* ⭐ 说清「LTX 链路」到底跑在哪台机器上 —— 这是最容易误解的一处。 */}
                    <SectionCard title="生视频通道" hint="可灵官方 / 仙宫云 Wan·i2v / 豆包 Seedance / 本地 / 云端 / 直连">
        <Select
          value={String(settings.video_channel || (videoLocal ? (remoteVideo ? 'remote' : 'local') : 'cloud'))}
          onChange={(v) => {
            const raw = String(v || '');
            const r = resolveVidChannelSelect(raw, channelReady);
            setSetting('video_channel', r.channel);
            if (r.videoLocal === true) setSetting('video_local', true);
            if (r.videoLocal === false) setSetting('video_local', false);
            if (r.vidDirectEnable) setSetting('vid_direct_enable', true);
            if (r.warn) say(r.warn, 'warn', 8000);
          }}
          optionList={(Object.keys(VIDEO_CHANNEL_LABEL) as VideoChannel[]).map((k) => ({
            value: k,
            label: vidOptionLabel(k, VIDEO_CHANNEL_LABEL[k], channelReady),
          }))}
          style={{ width: '100%' }}
        />

        {String(settings.video_channel) === 'kling' && !channelReady.kling && (
          <Banner type="warning" description="可灵官方未填 Key — 保存/启动时会回落到本地 Wan/LTX。请填写 AccessKey/SecretKey（或 API Key）。" style={{ marginTop: 10 }} />
        )}
        {String(settings.video_channel) === 'jimeng' && !channelReady.jimeng && (
          <Banner type="warning" description="即梦官方未填 Key — 保存/启动时会回落到本地 Wan/LTX。请填写火山 AK/SK。" style={{ marginTop: 10 }} />
        )}
        {String(settings.video_channel) === 'minimax_h3' && !channelReady.minimax_h3 && (
          <Banner type="warning" description="还没填 MiniMax API Key 或本地服务地址 — 请到下方「MiniMax H3」卡片填写。缺配置时点击生成会给出中文报错。" />
        )}

        {(String(settings.video_channel || '') === 'doubao') && (
      <SectionCard title="豆包 / 火山方舟" hint="Seedream 出图 · Seedance 生视频 · 可与仙宫云按需切换">
        <Field label="ARK API Key" tip="控制台 API Key 管理；密码框，不进日志">
          <Input
            mode="password"
            value={String(settings.doubao_api_key ?? '')}
            onChange={(v) => setSetting('doubao_api_key', v)}
            placeholder="粘贴 ARK API Key"
          />
        </Field>
        <Field label="Base URL" tip="默认 https://ark.cn-beijing.volces.com/api/v3">
          <Input
            value={String(settings.doubao_base_url ?? '')}
            onChange={(v) => setSetting('doubao_base_url', v)}
            placeholder="https://ark.cn-beijing.volces.com/api/v3"
          />
        </Field>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8 }}>
          <Field label="文本模型">
            <Input value={String(settings.doubao_llm_model ?? '')}
              onChange={(v) => setSetting('doubao_llm_model', v)} />
          </Field>
          <Field label="出图模型" tip="Seedream 推理接入点；可下拉或手填 ep-…">
            <ImgModelField
              value={String(settings.doubao_img_model ?? '')}
              onChange={(v) => setSetting('doubao_img_model', v)}
              channel="doubao"
              base={String(settings.doubao_base_url ?? '')}
              apiKey={String(settings.doubao_api_key ?? '')}
              placeholder="ep-…"
            />
          </Field>
          <Field label="视频模型">
            <Input value={String(settings.doubao_vid_model ?? '')}
              onChange={(v) => setSetting('doubao_vid_model', v)} />
          </Field>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 6 }}>
          <Switch
            checked={!!settings.doubao_dry_run}
            onChange={(v) => setSetting('doubao_dry_run', v)}
          />
          <Text size="small">干跑（不发付费请求，冒烟用）</Text>
          <Tag color={channelReady.doubao ? 'green' : 'amber'}>
            {channelReady.doubao ? 'Key 已填' : '缺 Key'}
          </Tag>
        </div>
        <SaveSettingsButton
          fields={['doubao_api_key','doubao_base_url','doubao_llm_model','doubao_img_model','doubao_vid_model','doubao_dry_run','img_channel','video_channel']}
          hint="豆包配置已保存"
        />
      </SectionCard>
      )}

      {(String(settings.video_channel || '') === 'kling') && (
      <SectionCard title="可灵官方" hint="Open Platform 图生视频 · JWT(AK/SK) 或 Bearer API Key">
        <Field label="AccessKey" tip="kling_access_key">
          <Input mode="password" value={String(settings.kling_access_key ?? '')}
            onChange={(v) => setSetting('kling_access_key', v)}
            placeholder={String(settings.kling_access_key ?? '').trim() ? '已设置' : 'AccessKey'} />
        </Field>
        <Field label="SecretKey" tip="kling_secret_key">
          <Input mode="password" value={String(settings.kling_secret_key ?? '')}
            onChange={(v) => setSetting('kling_secret_key', v)}
            placeholder={String(settings.kling_secret_key ?? '').trim() ? '已设置' : 'SecretKey'} />
        </Field>
        <Field label="API Key（可选）" tip="kling_api_key">
          <Input mode="password" value={String(settings.kling_api_key ?? '')}
            onChange={(v) => setSetting('kling_api_key', v)}
            placeholder={String(settings.kling_api_key ?? '').trim() ? '已设置' : '可选 Bearer'} />
        </Field>
        <Field label="Base URL" tip="kling_base_url">
          <Input value={String(settings.kling_base_url ?? '')}
            onChange={(v) => setSetting('kling_base_url', v)}
            placeholder="https://api.klingai.com" />
        </Field>
        <FieldGrid>
          <Field label="模型" tip="kling_model">
            <Input value={String(settings.kling_model ?? '')}
              onChange={(v) => setSetting('kling_model', v)} placeholder="kling-v1-6" />
          </Field>
          <Field label="模式" tip="kling_mode">
            <Select value={String(settings.kling_mode || 'std')} style={{ width: '100%' }}
              optionList={[{ value: 'std', label: 'std' }, { value: 'pro', label: 'pro' }]}
              onChange={(v) => setSetting('kling_mode', String(v || 'std'))} />
          </Field>
          <Field label="时长" tip="kling_duration">
            <Select value={String(settings.kling_duration || '5')} style={{ width: '100%' }}
              optionList={[{ value: '5', label: '5 秒' }, { value: '10', label: '10 秒' }]}
              onChange={(v) => setSetting('kling_duration', String(v || '5'))} />
          </Field>
        </FieldGrid>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginTop: 8 }}>
          <Tag color={channelReady.kling ? 'green' : 'amber'}>
            {channelReady.kling ? 'Key 已填' : '缺 Key'}
          </Tag>
        </div>
        <SaveSettingsButton
          fields={KLING_FIELDS}
          hint="可灵配置已保存"
        />
      </SectionCard>
      )}

        {(String(settings.video_channel || '') === 'jimeng') && (
      <SectionCard title="即梦官方（火山视觉）" hint="文生图 jimeng_t2i_v40 / 图生视频可配 req_key；缺 AK/SK 不静默改道">
        <SaveSettingsButton
          fields={JIMENG_FIELDS}
          hint="即梦配置已保存"
        />
      </SectionCard>
      )}

      {(String(settings.video_channel || '') === 'minimax_h3') && (
      <SectionCard title="MiniMax H3" hint="国内默认 https://api.minimax.cn ；可用官方 Key 或本地开源服务。图生视频用已有镜图作首帧（支持 base64 data URI）。默认 768P 更省。">
        <Field label="API Key" tip="minimax_api_key">
          <Input mode="password" value={String(settings.minimax_api_key ?? '')}
            onChange={(v) => setSetting('minimax_api_key', v)}
            placeholder={String(settings.minimax_api_key ?? '').trim() ? '已设置' : 'Bearer Key'} />
        </Field>
        <Field label="接口地址" tip="minimax_base_url">
          <Input value={String(settings.minimax_base_url ?? '')}
            onChange={(v) => setSetting('minimax_base_url', v)}
            placeholder="https://api.minimax.cn（可改为 api.minimax.io / api.minimaxi.com）" />
        </Field>
        <Field label="模型" tip="minimax_h3_model">
          <Select value={String(settings.minimax_h3_model || 'MiniMax-H3')} style={{ width: '100%' }}
            optionList={[
              { value: 'MiniMax-H3', label: 'MiniMax-H3（默认）' },
              { value: 'MiniMax-H3-Highspeed', label: 'MiniMax-H3-Highspeed' },
              { value: 'MiniMax-H3-Lite', label: 'MiniMax-H3-Lite' },
              { value: 'MiniMax-H3-Max', label: 'MiniMax-H3-Max' },
            ]}
            onChange={(v) => setSetting('minimax_h3_model', String(v || 'MiniMax-H3'))} />
        </Field>
        <Field label="分辨率" tip="minimax_h3_resolution">
          <Select value={String(settings.minimax_h3_resolution || '768P')} style={{ width: '100%' }}
            optionList={[
              { value: '768P', label: '768P（默认，更省）' },
              { value: '2K', label: '2K' },
            ]}
            onChange={(v) => setSetting('minimax_h3_resolution', String(v || '768P'))} />
        </Field>
        <Field label="本地服务地址" tip="minimax_h3_local_endpoint">
          <Input value={String(settings.minimax_h3_local_endpoint ?? '')}
            onChange={(v) => setSetting('minimax_h3_local_endpoint', v)}
            placeholder="可选，不自动下载权重" />
        </Field>
        <SaveSettingsButton
          fields={MINIMAX_H3_FIELDS}
          hint="MiniMax H3 配置已保存"
        />
      </SectionCard>
      )}

        <Collapse keepDOM style={{ marginTop: 12 }}>
          <Collapse.Panel header="高级 · 运动参数 / 引擎与厂商" itemKey="vid-advanced">
            <div style={{ fontSize: 12, color: 'var(--semi-color-text-2)', marginBottom: 10, lineHeight: 1.7 }}>
              日常只选上方「生视频通道」。运动参数、t2v/i2v/参考生视频引擎、厂商细节在此；
              不删工作流云扩充 / 参考生视频节点。
            </div>
            <div style={{ marginTop: 4, marginBottom: 6, fontWeight: 600, fontSize: 13 }}>
              视频运动参数
              <span style={{ marginLeft: 8, fontWeight: 400, opacity: 0.7, fontSize: 12 }}>
                fps / 帧数 / 运动强度；API 不认时仅日志 best-effort
              </span>
            </div>
            <FieldGrid>
              <Field label="帧率 vid_fps" tip="默认 24">
                <InputNumber
                  value={settings.vid_fps == null ? undefined : Number(settings.vid_fps)}
                  onChange={(v) => setSetting('vid_fps', v ?? null)}
                  min={1} max={60} step={1}
                  style={{ width: '100%' }}
                  placeholder="24"
                />
              </Field>
              <Field label="帧数 vid_num_frames" tip="0=按 时长×fps 推导">
                <InputNumber
                  value={settings.vid_num_frames == null ? undefined : Number(settings.vid_num_frames)}
                  onChange={(v) => setSetting('vid_num_frames', v ?? null)}
                  min={0} max={300} step={1}
                  style={{ width: '100%' }}
                  placeholder="0"
                />
              </Field>
              <Field label="运动强度" tip="默认 0.5；映射孤儿 i2v cfg / Seedance 尽力传">
                <InputNumber
                  value={settings.motion_strength == null ? undefined : Number(settings.motion_strength)}
                  onChange={(v) => setSetting('motion_strength', v ?? null)}
                  min={0} max={2} step={0.05}
                  style={{ width: '100%' }}
                  placeholder="0.5"
                />
              </Field>
              <Field label="固定镜头" tip="camera_fixed；工作流有对应字段时写入">
                <Switch
                  checked={Boolean(settings.camera_fixed)}
                  onChange={(v) => setSetting('camera_fixed', Boolean(v))}
                />
              </Field>
            </FieldGrid>

            <div style={{ marginTop: 16, marginBottom: 8, fontWeight: 600, fontSize: 13 }}>
              文生视频 / 图生视频 / 参考生视频引擎
            </div>
            {otherGroups
              .filter((g) => g.prefix === 't2v' || g.prefix === 'i2v' || g.prefix === 'r2v')
              .map((g) => (
                <div key={g.prefix} style={{ marginBottom: 12 }}>
                  <div style={{ fontSize: 12, marginBottom: 4, color: 'var(--semi-color-text-1)' }}>
                    {g.group_label || g.prefix}
                  </div>
                  <VendorPanel group={g} />
                </div>
              ))}
          </Collapse.Panel>
        </Collapse>
      </SectionCard>



{videoLocal && (
          remoteVideo ? (
            <div style={{
              marginBottom: 12, padding: '8px 10px', borderRadius: 4, fontSize: 12, lineHeight: 1.8,
              background: 'var(--semi-color-success-light-default)',
            }}>
              ✅ LTX 跑在<b>云服务器</b>（{String(settings.comfy_url)}）——
              用远端 GPU，不占本机 CPU，也不扣 Comfy 额度。
              <br />
              模型：远端需有 <code className="drama-mono">ltxv-2b-*.safetensors</code> 与
              <code className="drama-mono"> t5xxl_*.safetensors</code>。
            </div>
          ) : (
            <div style={{
              marginBottom: 12, padding: '8px 10px', borderRadius: 4, fontSize: 12, lineHeight: 1.8,
              background: 'var(--semi-color-warning-light-default)',
            }}>
              ⚠ LTX 跑在<b>本机</b>（{String(settings.comfy_url) || '未填地址'}）——
              纯 CPU 很慢（单镜可能十几分钟）。
              <br />
              要改用云服务器：到上方「出图通道」选「④ 云服务器 ComfyUI」，
              静转动会自动跟着走远端（两者共用同一个地址）。
            </div>
          )
        )}
        {isMissing('video_local') && (
          <Banner
            type="danger"
            description="⚠ 工作流里找不到「静转动本地⇄云端」开关 —— 界面上的选择不会写进工作流，可能直接消耗云端额度。"
            style={{ marginBottom: 12 }}
          />
        )}
        {!videoLocal && (
          <FieldGrid>
            <Field label="Kling 模型">
              <Select
                value={String(settings.vid_model ?? '') || undefined}
                onChange={(v) => setSetting('vid_model', v)}
                style={{ width: '100%' }}
                placeholder="选择模型"
                optionList={(P?.vid_models || []).map((g) => ({ label: g, value: g }))}
                filter
              />
            </Field>
            <Field label="档位" tip="档位越高越贵、越清晰">
              <Select
                value={String(settings.vid_mode ?? '') || undefined}
                onChange={(v) => setSetting('vid_mode', v)}
                style={{ width: '100%' }}
                optionList={(P?.vid_modes || []).map((g) => ({ label: g, value: g }))}
              />
            </Field>
            <Field label="单镜时长" tip="⚠ 视频时长直接影响云端计费">
              <Select
                value={String(settings.vid_duration ?? '') || undefined}
                onChange={(v) => setSetting('vid_duration', v)}
                style={{ width: '100%' }}
                optionList={(P?.vid_durations || []).map((g) => ({ label: g, value: g }))}
              />
            </Field>
          </FieldGrid>
        )}
        {videoLocal && (
          <Text type="tertiary" size="small" style={{ lineHeight: 1.9 }}>
            本地 LTX 走纯 CPU 采样，实测 512×512 / 9 帧 / 12 步约 <b>7 分钟/镜</b>。
            ⚠ 内存是硬天花板（LTX 运行时约 12.1GB / 15.4GB）—— 跑的时候别并发其他重任务。
          </Text>
        )}
      </SectionCard>
      )}
    </div>
  );
}
