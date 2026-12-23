/* ══════════════════════════════════════════════════════════════════
   更新记录 — 本地产品变更摘要（静态 curated，不读盘、不回显正文/密钥）
   条目对齐今日 _reports 文件名主题；UI 只展示标题 + 一行摘要。
   ══════════════════════════════════════════════════════════════════ */
import { Banner, Button, Tag, Typography } from '@douyinfe/semi-ui';
import { IconHistory } from '@douyinfe/semi-icons';
import { SectionCard } from '../components/Field';
import { requestPage, type PageKey } from '../layout/pages';

const { Text } = Typography;

export type ChangelogEntry = {
  date: string;
  title: string;
  summary: string;
  /** 可选：跳到相关页 */
  page?: PageKey;
  tag?: string;
};

/** 今日已落地能力的静态清单（对照本地报告名，不含正文） */
export const CHANGELOG_ENTRIES: ChangelogEntry[] = [
  {
    date: '2026-11-05',
    title: '首页分镜去重 · 教程改为应用教学',
    summary: '首页去掉「分镜工作台」能力卡（两者取一，仅视频创作→开始原创进分镜）；教程教学改为真实可见入口（开始原创、图生视频设置、系统设置 Tab、精品 LoRA），不再跳隐藏侧栏页。',
  },

  {
    date: '2026-11-05',
    title: '精品资源＝优秀 LoRA',
    summary: '「精品资源」改为优秀精品 LoRA 目录（骨架 curated_loras）；托管风格包留在生图生视频 A档风格包，不再把本页当风格包管理。',
    page: 'resources',
    tag: '定位',
  },
  {
    date: '2026-11-04',
    title: '教程教学页',
    summary: '侧栏新增「教程教学」：推荐流水线顺序、硬约束折叠与各页短提示，可一键跳转。',
    page: 'tutorials',
    tag: '页面',
  },
  {
    date: '2026-11-04',
    title: '实用工具页',
    summary: '侧栏新增「实用工具」：工作流自检、本步预览、打开目录、刷新 bootstrap 与日志入口。',
    page: 'tools',
    tag: '页面',
  },
  {
    date: '2026-11-04',
    title: '精品资源页',
    summary: '侧栏「精品资源」原为托管风格包一览；2026-11-05 起改为优秀精品 LoRA 目录。',
    page: 'resources',
    tag: '页面',
  },
  {
    date: '2026-11-04',
    title: '创客风格首页',
    summary: '首页改为 Hero + 能力卡片 + 右侧状态栏布局，快捷入口覆盖剧本、分镜、媒体与新页。',
    page: 'home',
    tag: '首页',
  },
  {
    date: '2026-11-04',
    title: '左右布局改造',
    summary: '桌面端外壳改为经典左右分栏：左侧菜单 + 右侧内容，窄屏抽屉化导航。',
    page: 'home',
    tag: '壳层',
  },
  {
    date: '2026-11-04',
    title: '风格包 trigger 与多 LoRA',
    summary: '风格包支持多 LoRA 列表与 trigger 展示/应用，与媒体设定同源写入。',
    page: 'resources',
    tag: '风格',
  },
  {
    date: '2026-11-04',
    title: '通道可配置与风格 LoRA',
    summary: '出图通道可配置；风格 LoRA 与通道设定在媒体页统一管理，切换通道不清空其它配置。',
    page: 'media',
    tag: '通道',
  },
  {
    date: '2026-11-04',
    title: '分镜运镜 / 时长与种子下拉',
    summary: '分镜工作台完善运镜、时长与种子下拉；去掉全局默认运镜，改由单镜控制。',
    page: 'storyboard',
    tag: '分镜',
  },
];

export function ChangelogPage() {
  return (
    <div className="drama-changelog" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <Banner
        type="info"
        description={
          '本页为漫剧桌面端本地产品更新摘要（静态 curated）。'
          + '只展示标题与一行说明，不读取报告正文，不回显路径密钥或令牌。'
        }
      />

      <SectionCard
        title="今日更新"
        hint="2026-11-04 · 对照本地改造主题"
        actions={<IconHistory style={{ color: 'var(--semi-color-primary)' }} />}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {CHANGELOG_ENTRIES.map((e) => (
            <div
              key={`${e.date}-${e.title}`}
              style={{
                display: 'flex',
                gap: 12,
                alignItems: 'flex-start',
                padding: '12px 14px',
                border: '1px solid var(--semi-color-border)',
                borderRadius: 8,
                background: 'var(--semi-color-bg-1)',
              }}
            >
              <div style={{ minWidth: 96 }}>
                <Text type="tertiary" size="small">{e.date}</Text>
                {e.tag ? (
                  <div style={{ marginTop: 6 }}>
                    <Tag size="small" color="blue">{e.tag}</Tag>
                  </div>
                ) : null}
              </div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontWeight: 600, marginBottom: 4 }}>{e.title}</div>
                <Text type="tertiary" size="small" style={{ lineHeight: 1.7, display: 'block' }}>
                  {e.summary}
                </Text>
                {e.page ? (
                  <div style={{ marginTop: 8 }}>
                    <Button
                      size="small"
                      theme="light"
                      type="tertiary"
                      onClick={() => requestPage(e.page!)}
                    >
                      打开相关页
                    </Button>
                  </div>
                ) : null}
              </div>
            </div>
          ))}
        </div>
      </SectionCard>

      <SectionCard title="说明" hint="数据来源与边界">
        <Text type="tertiary" size="small" style={{ lineHeight: 1.7, display: 'block' }}>
          条目主题对齐今日本地改造报告文件名（例如左右布局、首页、精品资源、实用工具、教程教学、
          风格包 multilora/trigger、通道可配置等）。本页不扫描磁盘、不嵌入 markdown 正文。
          需要全文时请在资源管理器自行打开本地报告目录阅读。
        </Text>
      </SectionCard>
    </div>
  );
}
