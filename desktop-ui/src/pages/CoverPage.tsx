/* ══════════════════════════════════════════════════════════════════
   封面制作 — 创客式本地封面工场（canvas 预览 / 本地 JSON 配置 / PNG）
   - 比例：3:4 / 4:3 / 9:16 / 16:9
   - 左边框网格 / 中预览+上传边框/封面 / 右主图/标题/分集
   - 底栏：存为配置 / 载入配置 / 下载封面
   不做仙宫云 / 密钥回显 / 工作流 JSON。
   ══════════════════════════════════════════════════════════════════ */
import {
  useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent,
} from 'react';
import {
  Button, Checkbox, Input, InputNumber, Select, Slider, Toast, Typography,
} from '@douyinfe/semi-ui';
import {
  IconDownload, IconImage, IconPlay, IconPlus, IconRefresh, IconTick,
} from '@douyinfe/semi-icons';

const { Text } = Typography;

type RatioKey = '3:4' | '4:3' | '9:16' | '16:9';

interface TextStyle {
  content: string;
  font: string;
  size: number;
  x: number;
  y: number;
  italic: boolean;
  color: string;
  strokeColor: string;
  strokeSize: number;
}

interface CoverConfig {
  version: 1;
  ratio: RatioKey;
  frameId: string;
  mainScale: number;
  coverDataUrl: string | null;
  customFrameDataUrl: string | null;
  title: TextStyle;
  episode: TextStyle;
}

const RATIOS: { key: RatioKey; label: string; w: number; h: number }[] = [
  { key: '3:4', label: '3:4竖版', w: 768, h: 1024 },
  { key: '4:3', label: '4:3横版', w: 1024, h: 768 },
  { key: '9:16', label: '9:16竖版', w: 720, h: 1280 },
  { key: '16:9', label: '16:9横版', w: 1280, h: 720 },
];

const FONT_OPTS = [
  // 创客封面下拉（截图序）：仓耳与墨 / 创客贴金刚体 / 寒蝉半圆体 / 山城棒棒体 / 得意体 / 快看世界体 / 抖音美好体 / 程荣光刻楷
  { value: '仓耳与墨, "STKaiti", "KaiTi", serif', label: '仓耳与墨' },
  { value: '创客贴金刚体, "Microsoft YaHei", "PingFang SC", sans-serif', label: '创客贴金刚体' },
  { value: '寒蝉半圆体, "Microsoft YaHei", "PingFang SC", sans-serif', label: '寒蝉半圆体' },
  { value: '山城棒棒体, "Microsoft YaHei", "PingFang SC", sans-serif', label: '山城棒棒体' },
  { value: '得意黑, 得意体, "Smiley Sans", "Microsoft YaHei", sans-serif', label: '得意体' },
  { value: '快看世界体, "Microsoft YaHei", "PingFang SC", sans-serif', label: '快看世界体' },
  { value: '抖音美好体, "Douyin Sans", "Microsoft YaHei", sans-serif', label: '抖音美好体' },
  { value: '程荣光刻楷, "STKaiti", "KaiTi", serif', label: '程荣光刻楷' },
];

function svgDataUrl(svg: string): string {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

function makeFrameSvg(opts: {
  id: string;
  kind: 'gold' | 'gold-thin' | 'black' | 'white' | 'red' | 'cyan' | 'double' | 'corner';
}): string {
  const { kind } = opts;
  const stroke =
    kind === 'gold' || kind === 'gold-thin' || kind === 'corner' ? '#d4af37'
      : kind === 'black' || kind === 'double' ? '#111'
        : kind === 'white' ? '#f5f5f5'
          : kind === 'red' ? '#c41e3a'
            : '#2dd4bf';
  const width = kind === 'gold' || kind === 'double' ? 28 : kind === 'gold-thin' ? 14 : 18;
  const inset = 36;
  const ornaments = (kind === 'gold' || kind === 'corner')
    ? `
      <path d="M40 40 C70 20, 100 20, 120 40" fill="none" stroke="${stroke}" stroke-width="6"/>
      <path d="M360 40 C330 20, 300 20, 280 40" fill="none" stroke="${stroke}" stroke-width="6"/>
      <path d="M40 560 C70 580, 100 580, 120 560" fill="none" stroke="${stroke}" stroke-width="6"/>
      <path d="M360 560 C330 580, 300 580, 280 560" fill="none" stroke="${stroke}" stroke-width="6"/>
      <circle cx="40" cy="40" r="10" fill="${stroke}"/>
      <circle cx="360" cy="40" r="10" fill="${stroke}"/>
      <circle cx="40" cy="560" r="10" fill="${stroke}"/>
      <circle cx="360" cy="560" r="10" fill="${stroke}"/>
    `
    : '';
  const double = kind === 'double'
    ? `<rect x="${inset + 14}" y="${inset + 14}" width="${400 - 2 * (inset + 14)}" height="${600 - 2 * (inset + 14)}"
         fill="none" stroke="${stroke}" stroke-width="8"/>`
    : '';
  return svgDataUrl(`<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="400" height="600" viewBox="0 0 400 600">
  <rect x="${inset}" y="${inset}" width="${400 - 2 * inset}" height="${600 - 2 * inset}"
    fill="none" stroke="${stroke}" stroke-width="${width}" rx="8"/>
  ${double}
  ${ornaments}
</svg>`);
}

interface FrameItem {
  id: string;
  name: string;
  src: string;
}

const BUILTIN_FRAMES: FrameItem[] = [
  { id: 'frame-001-b', name: '边框001-b', src: makeFrameSvg({ id: '1', kind: 'gold' }) },
  { id: 'frame-002', name: '边框002', src: makeFrameSvg({ id: '2', kind: 'gold-thin' }) },
  { id: 'frame-003', name: '边框003', src: makeFrameSvg({ id: '3', kind: 'corner' }) },
  { id: 'frame-004', name: '边框004', src: makeFrameSvg({ id: '4', kind: 'black' }) },
  { id: 'frame-005', name: '边框005', src: makeFrameSvg({ id: '5', kind: 'white' }) },
  { id: 'frame-006', name: '边框006', src: makeFrameSvg({ id: '6', kind: 'red' }) },
  { id: 'frame-007', name: '边框007', src: makeFrameSvg({ id: '7', kind: 'cyan' }) },
  { id: 'frame-008', name: '边框008', src: makeFrameSvg({ id: '8', kind: 'double' }) },
  { id: 'frame-009', name: '边框009', src: makeFrameSvg({ id: '9', kind: 'gold' }) },
  { id: 'frame-010', name: '边框010', src: makeFrameSvg({ id: '10', kind: 'black' }) },
  { id: 'frame-011', name: '边框011', src: makeFrameSvg({ id: '11', kind: 'gold-thin' }) },
  { id: 'frame-012', name: '边框012', src: makeFrameSvg({ id: '12', kind: 'corner' }) },
];

const DEFAULT_TITLE: TextStyle = {
  content: '视频标题',
  font: FONT_OPTS[0].value,
  size: 64,
  x: 50,
  y: 42,
  italic: false,
  color: '#ffffff',
  strokeColor: '#000000',
  strokeSize: 10,
};

const DEFAULT_EPISODE: TextStyle = {
  content: '',  // 创客默认空分集内容（截图）
  font: FONT_OPTS[0].value,
  size: 36,
  x: 50,
  y: 72,
  italic: false,
  color: '#ffffff',
  strokeColor: '#000000',
  strokeSize: 10,
};

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.decoding = 'async';
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('image load failed'));
    img.src = src;
  });
}

function drawStrokedText(
  ctx: CanvasRenderingContext2D,
  text: string,
  style: TextStyle,
  canvasW: number,
  canvasH: number,
) {
  const t = String(text || '').trim();
  if (!t) return;
  const x = (style.x / 100) * canvasW;
  const y = (style.y / 100) * canvasH;
  const fontSize = Math.max(8, Math.round(style.size * (canvasW / 768)));
  ctx.save();
  ctx.font = `${style.italic ? 'italic ' : ''}${fontSize}px ${style.font}`;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';
  if (style.strokeSize > 0) {
    ctx.lineWidth = Math.max(1, style.strokeSize * (canvasW / 768));
    ctx.strokeStyle = style.strokeColor || '#000';
    ctx.strokeText(t, x, y);
  }
  ctx.fillStyle = style.color || '#fff';
  ctx.fillText(t, x, y);
  ctx.restore();
}

async function paintCover(
  canvas: HTMLCanvasElement,
  args: {
    w: number;
    h: number;
    coverUrl: string | null;
    frameUrl: string | null;
    mainScale: number;
    title: TextStyle;
    episode: TextStyle;
  },
) {
  const { w, h, coverUrl, frameUrl, mainScale, title, episode } = args;
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.fillStyle = '#0a0a0a';
  ctx.fillRect(0, 0, w, h);

  if (coverUrl) {
    try {
      const img = await loadImage(coverUrl);
      const scale = Math.max(0.1, mainScale / 100);
      const iw = img.naturalWidth || img.width;
      const ih = img.naturalHeight || img.height;
      const fit = Math.max(w / iw, h / ih) * scale;
      const dw = iw * fit;
      const dh = ih * fit;
      ctx.drawImage(img, (w - dw) / 2, (h - dh) / 2, dw, dh);
    } catch {
      /* ignore broken cover */
    }
  } else {
    const g = ctx.createLinearGradient(0, 0, w, h);
    g.addColorStop(0, '#1a1a2e');
    g.addColorStop(1, '#16213e');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
  }

  if (frameUrl) {
    try {
      const frame = await loadImage(frameUrl);
      ctx.drawImage(frame, 0, 0, w, h);
    } catch {
      /* ignore broken frame */
    }
  }

  drawStrokedText(ctx, title.content, title, w, h);
  drawStrokedText(ctx, episode.content, episode, w, h);
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(reader.error || new Error('read failed'));
    reader.readAsDataURL(file);
  });
}

function downloadBlob(filename: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}

function TextSettingsBlock({
  heading,
  kind,
  value,
  onChange,
}: {
  heading: string;
  kind: 'title' | 'episode';
  value: TextStyle;
  onChange: (next: TextStyle) => void;
}) {
  const patch = (p: Partial<TextStyle>) => onChange({ ...value, ...p });
  const contentLabel = kind === 'episode' ? '分集内容' : '标题内容';
  const fontLabel = kind === 'episode' ? '分集字体' : '标题字体';
  const colorLabel = kind === 'episode' ? '分集颜色' : '标题颜色';
  const placeholder = kind === 'episode' ? '第1集' : '视频标题';
  return (
    <section className="drama-cover-sect">
      <div className="drama-cover-sect-hd">{heading}</div>
      <div className="drama-cover-field">
        <label>{contentLabel}</label>
        <Input
          value={value.content}
          onChange={(v) => patch({ content: v })}
          placeholder={placeholder}
        />
      </div>
      <div className="drama-cover-field">
        <label>{fontLabel}</label>
        <Select
          value={value.font}
          onChange={(v) => patch({ font: String(v) })}
          optionList={FONT_OPTS}
          style={{ width: '100%' }}
        />
      </div>
      <div className="drama-cover-field">
        <label>字体大小 <em>{value.size}</em></label>
        <Slider
          min={12}
          max={160}
          step={1}
          value={value.size}
          onChange={(v) => patch({ size: Number(v) })}
        />
      </div>
      <div className="drama-cover-field">
        <label>横坐标 <em>{value.x}%</em></label>
        <Slider
          min={0}
          max={100}
          step={1}
          value={value.x}
          onChange={(v) => patch({ x: Number(v) })}
        />
      </div>
      <div className="drama-cover-field">
        <label>纵坐标 <em>{value.y}%</em></label>
        <Slider
          min={0}
          max={100}
          step={1}
          value={value.y}
          onChange={(v) => patch({ y: Number(v) })}
        />
      </div>
      <div className="drama-cover-inline">
        <Checkbox
          checked={value.italic}
          onChange={(e) => patch({ italic: !!(e.target as HTMLInputElement).checked })}
        >
          是否斜体
        </Checkbox>
      </div>
      <div className="drama-cover-colors">
        <div className="drama-cover-field">
          <label>{colorLabel}</label>
          <input
            type="color"
            className="drama-cover-color"
            value={value.color}
            onChange={(e) => patch({ color: e.target.value })}
            aria-label={colorLabel}
          />
        </div>
        <div className="drama-cover-field">
          <label>描边颜色</label>
          <input
            type="color"
            className="drama-cover-color"
            value={value.strokeColor}
            onChange={(e) => patch({ strokeColor: e.target.value })}
            aria-label="描边颜色"
          />
        </div>
        <div className="drama-cover-field">
          <label>描边大小</label>
          <InputNumber
            value={value.strokeSize}
            min={0}
            max={40}
            onChange={(v) => patch({ strokeSize: Number(v) || 0 })}
            style={{ width: '100%' }}
          />
        </div>
      </div>
    </section>
  );
}

export function CoverPage() {
  const [ratio, setRatio] = useState<RatioKey>('3:4');
  const [frameId, setFrameId] = useState('frame-001-b');
  const [mainScale, setMainScale] = useState(100);
  const [coverDataUrl, setCoverDataUrl] = useState<string | null>(null);
  const [customFrameDataUrl, setCustomFrameDataUrl] = useState<string | null>(null);
  const [extraFrames, setExtraFrames] = useState<FrameItem[]>([]);
  const [title, setTitle] = useState<TextStyle>(DEFAULT_TITLE);
  const [episode, setEpisode] = useState<TextStyle>(DEFAULT_EPISODE);
  const [busy, setBusy] = useState(false);

  const canvasRef = useRef<HTMLCanvasElement>(null);
  const coverInputRef = useRef<HTMLInputElement>(null);
  const frameInputRef = useRef<HTMLInputElement>(null);
  const cfgInputRef = useRef<HTMLInputElement>(null);
  const paintSeq = useRef(0);

  const ratioMeta = useMemo(
    () => RATIOS.find((r) => r.key === ratio) || RATIOS[0],
    [ratio],
  );

  const frames = useMemo(
    () => [...BUILTIN_FRAMES, ...extraFrames],
    [extraFrames],
  );

  const activeFrameUrl = useMemo(() => {
    if (customFrameDataUrl && frameId === 'custom-upload') return customFrameDataUrl;
    return frames.find((f) => f.id === frameId)?.src || frames[0]?.src || null;
  }, [customFrameDataUrl, frameId, frames]);

  const redraw = useCallback(async () => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const seq = ++paintSeq.current;
    await paintCover(canvas, {
      w: ratioMeta.w,
      h: ratioMeta.h,
      coverUrl: coverDataUrl,
      frameUrl: activeFrameUrl,
      mainScale,
      title,
      episode,
    });
    if (seq !== paintSeq.current) return;
  }, [activeFrameUrl, coverDataUrl, episode, mainScale, ratioMeta.h, ratioMeta.w, title]);

  useEffect(() => {
    void redraw();
  }, [redraw]);

  const onUploadCover = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (!file.type.startsWith('image/')) {
      Toast.warning('请选择图片文件');
      return;
    }
    try {
      const url = await readFileAsDataUrl(file);
      setCoverDataUrl(url);
      Toast.success('封面已上传');
    } catch {
      Toast.error('读取封面失败');
    }
  };

  const onUploadFrame = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (!file.type.startsWith('image/')) {
      Toast.warning('请选择边框图片（建议透明 PNG）');
      return;
    }
    try {
      const url = await readFileAsDataUrl(file);
      const id = `custom-${Date.now()}`;
      const item: FrameItem = { id, name: file.name.replace(/\.[^.]+$/, '') || '自定义边框', src: url };
      setExtraFrames((prev) => [item, ...prev]);
      setCustomFrameDataUrl(url);
      setFrameId(id);
      Toast.success('边框已上传');
    } catch {
      Toast.error('读取边框失败');
    }
  };

  const buildConfig = (): CoverConfig => ({
    version: 1,
    ratio,
    frameId,
    mainScale,
    coverDataUrl,
    customFrameDataUrl: frameId.startsWith('custom') ? (frames.find((f) => f.id === frameId)?.src || customFrameDataUrl) : null,
    title,
    episode,
  });

  const onSaveConfig = () => {
    const cfg = buildConfig();
    const blob = new Blob([JSON.stringify(cfg, null, 2)], { type: 'application/json' });
    downloadBlob(`cover-config-${ratio.replace(':', 'x')}.json`, blob);
    Toast.success('配置已保存到本地');
  };

  const onLoadConfig = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      const text = await file.text();
      const cfg = JSON.parse(text) as CoverConfig;
      if (!cfg || cfg.version !== 1) {
        Toast.error('不是有效的封面配置');
        return;
      }
      if (cfg.ratio && RATIOS.some((r) => r.key === cfg.ratio)) setRatio(cfg.ratio);
      if (typeof cfg.mainScale === 'number') setMainScale(cfg.mainScale);
      if (cfg.title) setTitle({ ...DEFAULT_TITLE, ...cfg.title });
      if (cfg.episode) setEpisode({ ...DEFAULT_EPISODE, ...cfg.episode });
      if (cfg.coverDataUrl) setCoverDataUrl(cfg.coverDataUrl);
      if (cfg.customFrameDataUrl) {
        const id = cfg.frameId?.startsWith('custom') ? cfg.frameId : `custom-${Date.now()}`;
        setExtraFrames((prev) => {
          if (prev.some((f) => f.id === id)) return prev;
          return [{ id, name: '载入边框', src: cfg.customFrameDataUrl! }, ...prev];
        });
        setCustomFrameDataUrl(cfg.customFrameDataUrl);
        setFrameId(id);
      } else if (cfg.frameId) {
        setFrameId(cfg.frameId);
      }
      Toast.success('配置已载入');
    } catch {
      Toast.error('载入配置失败');
    }
  };

  const onDownloadPng = async () => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    setBusy(true);
    try {
      await redraw();
      const blob = await new Promise<Blob | null>((resolve) => {
        canvas.toBlob((b) => resolve(b), 'image/png');
      });
      if (!blob) {
        Toast.error('导出失败');
        return;
      }
      downloadBlob(`cover-${ratio.replace(':', 'x')}.png`, blob);
      Toast.success('封面 PNG 已下载');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="drama-cover">
      <div className="drama-cover-tabs" role="tablist" aria-label="封面比例">
        {RATIOS.map((r) => (
          <button
            key={r.key}
            type="button"
            role="tab"
            aria-selected={ratio === r.key}
            className={`drama-cover-tab${ratio === r.key ? ' is-active' : ''}`}
            onClick={() => setRatio(r.key)}
          >
            {r.label}
          </button>
        ))}
      </div>

      <div className="drama-cover-main">
        <aside className="drama-cover-frames" aria-label="边框">
          <div className="drama-cover-frames-hd">边框</div>
          <div className="drama-cover-frames-grid">
            {frames.map((f) => (
              <button
                key={f.id}
                type="button"
                className={`drama-cover-frame${frameId === f.id ? ' is-active' : ''}`}
                onClick={() => setFrameId(f.id)}
                title={f.name}
              >
                <img src={f.src} alt={f.name} draggable={false} />
                <span>{f.name}</span>
              </button>
            ))}
          </div>
        </aside>

        <section className="drama-cover-center">
          <div className="drama-cover-preview-wrap">
            <div
              className="drama-cover-preview"
              style={{ aspectRatio: `${ratioMeta.w} / ${ratioMeta.h}` }}
            >
              <canvas ref={canvasRef} className="drama-cover-canvas" />
            </div>
          </div>
          <div className="drama-cover-uploads">
            <Button
              theme="solid"
              type="warning"
              icon={<IconPlus />}
              className="drama-cover-btn-frame"
              onClick={() => frameInputRef.current?.click()}
            >
              上传边框
            </Button>
            <Button
              theme="solid"
              type="primary"
              icon={<IconPlus />}
              className="drama-cover-btn-cover"
              onClick={() => coverInputRef.current?.click()}
            >
              上传封面
            </Button>
            <input
              ref={frameInputRef}
              type="file"
              accept="image/*"
              hidden
              onChange={onUploadFrame}
            />
            <input
              ref={coverInputRef}
              type="file"
              accept="image/*"
              hidden
              onChange={onUploadCover}
            />
          </div>
        </section>

        <aside className="drama-cover-settings" aria-label="封面设置">
          <div className="drama-cover-settings-scroll">
          <section className="drama-cover-sect">
            <div className="drama-cover-sect-hd">主图设置</div>
            <div className="drama-cover-field">
              <label>缩放 <em>{mainScale}%</em></label>
              <div className="drama-cover-scale-row">
                <Slider
                  min={50}
                  max={200}
                  step={1}
                  value={mainScale}
                  onChange={(v) => setMainScale(Number(v))}
                  style={{ flex: 1 }}
                />
                <Button
                  size="small"
                  theme="borderless"
                  type="tertiary"
                  icon={<IconRefresh />}
                  onClick={() => setMainScale(100)}
                  aria-label="重置缩放"
                >
                  重置
                </Button>
              </div>
            </div>
            {coverDataUrl ? (
              <Text type="tertiary" size="small">已加载主图</Text>
            ) : (
              <Text type="tertiary" size="small">请先上传封面主图</Text>
            )}
          </section>

          <TextSettingsBlock heading="标题设置" kind="title" value={title} onChange={setTitle} />
          <TextSettingsBlock heading="分集设置" kind="episode" value={episode} onChange={setEpisode} />
          </div>
        </aside>
      </div>

      <div className="drama-cover-footer">
        <Button
          theme="solid"
          type="primary"
          icon={<IconTick />}
          className="drama-cover-act drama-cover-act--save"
          onClick={onSaveConfig}
        >
          存为配置
        </Button>
        <Button
          theme="solid"
          type="warning"
          icon={<IconPlay />}
          className="drama-cover-act drama-cover-act--load"
          onClick={() => cfgInputRef.current?.click()}
        >
          载入配置
        </Button>
        <Button
          theme="solid"
          type="secondary"
          icon={<IconDownload />}
          className="drama-cover-act drama-cover-act--dl"
          loading={busy}
          onClick={() => void onDownloadPng()}
        >
          下载封面
        </Button>
        <input
          ref={cfgInputRef}
          type="file"
          accept="application/json,.json"
          hidden
          onChange={onLoadConfig}
        />
        <span className="drama-cover-footer-hint">
          <IconImage /> 本地预览 · JSON 配置 · PNG 导出
        </span>
      </div>
    </div>
  );
}
