/* ══════════════════════════════════════════════════════════════════
   我的首页 — 仪表盘：Hero 横幅 + 能力卡片 + 右侧状态栏
   布局参考常见创作桌面端首页，文案与资源均为漫剧流水线自有能力，
   不使用第三方品牌 / IP 插画。
   右侧栏支持「最新状态」|「更新记录」切换（创客式双 Tab）。
   ══════════════════════════════════════════════════════════════════ */
import { useState, type ReactNode } from 'react';
import { Typography } from '@douyinfe/semi-ui';
import {
  IconEdit, IconImage, IconServer, IconFolder, IconSetting, IconBook, IconHistory,
} from '@douyinfe/semi-icons';
import { useApp } from '../store/AppContext';
import { requestPage, type PageKey } from '../layout/pages';
import { dispatchOpenSettings } from '../hotkeys';
import { CHANGELOG_ENTRIES } from './ChangelogPage';

const { Text, Title } = Typography;

interface FeatureCard {
  key: PageKey;
  title: string;
  desc: string;
  accent: 'amber' | 'blue' | 'green' | 'violet';
  icon: ReactNode;
}

const FEATURES: FeatureCard[] = [
  {
    key: 'video-create',
    title: '视频创作',
    desc: '开始原创 / 反推二创；建完进分镜台。已有画面提示词可在设定页点「导入画面提示词」。',
    accent: 'blue',
    icon: <IconImage />,
  },
  {
    key: 'script',
    title: '剧本 → 分镜',
    desc: '系统设置「剧本与设定」：粘贴剧本一键拆表；角色与题材（≠画面风格）一次设定。',
    accent: 'amber',
    icon: <IconEdit />,
  },
  {
    key: 'media',
    title: '模型配置',
    desc: '系统设置「模型配置」：文本 / 生图 / 生视频通道与风格包；细节在高级。分镜台内另有「图生视频设置」。',
    accent: 'green',
    icon: <IconImage />,
  },
  {
    key: 'resources',
    title: '精品资源',
    desc: '浏览优秀精品 LoRA（名称 / 预览 / 标签 / 强度），套用到媒体设定；风格包请到系统设置「模型配置 · 生图」。',
    accent: 'amber',
    icon: <IconFolder />,
  },
  {
    key: 'batch-hd',
    title: '批量超清',
    desc: '多图上传、保存路径与倍率并行，批量高清放大（无 API 时诚实提示）。',
    accent: 'green',
    icon: <IconImage />,
  },
  {
    key: 'tools',
    title: '实用工具',
    desc: 'SD/配音/去水印/可灵即梦等入口；立即查看跳转模型设置，剪映可下载。',
    accent: 'blue',
    icon: <IconSetting />,
  },
  {
    key: 'tutorials',
    title: '教程教学',
    desc: '应用操作教学：真实可见入口（开始原创、图生视频设置、系统设置 Tab、精品 LoRA）。',
    accent: 'violet',
    icon: <IconBook />,
  },
  {
    key: 'cloud',
    title: '云服务器 / 成片',
    desc: '系统设置管理 GPU 实例，再去「当前剧集」查看产物与成片状态。',
    accent: 'violet',
    icon: <IconServer />,
  },
];

type AsideTab = 'status' | 'changelog';

export function HomePage() {
  const { boot, bootError, shots, episodeDir } = useApp();
  const [asideTab, setAsideTab] = useState<AsideTab>('status');

  const comfyOk = !!boot?.comfy?.ok;
  const comfyText = boot?.comfy?.desc
    || (comfyOk ? 'ComfyUI 已连接' : 'ComfyUI 未连接');
  const shotCount = shots.length || boot?.episode?.shots || 0;
  const epLabel = episodeDir || boot?.episode?.dir || '（未设定）';
  const warnSummary = (boot?.warn || '').trim();
  const hasLive = !!(boot || bootError);
  const preview = CHANGELOG_ENTRIES.slice(0, 5);

  return (
    <div className="drama-home">
      <div className="drama-home-main">
        <section className="drama-home-hero" aria-label="产品横幅">
          <div className="drama-home-hero-glow" aria-hidden="true" />
          <div className="drama-home-hero-art" aria-hidden="true">
            <span className="drama-home-hero-emoji">🎬</span>
            <span className="drama-home-hero-emoji drama-home-hero-emoji--2">✨</span>
          </div>
          <div className="drama-home-hero-copy">
            <p className="drama-home-hero-kicker">漫剧流水线 · 桌面端</p>
            <h1>从剧本到成片，一条流水线跑通</h1>
            <p className="drama-home-hero-sub">
              拆镜 · 生图 · 生视频 · 配音 · 云端算力 — 本地编排，所见即所得。
            </p>
            <ul className="drama-home-hero-stats">
              <li><b>剧本→分镜</b><span>区一拆镜</span></li>
              <li><b>单镜重生成</b><span>工作台精修</span></li>
              <li><b>多通道出图</b><span>本地 / 云端</span></li>
              <li><b>成片产出</b><span>剧集归档</span></li>
            </ul>
          </div>
        </section>

        <section className="drama-home-cards" aria-label="能力入口">
          {FEATURES.map((f) => (
            <button
              key={f.key}
              type="button"
              className={`drama-home-card drama-home-card--${f.accent}`}
              onClick={() => {
                const merged: Record<string, string> = {
                  script: 'script', style: 'style', llm: 'txt', media: 'media', cloud: 'cloud',
                };
                const tab = merged[f.key];
                if (tab) dispatchOpenSettings({ tab });
                else requestPage(f.key);
              }}
            >
              <span className="drama-home-card-accent" aria-hidden="true" />
              <span className="drama-home-card-icon">{f.icon}</span>
              <span className="drama-home-card-body">
                <span className="drama-home-card-title">{f.title}</span>
                <span className="drama-home-card-desc">{f.desc}</span>
              </span>
            </button>
          ))}
        </section>
      </div>

      <aside className="drama-home-aside" aria-label="状态与更新">
        <div className="drama-home-aside-head" role="tablist" aria-label="右侧栏切换">
          <button
            type="button"
            role="tab"
            aria-selected={asideTab === 'status'}
            className={asideTab === 'status' ? 'is-active' : undefined}
            onClick={() => setAsideTab('status')}
          >
            最新状态
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={asideTab === 'changelog'}
            className={asideTab === 'changelog' ? 'is-active' : undefined}
            onClick={() => setAsideTab('changelog')}
          >
            更新记录
          </button>
        </div>
        <div className="drama-home-aside-body">
          {asideTab === 'status' ? (
            <>
              {hasLive ? (
                <ul className="drama-home-status">
                  <li>
                    <Text type="tertiary" size="small">ComfyUI</Text>
                    <div className={comfyOk ? 'ok' : 'bad'}>{comfyText}</div>
                  </li>
                  <li>
                    <Text type="tertiary" size="small">当前剧集</Text>
                    <div className="mono" title={epLabel}>{epLabel}</div>
                  </li>
                  <li>
                    <Text type="tertiary" size="small">分镜数</Text>
                    <div><b>{shotCount}</b> 镜</div>
                  </li>
                  {warnSummary ? (
                    <li>
                      <Text type="tertiary" size="small">启动提醒</Text>
                      <div className="warn">{warnSummary}</div>
                    </li>
                  ) : null}
                  {bootError ? (
                    <li>
                      <Text type="tertiary" size="small">后端</Text>
                      <div className="bad">{bootError}</div>
                    </li>
                  ) : null}
                  {boot?.workflow?.nodes ? (
                    <li>
                      <Text type="tertiary" size="small">工作流</Text>
                      <div>{boot.workflow.nodes} 节点 · {boot.workflow.mtime || '—'}</div>
                    </li>
                  ) : null}
                </ul>
              ) : (
                <ul className="drama-home-tips">
                  <li>侧栏「视频创作」→「开始原创」创建项目并进入分镜精修。</li>
                  <li>顶栏「系统设置」改剧本与设定、画面风格、模型配置等。</li>
                  <li>「精品资源」浏览优秀精品 LoRA；风格包在系统设置「模型配置 · 生图」。</li>
                  <li>顶栏可查看 ComfyUI 连接与云服务器开关。</li>
                </ul>
              )}
              <div className="drama-home-aside-foot">
                <Title heading={6} style={{ margin: '12px 0 6px' }}>快捷跳转</Title>
                <button type="button" className="drama-home-link" onClick={() => requestPage('video-create')}>
                  → 视频创作
                </button>
                <button type="button" className="drama-home-link" onClick={() => dispatchOpenSettings({ tab: 'episode' })}>
                  → 当前剧集 / 成片产出
                </button>
                <button type="button" className="drama-home-link" onClick={() => dispatchOpenSettings({ tab: 'output' })}>
                  → 输出设定
                </button>
                <button type="button" className="drama-home-link" onClick={() => requestPage('voice')}>
                  → 配音制作
                </button>
                <button type="button" className="drama-home-link" onClick={() => requestPage('tools')}>
                  → 实用工具
                </button>
                <button type="button" className="drama-home-link" onClick={() => requestPage('tutorials')}>
                  → 教程教学
                </button>
                <button type="button" className="drama-home-link" onClick={() => requestPage('changelog')}>
                  → 更新记录
                </button>
                <button type="button" className="drama-home-link" onClick={() => dispatchOpenSettings({ tab: 'style' })}>
                  → 画面风格
                </button>
              </div>
            </>
          ) : (
            <>
              <ul className="drama-home-changelog">
                {preview.map((e) => (
                  <li key={`${e.date}-${e.title}`}>
                    <Text type="tertiary" size="small">{e.date}</Text>
                    <div className="drama-home-changelog-title">{e.title}</div>
                    <div className="drama-home-changelog-sum">{e.summary}</div>
                  </li>
                ))}
              </ul>
              <div className="drama-home-aside-foot">
                <button
                  type="button"
                  className="drama-home-link"
                  onClick={() => requestPage('changelog')}
                >
                  <IconHistory style={{ marginRight: 6, verticalAlign: -2 }} />
                  查看全部更新记录
                </button>
              </div>
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
