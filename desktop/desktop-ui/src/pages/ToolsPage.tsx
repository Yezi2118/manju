/* ══════════════════════════════════════════════════════════════════
   实用工具 —— 创客式卡片分区（SD下载 / 配音 / 去水印 / 可灵即梦…）
   · 「立即查看」→ window.open 外链（各工具官网）
   · 「立即下载」→ 剪映/CapCut 官方下载页
   · 底部保留工作流自检等产品内能力（不发明新后端）
   不做仙宫云开机、不写密钥、不改工作流 JSON。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useMemo, useState, type CSSProperties } from 'react';
import { Banner, Button, Typography } from '@douyinfe/semi-ui';
import {
  IconCheckList, IconEyeOpened, IconFolderOpen, IconRefresh, IconTerminal, IconExternalOpen,
} from '@douyinfe/semi-icons';
import * as api from '../api';
import { useApp } from '../store/AppContext';
import { SectionCard } from '../components/Field';
import { runStagePreview, runWorkflowCheck } from '../tools/workflowOps';
import { dispatchOpenSettings } from '../hotkeys';

const { Text } = Typography;

type ToolAction =
  | { kind: 'settings'; tab?: string }
  | { kind: 'url'; href: string }
  | { kind: 'download'; href: string };

type ToolCard = {
  title: string;
  desc: string;
  action: ToolAction;
  /** 按钮文案；默认立即查看；download 默认立即下载 */
  cta?: string;
};

type ToolSection = { title: string; cards: ToolCard[] };

const CAPCUT_DL = 'https://www.capcut.cn/';

const SECTIONS: ToolSection[] = [
  {
    title: 'SD模型下载',
    cards: [
      {
        title: 'LibLib',
        desc: '国内领先的 SD 模型站点，可浏览与下载常用 Checkpoint / LoRA；也可在本机「出图设置」里配置通道与模型。',
        action: { kind: 'url', href: 'https://www.liblib.art/' },
      },
      {
        title: '吐司网',
        desc: '提供大量 SD 模型下载与在线生成参考；本地出图请到系统设置 → 出图/模型核对通道。',
        action: { kind: 'url', href: 'https://tusi.cn/' },
      },
      {
        title: 'C站 (Civitai)',
        desc: '全球最大的 SD 模型社区（部分网络环境需自行处理访问）。模型装好后在出图设置中选择。',
        action: { kind: 'url', href: 'https://civitai.com/' },
      },
    ],
  },
  {
    title: '配音工具',
    cards: [
      {
        title: '配音神器',
        desc: '多音色配音参考工具。本产品配音请用侧栏「配音制作」；模型与通道也可在系统设置中查看。',
        action: { kind: 'url', href: 'https://peiyinshenqi.com/?rr=BDRr99avDq' },
      },
      {
        title: '逗哥配音',
        desc: '性价比配音工具参考。正式成片配音走本机「配音制作」页与已配置的 TTS 后端。',
        action: { kind: 'url', href: 'https://www.douge.com/index?from=ZBn26b' },
      },
      {
        title: '魔音工坊',
        desc: '多风格音色参考。需要核对出图/视频模型时，也可到系统设置模型页查看本机通道。',
        action: { kind: 'url', href: 'https://www.moyin.com/' },
      },
    ],
  },
  {
    title: '短视频去水印下载',
    cards: [
      {
        title: '去水印工具',
        desc: '第三方短视频去水印能力仅作入口说明；本产品不内置抓取。需要时可外开工具站。',
        action: { kind: 'url', href: 'https://peiyinshenqi.com/?rr=BDRr99avDq' },
      },
      {
        title: '逗哥去水印',
        desc: '一键去水印类工具请在外部使用。回到漫剧流水线时，再到系统设置核对本地模型通道。',
        action: { kind: 'url', href: 'https://www.douge.com/index' },
      },
    ],
  },
  {
    title: '视频字幕提取',
    cards: [
      {
        title: '文案提取参考',
        desc: '主流短视频文案/SRT 提取可参考外部工具；本产品文案入口在「文案创作 / 剧本与设定」。',
        action: { kind: 'url', href: 'https://www.douge.com/index' },
      },
      {
        title: '剪映字幕识别',
        desc: '剪映专业版内置字幕/歌词识别，速度快且准确。下载安装后即可使用。',
        action: { kind: 'download', href: CAPCUT_DL },
        cta: '立即下载',
      },
    ],
  },
  {
    title: '动图视频制作',
    cards: [
      {
        title: '可灵',
        desc: '快手出品的文生视频 / 图生视频工具，实测效果较好。本机通道与模型请在系统设置中配置。',
        action: { kind: 'url', href: 'https://klingai.kuaishou.com/' },
      },
      {
        title: '即梦',
        desc: '字节系文生图 / 文生视频 / 图生视频工具。生成参数与模型入口：系统设置 → 出图/模型。',
        action: { kind: 'url', href: 'https://jimeng.jianying.com/ai-tool/home/' },
      },
      {
        title: '海螺',
        desc: 'AI 视频生成与提示词工具，适合快速把文案变成短视频参考。',
        action: { kind: 'url', href: 'https://hailuoai.com/' },
      },
      {
        title: 'Runway',
        desc: 'Runway Gen 系列文生视频 / 图生视频服务参考；本地流水线模型仍以系统设置为准。',
        action: { kind: 'url', href: 'https://runway.com/' },
      },
      {
        title: 'Pika',
        desc: '业界常用的文生视频 / 图生视频工具参考。',
        action: { kind: 'url', href: 'https://create.pika.art/apps' },
      },
      {
        title: 'Luma',
        desc: '业界常用的文生视频 / 图生视频工具参考。',
        action: { kind: 'url', href: 'https://lumalabs.ai/app' },
      },
    ],
  },
  {
    title: '图片处理',
    cards: [
      {
        title: 'TinyPNG图片压缩',
        desc: '免费 JPG / PNG 压缩工具，适合导出前瘦身。',
        action: { kind: 'url', href: 'https://tinypng.com/zh' },
      },
      {
        title: '佐糖智能抠图',
        desc: '免费 AI 一键抠图（人像等），站点另有其它图片处理能力。',
        action: { kind: 'url', href: 'https://picwish.cn/remove-background' },
      },
    ],
  },
];

function runToolAction(a: ToolAction) {
  if (a.kind === 'settings') {
    dispatchOpenSettings({ tab: a.tab || 'media' });
    return;
  }
  window.open(a.href, '_blank', 'noopener');
}

function ToolCardView({ card }: { card: ToolCard }) {
  const label = card.cta
    || (card.action.kind === 'download' ? '立即下载' : '立即查看');
  return (
    <div className="drama-tool-card">
      <div className="drama-tool-card-title">{card.title}</div>
      <div className="drama-tool-card-desc">{card.desc}</div>
      <div className="drama-tool-card-actions">
        <Button
          size="small"
          theme="light"
          type="secondary"
          className="drama-tool-card-cta"
          icon={card.action.kind !== 'settings' ? <IconExternalOpen /> : undefined}
          onClick={() => runToolAction(card.action)}
        >{label}</Button>
      </div>
    </div>
  );
}

export function ToolsPage({ onOpenLog }: { onOpenLog?: () => void }) {
  const { boot, settings, say, episodeDir, refreshBoot } = useApp();
  const [checking, setChecking] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [lastNote, setLastNote] = useState<string>('');

  const liveEpisodeDir = useMemo(() => {
    const root = String(settings.root ?? '').replace(/\\/g, '/').replace(/\/+$/, '');
    const name = String(settings.drama_name ?? '').trim();
    if (root && name) return `${root}/${name}`;
    return episodeDir;
  }, [settings.root, settings.drama_name, episodeDir]);

  const outputRoot = String(settings.root ?? '').trim();

  const doCheck = useCallback(async () => {
    setChecking(true);
    setLastNote('');
    try {
      const j = await runWorkflowCheck(say);
      if (j) setLastNote(j.ok
        ? `自检通过：${j.nodes} 个节点`
        : `自检未通过：${(j.errors || []).filter((e) => e.severity !== 'warn').length} 个阻塞问题`);
    } finally {
      setChecking(false);
    }
  }, [say]);

  const doPreview = useCallback(async () => {
    setPreviewing(true);
    setLastNote('');
    try {
      const j = await runStagePreview(boot, say);
      if (j) setLastNote(`预览阶段「${j.stage}」：${j.count} / ${j.total} 节点`);
    } finally {
      setPreviewing(false);
    }
  }, [boot, say]);

  const openDir = useCallback(async (path: string, label: string) => {
    if (!path) {
      say(`${label}路径未设定`, 'warn', 5000);
      return;
    }
    try {
      await api.openPath(path);
      setLastNote(`已请求打开：${path}`);
      say(`已打开${label}`, 'ok', 3000);
    } catch (e) {
      say(`打开${label}失败：` + (e as Error).message, 'err', 8000);
    }
  }, [say]);

  const doRefreshBoot = useCallback(async () => {
    setRefreshing(true);
    setLastNote('');
    try {
      await refreshBoot();
      setLastNote('已重新拉取 bootstrap');
      say('已重新加载 bootstrap', 'ok', 3000);
    } catch (e) {
      say('重新加载失败：' + (e as Error).message, 'err', 8000);
    } finally {
      setRefreshing(false);
    }
  }, [refreshBoot, say]);

  const btnRow: CSSProperties = {
    display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center',
  };

  return (
    <div className="drama-tools" style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      {lastNote ? (
        <Banner type="info" description={lastNote} onClose={() => setLastNote('')} />
      ) : null}

      {SECTIONS.map((sec) => (
        <section key={sec.title} className="drama-tool-section">
          <div className="drama-tool-section-hd">
            <span className="drama-tool-section-mark" aria-hidden="true" />
            <h3>{sec.title}</h3>
          </div>
          <div className="drama-tool-grid">
            {sec.cards.map((c) => (
              <ToolCardView key={c.title} card={c} />
            ))}
          </div>
        </section>
      ))}

      <SectionCard title="工作流与目录" hint="产品内能力：与顶栏同一套 API">
        <Text type="tertiary" size="small" style={{ display: 'block', marginBottom: 12, lineHeight: 1.7 }}>
          自检 / 预览 / 打开目录 / 刷新 bootstrap / 日志。不改工作流 JSON，不开机云实例。
        </Text>
        <div style={btnRow}>
          <Button theme="solid" type="primary" icon={<IconCheckList />} loading={checking}
            onClick={() => void doCheck()}>工作流自检</Button>
          <Button theme="light" type="tertiary" icon={<IconEyeOpened />} loading={previewing}
            onClick={() => void doPreview()}>本步预览</Button>
          <Button icon={<IconFolderOpen />} disabled={!liveEpisodeDir}
            onClick={() => void openDir(liveEpisodeDir, '剧集目录')}>打开当前剧集目录</Button>
          <Button icon={<IconFolderOpen />} disabled={!outputRoot}
            onClick={() => void openDir(outputRoot, '输出根目录')}>打开输出根目录</Button>
          <Button icon={<IconRefresh />} loading={refreshing}
            onClick={() => void doRefreshBoot()}>重新加载 bootstrap</Button>
          <Button theme="borderless" type="tertiary" icon={<IconRefresh />}
            onClick={() => window.location.reload()}>整页刷新</Button>
          <Button icon={<IconTerminal />} disabled={!onOpenLog}
            onClick={() => onOpenLog?.()}>打开日志</Button>
        </div>
      </SectionCard>
    </div>
  );
}
