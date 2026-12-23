/* ══════════════════════════════════════════════════════════════════
   教程教学 —— 应用操作教学（教用户怎么用本 APP）
   只指向真实可见入口：侧栏「视频创作 / 精品资源 / …」、顶栏「系统设置」
   Tabs、「开始原创」落地后的「图生视频设置」。
   不跳转到已隐藏侧栏项（分镜工作台 / 剧本与设定 独立页等）。
   ══════════════════════════════════════════════════════════════════ */
import type { CSSProperties, ReactNode } from 'react';
import { Banner, Button, Collapse, Typography } from '@douyinfe/semi-ui';
import {
  IconBook, IconEdit, IconColorPalette, IconImage,
  IconVolume2, IconVideo, IconFolder, IconSetting, IconBulb, IconServer,
  IconDownload, IconPlay,
} from '@douyinfe/semi-icons';
import { SectionCard } from '../components/Field';
import { requestPage, type PageKey } from '../layout/pages';
import { dispatchOpenSettings } from '../hotkeys';

const { Text, Title } = Typography;

type Tip = {
  id: string;
  title: string;
  tip: string;
  icon: ReactNode;
  /** 可见侧栏页 */
  page?: PageKey;
  /** GlobalSettingsModal Tab itemKey */
  settingsTab?: string;
  /** 按钮文案 */
  btn: string;
};

/** 应用操作推荐顺序 —— 全部指向可见入口或系统设置 Tab */
const APP_STEPS: Tip[] = [
  {
    id: 'vcreate',
    title: '1. 视频创作 → 开始原创',
    tip: '侧栏「视频创作」→「开始原创」。上传剧本后选题材、画面风格包与成片比例，确认摘要；创建后先打开「剧本与设定」做全局定妆/无人场景，再进分镜出图。',
    icon: <IconPlay />,
    page: 'video-create',
    btn: '打开「视频创作」',
  },
  {
    id: 'img2vid',
    title: '2. 分镜台内 · 图生视频设置',
    tip: '「开始原创」落地后，分镜顶栏有「图生视频设置」：改通道、模型与静转动参数。这是分镜内设置弹窗，不是侧栏隐藏页。',
    icon: <IconImage />,
    page: 'video-create',
    btn: '先去「视频创作」再开始原创',
  },
  {
    id: 'script',
    title: '3. 系统设置 · 剧本与设定',
    tip: '顶栏「系统设置」→「剧本与设定」：确认摘要后先做全局角色定妆 + 无人场景图，再「剧本 → 分镜表」；可用「写入 @角色/@场景」。不要找已隐藏侧栏页。',
    icon: <IconEdit />,
    settingsTab: 'script',
    btn: '打开系统设置 · 剧本与设定',
  },
  {
    id: 'style',
    title: '4a. 系统设置 · 画面风格',
    tip: '系统设置「画面风格」选画风预设，确认画风串进提示词。组合式 A 档风格包在「模型配置 · 生图」；精品单 LoRA 见侧栏「精品资源」。',
    icon: <IconColorPalette />,
    settingsTab: 'style',
    btn: '打开系统设置 · 画面风格',
  },
  {
    id: 'media',
    title: '4b. 系统设置 · 模型配置（生图）',
    tip: '系统设置「模型配置」→「生图」：选本地 / 直连 / remote / 豆包等通道与 A 档风格包。通道切换不清空其它配置；需要云端时再手动选 remote，不会自动开机。',
    icon: <IconImage />,
    settingsTab: 'media',
    btn: '打开系统设置 · 模型配置（生图）',
  },
  {
    id: 'resources',
    title: '（可选）精品资源 · LoRA',
    tip: '侧栏「精品资源」浏览优秀精品 LoRA（名称 / 预览 / 标签 / 强度），可套用为风格 LoRA。组合风格包请到系统设置「模型配置 · 生图 → A档风格包」。',
    icon: <IconFolder />,
    page: 'resources',
    btn: '打开「精品资源」',
  },
  {
    id: 'output',
    title: '5a. 输出设定',
    tip: '系统设置「输出设定」：输出根目录、成片尺寸与「复用已有分镜表」。合成成片只拼接现有产物，不会重新生成画面。',
    icon: <IconDownload />,
    settingsTab: 'output',
    btn: '打开「输出设定」',
  },
  {
    id: 'voice',
    title: '5b. 配音制作',
    tip: '侧栏「配音制作」：配音后端、音色与云端 TTS（预留）。成片每镜时长 = 该镜配音音频长度。',
    icon: <IconVolume2 />,
    page: 'voice',
    btn: '打开「配音制作」',
  },
  {
    id: 'episode',
    title: '6. 当前剧集',
    tip: '系统设置「当前剧集」看剧集信息、产物状态与产物浏览器；确认 shots / clips / 成片是否落盘。',
    icon: <IconVideo />,
    settingsTab: 'episode',
    btn: '打开「当前剧集」',
  },
];

const EXTRA_TIPS: Tip[] = [
  {
    id: 'sys',
    title: '系统设置总览',
    tip: '顶栏齿轮打开系统设置：剧本与设定、模型配置（文本/生图/生视频）、画面风格、快捷键、云服务器、输出设定、当前剧集、系统设置。隐藏侧栏页已并入这里。',
    icon: <IconSetting />,
    settingsTab: 'sys',
    btn: '打开系统设置',
  },
  {
    id: 'llm',
    title: '系统设置 · 模型配置（文本）',
    tip: '「剧本 → 分镜表」用的大模型在系统设置「模型配置 → 文本」。拆镜质量差时先检查模型与 Key，再重跑拆镜。',
    icon: <IconBook />,
    settingsTab: 'txt',
    btn: '打开系统设置 · 模型配置（文本）',
  },
  {
    id: 'cloud',
    title: '系统设置 · 云服务器',
    tip: '仙宫云 GPU：填令牌后可看实例、开机 / 关机。日常本地不必打开；需要 remote 出图时再手动开机（不会因切通道自动开机）。',
    icon: <IconServer />,
    settingsTab: 'cloud',
    btn: '打开系统设置 · 云服务器',
  },
  {
    id: 'batch',
    title: '批量超清',
    tip: '侧栏「批量超清」：多图上传、保存路径、2x/并行与状态表。后端超清 API 未就绪时会诚实提示「暂未接入」。',
    icon: <IconImage />,
    page: 'batch-hd',
    btn: '打开「批量超清」',
  },
  {
    id: 'tools',
    title: '实用工具',
    tip: '侧栏「实用工具」：创客式工具卡片；立即查看可跳系统设置模型页；剪映为立即下载。底部保留工作流自检等能力。',
    icon: <IconSetting />,
    page: 'tools',
    btn: '打开「实用工具」',
  },
];

const btnRow: CSSProperties = {
  display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', marginTop: 10,
};

function ActionBtn({ tip }: { tip: Tip }) {
  if (tip.settingsTab) {
    return (
      <Button
        size="small"
        theme="light"
        type="tertiary"
        onClick={() => dispatchOpenSettings({ tab: tip.settingsTab })}
      >
        {tip.btn}
      </Button>
    );
  }
  if (tip.page) {
    return (
      <Button size="small" theme="light" type="tertiary" onClick={() => requestPage(tip.page!)}>
        {tip.btn}
      </Button>
    );
  }
  return null;
}

function TipCard({ s }: { s: Tip }) {
  return (
    <div
      style={{
        border: '1px solid var(--semi-color-border)',
        borderRadius: 8,
        padding: 12,
        background: 'var(--semi-color-bg-1)',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
        <span style={{ color: 'var(--semi-color-primary)' }}>{s.icon}</span>
        <b>{s.title.replace(/^\d+[a-z]?\.\s*/, '').replace(/^（可选）/, '')}</b>
      </div>
      <Text type="tertiary" size="small" style={{ display: 'block', lineHeight: 1.7, marginBottom: 8 }}>
        {s.tip}
      </Text>
      <ActionBtn tip={s} />
    </div>
  );
}

export function TutorialsPage() {
  return (
    <div className="drama-tutorials" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <Banner
        type="info"
        description={
          '本页教你怎么用漫剧桌面端：只跳转到侧栏可见项或顶栏「系统设置」Tab。'
          + '不会打开已隐藏的「分镜工作台 / 剧本与设定」侧栏页；分镜精修请走「视频创作 → 开始原创」。'
          + '不会开机、不会改工作流 JSON、不会回显密钥。'
        }
      />

      <SectionCard
        title="怎么用本应用"
        hint="剧本→摘要→风格≠题材·比例 → 全局定妆/无人场景 → 分镜(@资产) → 出图 → 合成导出"
      >
        <Text type="tertiary" size="small" style={{ display: 'block', marginBottom: 8, lineHeight: 1.7 }}>
          按下面顺序点真实按钮走一遍。跳转只去可见入口；「系统设置 · xxx」会打开顶栏设置弹窗对应 Tab。
        </Text>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {APP_STEPS.map((s) => (
            <div
              key={s.id}
              style={{
                display: 'flex', gap: 12, alignItems: 'flex-start',
                padding: '10px 12px',
                border: '1px solid var(--semi-color-border)',
                borderRadius: 8,
                background: 'var(--semi-color-bg-1)',
              }}
            >
              <span style={{ fontSize: 18, color: 'var(--semi-color-primary)', marginTop: 2 }}>{s.icon}</span>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontWeight: 600, marginBottom: 4 }}>{s.title}</div>
                <Text type="tertiary" size="small" style={{ lineHeight: 1.7 }}>{s.tip}</Text>
                <div style={btnRow}>
                  <ActionBtn tip={s} />
                </div>
              </div>
            </div>
          ))}
        </div>
      </SectionCard>

      <SectionCard title="使用时注意" hint="省钱省返工 · 按钮仍指向可见入口">
        <Collapse accordion>
          <Collapse.Panel header="单镜重跑不碰其他镜" itemKey="shot">
            <Text style={{ lineHeight: 1.8 }}>
              经「开始原创」进入分镜后，卡片上的「生成此镜 / 重生成此镜」只提交该镜号。
              成功后其它镜的 <code className="drama-mono">shots/</code>、<code className="drama-mono">clips/</code> 不应被改写。
              批量跑才可能动多镜；失败重试也应只挑失败镜。
            </Text>
            <div style={btnRow}>
              <Button size="small" theme="light" type="tertiary" onClick={() => requestPage('video-create')}>
                去视频创作（开始原创进入分镜）
              </Button>
            </div>
          </Collapse.Panel>
          <Collapse.Panel header="生成与合成解耦" itemKey="compose">
            <Text style={{ lineHeight: 1.8 }}>
              「合成成片」只拼接磁盘上已有产物（静图 / clips），<b>不会</b>重新跑区二或 i2v。
              缺画面先回分镜生成（视频创作 → 开始原创）；合成阶段不负责补图。
            </Text>
            <div style={btnRow}>
              <Button size="small" theme="light" type="tertiary" onClick={() => dispatchOpenSettings({ tab: 'output' })}>去输出设定</Button>
              <Button size="small" theme="light" type="tertiary" onClick={() => requestPage('voice')}>去配音制作</Button>
              <Button size="small" theme="light" type="tertiary" onClick={() => dispatchOpenSettings({ tab: 'episode' })}>去当前剧集</Button>
            </div>
          </Collapse.Panel>
          <Collapse.Panel header="不擅自开仙宫云" itemKey="cloud">
            <Text style={{ lineHeight: 1.8 }}>
              切换出图通道、应用风格包、自检工作流都<b>不会</b>自动开机。
              需要 remote 时：系统设置「云服务器」手动开机 → 「模型配置 · 生图」确认 remote → 再单镜冒烟。
            </Text>
            <div style={btnRow}>
              <Button size="small" theme="light" type="tertiary" onClick={() => dispatchOpenSettings({ tab: 'cloud' })}>
                系统设置 · 云服务器
              </Button>
              <Button size="small" theme="light" type="tertiary" onClick={() => dispatchOpenSettings({ tab: 'media' })}>
                系统设置 · 模型配置（生图）
              </Button>
            </div>
          </Collapse.Panel>
          <Collapse.Panel header="改工作流走 _build，不手改 JSON" itemKey="build">
            <Text style={{ lineHeight: 1.8 }}>
              Comfy 工作流图不要直接手改 JSON。需要改节点 / 连线时，改生成器
              {' '}
              <code className="drama-mono">_build_drama_v3.py</code>
              {' '}
              再重新生成工作流（本页不暴露密钥与令牌）。
              界面侧用「实用工具 → 工作流自检 / 本步预览」验证。
            </Text>
            <div style={btnRow}>
              <Button size="small" theme="light" type="tertiary" onClick={() => requestPage('tools')}>去实用工具</Button>
            </div>
          </Collapse.Panel>
        </Collapse>
      </SectionCard>

      <SectionCard title="其它可见入口" hint="短提示 · 无死链">
        <div style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
          gap: 10,
        }}>
          {EXTRA_TIPS.map((s) => (
            <TipCard key={s.id} s={s} />
          ))}
        </div>
      </SectionCard>

      <SectionCard
        title="入口对照（避免点错）"
        hint="隐藏侧栏 vs 正确入口"
        actions={<IconBulb style={{ color: 'var(--semi-color-warning)' }} />}
      >
        <Title heading={6} style={{ margin: '0 0 6px' }}>已隐藏、请勿再找侧栏项</Title>
        <Text type="tertiary" size="small" style={{ display: 'block', lineHeight: 1.8, marginBottom: 10 }}>
          「分镜工作台」「剧本与设定」「画面风格」「文本模型」「生图生视频」「云服务器」「更新记录」「输出设定」「当前剧集」已从侧栏拿掉。
          分镜精修只走「视频创作 → 开始原创」；其余设定一律顶栏「系统设置」对应 Tab。
        </Text>
        <Title heading={6} style={{ margin: '8px 0 6px' }}>正确入口一览</Title>
        <ul style={{ margin: 0, paddingLeft: 18, lineHeight: 1.9 }}>
          <li><b>开始原创</b> → 侧栏「视频创作」大卡</li>
          <li><b>图生视频设置</b> → 开始原创后分镜顶栏按钮</li>
          <li><b>剧本 / 风格 / 模型配置 / 云</b> → 顶栏系统设置 Tabs</li>
          <li><b>精品 LoRA</b> → 侧栏「精品资源」</li>
          <li><b>输出 / 配音 / 剧集 / 工具 / 超清</b> → 对应侧栏项</li>
        </ul>
      </SectionCard>
    </div>
  );
}
