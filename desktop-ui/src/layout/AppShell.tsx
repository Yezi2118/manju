/* ══════════════════════════════════════════════════════════════════

   应用外壳 —— 经典左右分栏：顶部导航区 + 左侧菜单区 + 右侧内容区

   优先用 Semi 自带的 Layout / Nav，不自己造轮子：

     · 左侧 = `Nav`（items 扁平 + footer.collapseButton 折叠）

     · 右侧 = 统一页头 + 卡片化内容

     · 底部 = 吸底动作条（全局执行入口）

   ★ 每个页面**独立包 ErrorBoundary** —— 单页渲染炸了不会白屏，

      左侧导航与顶栏仍可用，用户能切到别的页继续干活。

   ★ 页面用 React.lazy 懒加载：首屏只下载当前页，其余按需拉取。

   ★ ≤768px 侧栏抽屉化（见 skins.css），顶栏出现菜单按钮。

   ══════════════════════════════════════════════════════════════════ */

import { Suspense, lazy, useCallback, useEffect, useMemo, useState } from 'react';

import { Banner, Button, Nav, SideSheet, Typography } from '@douyinfe/semi-ui';

import {
  PAGE_MAP, PAGES, setPageNavigator, takePageNavOpts, getSbChrome, setSbChrome,
  consumeOpenShotPromptPreviewSticky,
  clearOpenShotPromptPreviewSticky,
  setOpenShotPromptPreview,
  type PageKey,
} from './pages';

import { IconHome, IconTerminal } from '@douyinfe/semi-icons';

import { TopBar } from './TopBar';

import { ActionBar } from './ActionBar';

import { ProgressDrawer } from './ProgressDrawer';

import { ErrorBoundary } from '../components/ErrorBoundary';

import { PageSkeleton, ShellSkeleton, ShotGridSkeleton } from '../components/Skeletons';

import { useApp } from '../store/AppContext';
import { dispatchOpenSettings, dispatchCloseSettings, installHotkeyListener, readHotkeys } from '../hotkeys';
import { runStagePreview } from '../tools/workflowOps';
import { ShotPromptPreviewModal } from '../components/ShotPromptPreviewModal';
import { applyPreviewRowsToShots } from '../shotPromptPreview';
import * as api from '../api';



const { Text } = Typography;



/* ★ 懒加载：每页一个 chunk。首屏 JS 从「全部页面」缩到「外壳 + 当前页」。

   ⚠ 用 lazy 后组件必须在 <Suspense> 里，否则首次切换会抛错。 */

const HomePage = lazy(() =>

  import('../pages/HomePage').then((m) => ({ default: m.HomePage })));

const ScriptSetupPage = lazy(() =>

  import('../pages/ScriptSetupPage').then((m) => ({ default: m.ScriptSetupPage })));

const StoryboardPage = lazy(() =>

  import('../pages/StoryboardPage').then((m) => ({ default: m.StoryboardPage })));

const StylePage = lazy(() =>

  import('../pages/StylePage').then((m) => ({ default: m.StylePage })));
const ResourcesPage = lazy(() =>
  import('../pages/ResourcesPage').then((m) => ({ default: m.ResourcesPage })));
const ToolsPage = lazy(() =>
  import('../pages/ToolsPage').then((m) => ({ default: m.ToolsPage })));
const BatchHdPage = lazy(() =>
  import('../pages/BatchHdPage').then((m) => ({ default: m.BatchHdPage })));
const TutorialsPage = lazy(() =>
  import('../pages/TutorialsPage').then((m) => ({ default: m.TutorialsPage })));
const ChangelogPage = lazy(() =>
  import('../pages/ChangelogPage').then((m) => ({ default: m.ChangelogPage })));

const LlmPage = lazy(() =>

  import('../pages/LlmPage').then((m) => ({ default: m.LlmPage })));

const MediaPage = lazy(() =>

  import('../pages/MediaPage').then((m) => ({ default: m.MediaPage })));

const CloudPage = lazy(() =>

  import('../pages/CloudPage').then((m) => ({ default: m.CloudPage })));

const OutputPage = lazy(() =>

  import('../pages/OutputPage').then((m) => ({ default: m.OutputPage })));

const VoicePage = lazy(() =>
  import('../pages/VoicePage').then((m) => ({ default: m.VoicePage })));

const VideoCreatePage = lazy(() =>
  import('../pages/VideoCreatePage').then((m) => ({ default: m.VideoCreatePage })));
const CopywritingPage = lazy(() =>
  import('../pages/CopywritingPage').then((m) => ({ default: m.CopywritingPage })));
const CoverPage = lazy(() =>
  import('../pages/CoverPage').then((m) => ({ default: m.CoverPage })));

const EpisodePage = lazy(() =>

  import('../pages/EpisodePage').then((m) => ({ default: m.EpisodePage })));



/** 内容区可滚动容器的 id —— 切页时把滚动位置复位 */

const CONTENT_ID = 'drama-content-scroll';



/** 窄屏（≤768）判定 —— 与 skins.css 的断点保持一致 */

const NARROW_QUERY = '(max-width: 768px)';

/* 首帧页面：支持 `?page=storyboard` 这类深链。
   ⚠️ 只认 PAGE_MAP 里真实存在的 key —— URL 是外部输入，
      不校验就 setPage 会把整个内容区渲染成 undefined ⇒ 白屏。
   ⚠️ 分镜台还必须带 maker chrome（否则会露出底部 ActionBar 与横幅），
      所以 `?page=storyboard` 与 `?from=original` 一起用时才完全等价于站内跳转。 */
function initialPage(): PageKey {
  try {
    const q = new URLSearchParams(window.location.search).get('page');
    if (q && q in PAGE_MAP) return q as PageKey;
  } catch {
    /* 无 window / 隐私模式：回落首页 */
  }
  return 'home';
}



export function AppShell() {

  const { boot, bootError, loading, banner, say, shots, episodeDir, setSetting, replaceShots, collect, reloadShots, settings } = useApp();

  const [page, setPage] = useState<PageKey>(initialPage);
  const [shotPromptPreviewOpen, setShotPromptPreviewOpen] = useState(false);
  /* 拆镜完成后 / 手动：打开「预览分镜提示词」 */
  useEffect(() => {
    const openIfFlag = () => {
      if (consumeOpenShotPromptPreviewSticky()) setShotPromptPreviewOpen(true);
    };
    openIfFlag();
    const onEvt = (ev: Event) => {
      const open = (ev as CustomEvent<{ open?: boolean }>).detail?.open;
      if (open === false) {
        setShotPromptPreviewOpen(false);
        return;
      }
      openIfFlag();
    };
    window.addEventListener('drama:shot-prompt-preview', onEvt as EventListener);
    return () => window.removeEventListener('drama:shot-prompt-preview', onEvt as EventListener);
  }, []);


  const [collapsed, setCollapsed] = useState(false);

  const [logOpen, setLogOpen] = useState(false);
  useEffect(() => {
    const open = () => setLogOpen(true);
    window.addEventListener('drama:open-log', open as EventListener);
    return () => window.removeEventListener('drama:open-log', open as EventListener);
  }, []);

  const [navOpen, setNavOpen] = useState(false);

  /** 「开始原创」落地：创客式分镜 chrome（藏底栏/区 banner） */
  const [makerChrome, setMakerChrome] = useState(() => getSbChrome() === 'maker');


  const [narrow, setNarrow] = useState(

    () => typeof window !== 'undefined' && window.matchMedia(NARROW_QUERY).matches,

  );



  /* 用 matchMedia 监听而不是监听 resize —— 与 CSS 断点判定完全一致，

     不会因为滚动条宽度出现「CSS 说窄、JS 说宽」的错位。 */

  useEffect(() => {

    const mq = window.matchMedia(NARROW_QUERY);

    const onChange = (e: MediaQueryListEvent) => setNarrow(e.matches);

    mq.addEventListener('change', onChange);

    return () => mq.removeEventListener('change', onChange);

  }, []);



  /* 侧栏隐藏：分镜工作台 + 已并入「系统设置」的设定/模型/输出/剧集页 + 更新记录（首页仍有面板）；路由仍可由 requestPage/go / 设置 Tab 进入 */
  /* storyboard 侧栏隐藏：经开始原创 / 设定页 CTA / 流水线进入（缺资产不拦跳转） */
  const HIDDEN_SIDEBAR = new Set(['storyboard', 'script', 'style', 'llm', 'media', 'cloud', 'changelog', 'output', 'episode']);
  const items = useMemo(() => PAGES
    .filter((p) => !HIDDEN_SIDEBAR.has(p.key))
    .map((p) => ({

    itemKey: p.key,

    text: p.name,

    icon: p.icon,

  })), []);



  const go = useCallback((k: string) => {

    const navOpts = takePageNavOpts();

    if (k === 'storyboard') {
      /* 分镜台默认创客 chrome（藏 ActionBar/banners）；from=original 再收侧栏 */
      setSbChrome('maker');
      setMakerChrome(true);
      /* 系统设置弹窗会盖住出图工作台；认可导入 / 去分镜都必须先关掉 */
      try { dispatchCloseSettings(); } catch { /* */ }
      if (navOpts?.from === 'original') {
        setCollapsed(true);
      }
    }



    setPage(k as PageKey);

    /* 窄屏下选完菜单就收起抽屉（与参考项目同策略） */

    setNavOpen(false);

    const el = document.getElementById(CONTENT_ID);

    if (el) el.scrollTop = 0;

  }, []);



  /* 把 go 注册成全局导航器 —— 让 store（例如区一拆完镜后）能请求切页 */

  useEffect(() => {

    setPageNavigator((k) => go(k));

    return () => setPageNavigator(null);

  }, [go]);


  /* 创客 chrome 可被 CreateOriginal / query 同步 */
  useEffect(() => {
    const sync = () => setMakerChrome(getSbChrome() === 'maker');
    window.addEventListener('drama:sb-chrome', sync as EventListener);
    sync();
    return () => window.removeEventListener('drama:sb-chrome', sync as EventListener);
  }, []);

  /* ⭐ 进分镜工作台默认收起侧栏。
     创客AI 的出图台本来就没有侧栏，整块宽度都给表格；
     这里只在「进入分镜台」那一刻收一次 —— 收起后用户仍可点 Nav 的折叠按钮展开，
     因为依赖没变、effect 不会重跑，不会把人按回去。 */
  useEffect(() => {
    if (page === 'storyboard' && makerChrome) setCollapsed(true);
  }, [page, makerChrome]);

  /* ActionBar 仅「分镜工作台 · 默认 chrome」；首页 / video-create / resources 等落地不挂底栏 */
  const showActionBar = page === 'storyboard' && !makerChrome;
  useEffect(() => {
    if (!showActionBar) {
      document.documentElement.style.setProperty('--drama-actionbar-h', '0px');
    }
  }, [showActionBar]);



  /* 全局快捷键（系统设置 → 快捷设置；localStorage drama.hotkeys） */
  useEffect(() => {
    return installHotkeyListener(readHotkeys, {
      openSettings: () => dispatchOpenSettings(),
      openHome: () => go('home'),
      newT2i: () => {
        setSetting('default_gen_mode', 't2i');
        setSetting('shot_default_gen_mode', 't2i');
        go('storyboard');
      },
      newI2i: () => {
        setSetting('default_gen_mode', 'i2i');
        setSetting('shot_default_gen_mode', 'i2i');
        go('storyboard');
      },
      openPreview: () => { void runStagePreview(boot, say); },
    });
  }, [go, setSetting, boot, say]);



  const def = PAGE_MAP[page];

  const dirtyCount = shots.length;



  /* 首屏骨架：形状与真实布局一致，数据到了几乎不跳 */

  if (loading && !boot) return <ShellSkeleton />;



  /* 窄屏抽屉打开时才渲染遮罩 */

  const drawerOpen = narrow && navOpen;



  return (

    <div className={`drama-shell drama-shell--lr${!showActionBar ? ' drama-shell--no-actionbar' : ''}${(page === 'storyboard' && makerChrome) ? ' drama-shell--sb-maker' : ''}`}>

      {/* narrow scrim */}

      {drawerOpen && (

        <div className="drama-scrim" onClick={() => setNavOpen(false)} aria-hidden="true" />

      )}



      {/* left sider full-height */}

      <aside

          className={`drama-sider${drawerOpen ? ' is-open' : ''}`}

          style={{

            /* 窄屏下宽度由 CSS 接管（position:fixed），不要被内联宽度覆盖 */

            width: narrow ? undefined

              : (collapsed ? 'var(--drama-sider-w-collapsed)' : 'var(--drama-sider-w)'),

          }}

        >

          <Nav

            mode="vertical"

            isCollapsed={!narrow && collapsed}

            onCollapseChange={setCollapsed}

            selectedKeys={[page]}

            onSelect={({ itemKey }) => go(String(itemKey))}

            items={items}

            header={(!narrow && collapsed) ? undefined : {

              text: '漫剧桌面端',

              logo: <IconHome style={{ color: 'var(--semi-color-primary)' }} />,

            }}

            footer={{ collapseButton: !narrow }}

            style={{ width: '100%', height: '100%' }}

          />

          {(!collapsed || narrow) && (

            <div className="drama-sider-foot">

              <div className="drama-sider-foot-meta">

                <div>当前剧集</div>

                <code title={episodeDir}>{episodeDir || '（未设定）'}</code>

                <div style={{ marginTop: 4 }}>

                  分镜 <b style={{ color: 'var(--semi-color-primary)' }}>{dirtyCount}</b> 镜

                  {boot?.episode?.shots ? <> · 磁盘 <b>{boot.episode.shots}</b></> : null}

                </div>

              </div>

              <Button

                className="drama-sider-support"

                theme="solid"

                type="primary"

                block

                icon={<IconTerminal />}

                onClick={() => setLogOpen(true)}

              >

                打开日志

              </Button>

            </div>

          )}

        </aside>



      {/* right column */}

      <div className="drama-main">

        <TopBar

          onOpenLog={() => setLogOpen(true)}

          onToggleNav={() => setNavOpen((v) => !v)}

        />

        <main className="drama-content" id={CONTENT_ID}>

          {/* 错误 / 提示横幅 */}

          {banner && (

            <div style={{ padding: '10px 20px 0' }}>

              <Banner

                type={banner.kind === 'ok' ? 'success'

                  : banner.kind === 'err' ? 'danger'

                    : banner.kind === 'warn' ? 'warning' : 'info'}

                description={(
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <div style={{ whiteSpace: 'pre-wrap' }}>{banner.text}</div>
                    {(banner.kind === 'err' || banner.kind === 'warn')
                      && /直连中转站未配置/.test(banner.text) && (
                      <div>
                        <Button
                          size="small"
                          type="primary"
                          theme="solid"
                          onClick={() => dispatchOpenSettings({ tab: 'models', section: 'img' })}
                        >去模型配置补模型名</Button>
                      </div>
                    )}
                    {(banner.kind === 'err' || banner.kind === 'warn')
                      && /资产未齐门闸/.test(banner.text) && (
                      <div>
                        <Button
                          size="small"
                          type="primary"
                          theme="solid"
                          onClick={() => dispatchOpenSettings({ tab: 'script' })}
                        >去生成定妆照 / 场景图</Button>
                      </div>
                    )}
                    {(banner.kind === 'err' || banner.kind === 'warn')
                      && /资产批准门闸/.test(banner.text)
                      && !/资产未齐门闸/.test(banner.text) && (
                      <div>
                        <Button
                          size="small"
                          type="warning"
                          theme="solid"
                          onClick={() => {
                            // 不要先 say() 覆盖错误条：批准是异步的，成功/失败由分镜页回报。
                            // retryBatch：批准落盘成功后自动重试刚才被门闸拦住的批量出图。
                            window.dispatchEvent(new CustomEvent('drama:approve-all-assets', {
                              detail: { retryBatch: true },
                            }));
                          }}
                        >全部标记资产已批准</Button>
                        <span style={{ marginLeft: 8, opacity: 0.85, fontSize: 12 }}>
                          批准会立即保存；成功后自动重试批量出图。门闸仍保留
                        </span>
                      </div>
                    )}
                  </div>
                )}

                onClose={() => say('')}

              />

            </div>

          )}

          {bootError && (

            <div style={{ padding: '10px 20px 0' }}>

              <Banner

                type="danger"

                title="无法连接后端"

                description={`${bootError} —— 请确认编排层已启动（默认 http://127.0.0.1:8760）。界面其余部分仍可查看。`}

              />

            </div>

          )}

          {!(page === 'storyboard' && makerChrome) && boot?.warn && (

            <div style={{ padding: '10px 20px 0' }}>

              <Banner type="warning" description={'⚠ ' + boot.warn} onClose={() => undefined} />

            </div>

          )}

          {/* ★ 缺控件（尤其花钱开关）必须显式呈现 —— 否则用户以为选了本地、实际跑云端 */}

          {!(page === 'storyboard' && makerChrome) && (boot?.missing_roles?.length || 0) > 0 && (

            <div style={{ padding: '10px 20px 0' }}>

              <Banner

                type="danger"

                title="工作流里找不到部分控件"

                description={

                  (boot?.missing_roles || []).map((m) => m.label).join('、')

                  + ' —— 这些开关决定走本地还是云端，现在会按工作流自带的默认值执行，'

                  + '可能直接消耗云端额度。请先确认工作流。'

                }

              />

            </div>

          )}




          {/* ⚠ 出图模型 × 画风冲突 —— 「图完全不按提示词出」的头号原因。

              动漫模型配「电影质感」，会把民国实景画成抽象色块。

              必须在最显眼的位置讲清楚，而不是等用户出完 13 张废图。 */}

          {!(page === 'storyboard' && makerChrome) && boot?.ckpt_warn && (

            <div style={{ padding: '10px 20px 0' }}>

              <Banner

                type="danger"

                title="出图模型与画风不匹配，画面会严重跑偏"

                description={boot.ckpt_warn}

              />

            </div>

          )}



          {/* 统一页头（吸顶）；首页仪表盘隐藏重页头 */}

          {page !== 'home' && page !== 'video-create' && page !== 'storyboard' && page !== 'cover' && (

            <div className="drama-pagehead">

              <div className="drama-ph-title">

                <Text type="tertiary" size="small">

                  {def.group} / {def.name}

                </Text>

                <h2>{def.name}</h2>

              </div>

              <div className="drama-ph-actions">

                <Text type="tertiary" size="small">{def.desc}</Text>

              </div>

            </div>

          )}



          <div className={`drama-pagebody${(page === 'home' || page === 'video-create' || page === 'storyboard' || page === 'cover' || page === 'batch-hd') ? ' drama-pagebody--home' : ''}`}>

            {/* ★ 逐页 ErrorBoundary + Suspense：单页炸了 / 正在加载，

                都只影响内容区，外壳与导航保持可用。

                key={page} 让切页时错误状态与 Suspense 边界一起重置。 */}

            <ErrorBoundary key={page} scope={def.name}>

              <Suspense fallback={page === 'storyboard' ? <ShotGridSkeleton /> : <PageSkeleton />}>

                {page === 'home' && <HomePage />}
                {page === 'video-create' && <VideoCreatePage />}
                {page === 'copywriting' && <CopywritingPage />}
                {page === 'cover' && <CoverPage />}
                {page === 'batch-hd' && <BatchHdPage />}

                {page === 'script' && <ScriptSetupPage onGotoStoryboard={() => go('storyboard')} />}

                {page === 'storyboard' && <StoryboardPage />}

                {page === 'style' && <StylePage />}
                {page === 'resources' && <ResourcesPage />}
                {page === 'tools' && <ToolsPage onOpenLog={() => setLogOpen(true)} />}
                {page === 'tutorials' && <TutorialsPage />}
                {page === 'changelog' && <ChangelogPage />}

                {page === 'llm' && <LlmPage />}

                {page === 'media' && <MediaPage />}

                {page === 'cloud' && <CloudPage />}

                {page === 'output' && <OutputPage />}
                {page === 'voice' && <VoicePage />}

                {page === 'episode' && <EpisodePage onOpenLog={() => setLogOpen(true)} />}

              </Suspense>

            </ErrorBoundary>

          </div>

        </main>

        {showActionBar && <ActionBar />}

      </div>



      {/* 进度 / 日志抽屉（Semi SideSheet） */}

      {/* 预览弹窗必须挂在壳层，不能塞进「进度/日志」SideSheet（关闭时弹窗不可见 → 点击无反应） */}
      <ShotPromptPreviewModal
        visible={shotPromptPreviewOpen}
        shots={shots}
        script={String(settings?.script ?? '')}
        characters={String(settings?.characters ?? '')}
        dramaName={String(settings?.drama_name ?? '')}
        onCancel={() => {
          setShotPromptPreviewOpen(false);
          clearOpenShotPromptPreviewSticky();
          setOpenShotPromptPreview(false);
        }}
        onDraftReady={async ({ rows }) => {
          // 生成成功即静默落盘（不关窗、不跳转），重开预览可直接展示合格词
          try {
            const next = applyPreviewRowsToShots(shots, rows);
            if (!next.length) return;
            await api.saveShots({ params: collect(), shots: next });
            replaceShots(next as never);
          } catch {
            /* 静默失败：仍可点「认可并导入」再试 */
          }
        }}
        onConfirm={async ({ rows }) => {
          try {
            const next = applyPreviewRowsToShots(shots, rows);
            if (!next.length) {
              say('没有可导入的分镜行，请先拆镜、按剧本生成草稿，或手填提示词', 'warn', 7000);
              return;
            }
            await api.saveShots({ params: collect(), shots: next });
            replaceShots(next as never);
            await reloadShots({ silent: true, force: true });
            setShotPromptPreviewOpen(false);
            clearOpenShotPromptPreviewSticky();
            setOpenShotPromptPreview(false);
            go('storyboard');
            say(`已导入分镜台 ${next.length} 镜（画面提示词已确认）`, 'ok', 6000);
          } catch (e) {
            say('导入分镜台失败：' + ((e as Error).message || '未知错误'), 'err', 9000);
          }
        }}
      />

      <SideSheet
        title="进度 / 日志"
        visible={logOpen}
        onCancel={() => setLogOpen(false)}
        width={520}
        placement="right"
        bodyStyle={{ padding: 16 }}
      >
        <ProgressDrawer />
      </SideSheet>

    </div>

  );

}

