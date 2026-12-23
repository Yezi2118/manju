/* ══════════════════════════════════════════════════════════════════
   顶部导航区
   · 品牌（⭐ nowrap + 不被压缩，否则窄屏中文逐字换行把顶栏撑高）
   · 右侧用户区：头像 / 分享 / 设置（六项：全局·主题·日志·缓存·分身·关于）
   · 连接状态（ComfyUI）+ 云开关 + 进度 pill（运行中）
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Button, Dropdown, Modal, Tag, Tooltip, Typography } from '@douyinfe/semi-ui';
import {
  IconColorPalette, IconServer, IconMenu,
  IconShareStroked, IconSettingStroked, IconInfoCircle,
} from '@douyinfe/semi-icons';
import { useApp } from '../store/AppContext';
import { jobProgressPct, sideTaskText } from '../hooks/useProgress';
import { CloudSwitch } from './CloudSwitch';
import { GlobalSettingsModal } from '../components/GlobalSettingsModal';
import { OPEN_SETTINGS_EVENT, CLOSE_SETTINGS_EVENT } from '../hotkeys';
import { dismissShotPromptPreview } from './pages';
import {
  SKINS, SKIN_DESC, SKIN_LABEL, SKIN_SWATCH, applySkin,
  readStoredSkin, type SkinName,
} from '../theme/skins';

const APP_VERSION = '0.1.0';

/** 工作流修改时间 → chip 里用的短格式（MM-DD HH:mm）。
 *  ⚠️ 这里原来直接渲染后端给的整串 "2026-11-29 22:14:16"，
 *     顶栏一窄就被 chip 自身的 overflow:hidden 截成「2026-11-」，
 *     看着像渲染坏了。完整时间放 Tooltip，chip 只留够认得出的部分。 */
function shortMtime(s?: string): string {
  const m = /^\d{4}-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(String(s || ''));
  return m ? `${m[1]}-${m[2]} ${m[3]}:${m[4]}` : String(s || '');
}

/** 抽象渐变头像（非真人/非 IP），仅作占位视觉 */
function AvatarMark() {
  return (
    <svg className="drama-topbar-avatar-svg" viewBox="0 0 32 32" width="28" height="28" aria-hidden="true">
      <defs>
        <linearGradient id="dramaAvatarBg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#7dd3fc" />
          <stop offset="55%" stopColor="#a78bfa" />
          <stop offset="100%" stopColor="#f0abfc" />
        </linearGradient>
        <linearGradient id="dramaAvatarHair" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#38bdf8" />
          <stop offset="100%" stopColor="#2563eb" />
        </linearGradient>
      </defs>
      <circle cx="16" cy="16" r="16" fill="url(#dramaAvatarBg)" />
      {/* hair mass */}
      <ellipse cx="16" cy="11" rx="11" ry="9" fill="url(#dramaAvatarHair)" opacity="0.95" />
      <path d="M5 14c2-6 8-9 11-9s9 3 11 9c-2-1-4-1-6 0-2-2-4-3-5-3s-3 1-5 3c-2-1-4-1-6 0z" fill="#1d4ed8" opacity="0.55" />
      {/* face oval */}
      <ellipse cx="16" cy="18.5" rx="7.2" ry="7.8" fill="#fff7ed" />
      {/* eyes */}
      <ellipse cx="12.8" cy="18" rx="1.6" ry="2.1" fill="#0ea5e9" />
      <ellipse cx="19.2" cy="18" rx="1.6" ry="2.1" fill="#0ea5e9" />
      <circle cx="13.2" cy="17.4" r="0.55" fill="#e0f2fe" />
      <circle cx="19.6" cy="17.4" r="0.55" fill="#e0f2fe" />
      {/* soft smile */}
      <path d="M13.5 22.2c1.2 1.1 3.8 1.1 5 0" fill="none" stroke="#fb7185" strokeWidth="1.1" strokeLinecap="round" />
    </svg>
  );
}


function listDramaFrontendCacheKeys(): string[] {
  const keys: string[] = [];
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith('drama.')) keys.push(`local:${k}`);
    }
  } catch { /* 忽略 */ }
  try {
    for (let i = 0; i < sessionStorage.length; i++) {
      const k = sessionStorage.key(i);
      if (k && k.startsWith('drama.')) keys.push(`session:${k}`);
    }
  } catch { /* 忽略 */ }
  return keys.sort();
}

function clearDramaFrontendCache(): { removed: number; keys: string[] } {
  const keys = listDramaFrontendCacheKeys();
  let n = 0;
  for (const raw of keys) {
    const [scope, ...rest] = raw.split(':');
    const k = rest.join(':');
    try {
      if (scope === 'local') localStorage.removeItem(k);
      else if (scope === 'session') sessionStorage.removeItem(k);
      n += 1;
    } catch { /* 忽略 */ }
  }
  return { removed: n, keys };
}

export function TopBar({ onOpenLog, onToggleNav }: {
  onOpenLog: () => void;
  /** ≤768px 时顶栏出现的菜单按钮 —— 打开左侧抽屉 */
  onToggleNav?: () => void;
}) {
  const { boot, snap, say } = useApp();
  const [skin, setSkin] = useState<SkinName>(() => readStoredSkin());
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [globalOpen, setGlobalOpen] = useState(false);
  const [gsTab, setGsTab] = useState<string | undefined>(undefined);
  const [gsSection, setGsSection] = useState<'txt' | 'img' | 'vid' | undefined>(undefined);
  const [aboutOpen, setAboutOpen] = useState(false);

  /* 快捷键 / 其它模块：dispatch CustomEvent('drama:open-settings', { detail: { tab } }) */
  useEffect(() => {
    const onOpen = (ev: Event) => {
      const detail = (ev as CustomEvent<{ tab?: string; section?: 'txt' | 'img' | 'vid' }>).detail;
      try { dismissShotPromptPreview(); } catch { /* */ }
      if (detail?.tab) setGsTab(detail.tab);
      setGsSection(detail?.section);
      setGlobalOpen(true);
    };
    window.addEventListener(OPEN_SETTINGS_EVENT, onOpen);
    const onCloseEv = () => {
      setGlobalOpen(false);
      setGsTab(undefined);
      setGsSection(undefined);
      setSettingsOpen(false);
    };
    window.addEventListener(CLOSE_SETTINGS_EVENT, onCloseEv);
    return () => {
      window.removeEventListener(OPEN_SETTINGS_EVENT, onOpen);
      window.removeEventListener(CLOSE_SETTINGS_EVENT, onCloseEv);
    };
  }, []);

  /* 皮肤切换：只改两个属性，不重建 DOM —— 所以是瞬间的 */
  const switchSkin = useCallback((s: SkinName) => {
    const html = document.documentElement;
    html.classList.add('skin-anim');
    window.setTimeout(() => html.classList.remove('skin-anim'), 260);
    applySkin(s);
    setSkin(s);
  }, []);

  /* 外部（?skin= 或别的组件）改了皮肤时同步按钮态 */
  useEffect(() => {
    const obs = new MutationObserver(() => {
      const cur = document.documentElement.getAttribute('data-skin') as SkinName | null;
      if (cur && cur !== skin) setSkin(cur);
    });
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-skin'] });
    return () => obs.disconnect();
  }, [skin]);

  const pct = useMemo(() => jobProgressPct(snap), [snap]);
  const comfy = boot?.comfy;
  const pipelineRunning = snap?.pipeline_state === 'running' || snap?.pipeline_state === 'starting';
  const sideText = useMemo(() => sideTaskText(snap), [snap]);
  const running = pipelineRunning || !!sideText;

  const doShare = useCallback(async () => {
    const url = (typeof window !== 'undefined' && window.location?.href)
      ? window.location.href
      : 'http://127.0.0.1:8760/ui/';
    try {
      await navigator.clipboard.writeText(url);
      say('链接已复制', 'ok');
    } catch {
      try {
        const ta = document.createElement('textarea');
        ta.value = url;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
        say('链接已复制', 'ok');
      } catch {
        say('复制失败（浏览器拒绝了剪贴板权限）', 'warn');
      }
    }
  }, [say]);

  /** 先关设置下拉，再开弹层，避免 Semi Dropdown 与 Modal/SideSheet 抢焦点导致「点了没内容」 */
  const afterMenu = useCallback((fn: () => void) => {
    setSettingsOpen(false);
    window.setTimeout(fn, 0);
  }, []);

  const doClearCache = useCallback(() => {
    const pending = listDramaFrontendCacheKeys();
    Modal.confirm({
      title: '清理本地缓存',
      width: 480,
      okText: '清理',
      cancelText: '取消',
      content: (
        <div style={{ lineHeight: 1.7, fontSize: 13 }}>
          <p style={{ marginTop: 0 }}>
            将删除本机浏览器里以 <code>drama.</code> 开头的 localStorage / sessionStorage
            （主题、快捷键、音效、部分页面记忆等），共 <b>{pending.length}</b> 项。
          </p>
          <p style={{ color: 'var(--semi-color-text-2)', marginBottom: 8 }}>
            不会删剧集文件、分镜 CSV、Comfy 模型或后端 settings.json。
          </p>
          {pending.length > 0 ? (
            <pre style={{
              maxHeight: 160, overflow: 'auto', margin: 0, padding: 8,
              background: 'var(--semi-color-fill-0)', borderRadius: 4, fontSize: 12,
            }}>{pending.join('\n')}</pre>
          ) : (
            <p style={{ color: 'var(--semi-color-text-2)' }}>当前没有可清理的前端缓存项。</p>
          )}
        </div>
      ),
      onOk: () => {
        const { removed } = clearDramaFrontendCache();
        if (removed === 0) {
          say('没有可清理的前端缓存', 'info', 4000);
        } else {
          say(`已清理 ${removed} 项前端缓存（建议刷新页面使主题/快捷键完全复位）`, 'ok', 6000);
        }
      },
    });
  }, [say]);

  const doOpenClone = useCallback(() => {
    const url = location.href;
    let win: Window | null = null;
    try {
      win = window.open(url, '_blank', 'noopener,noreferrer');
    } catch {
      win = null;
    }
    if (win) {
      say('已打开分身窗口（同一编排地址的第二个标签页）', 'ok', 4000);
      return;
    }
    Modal.info({
      title: '启动分身',
      width: 480,
      okText: '关闭',
      hasCancel: false,
      content: (
        <div style={{ lineHeight: 1.7, fontSize: 13 }}>
          <p style={{ marginTop: 0 }}>
            浏览器拦截了弹窗。请允许本站弹窗后重试，或手动新开标签访问：
          </p>
          <p style={{ wordBreak: 'break-all' }}><code>{url}</code></p>
          <Button
            theme="solid"
            type="primary"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(url);
                say('链接已复制', 'ok');
              } catch {
                say('复制失败（浏览器拒绝了剪贴板权限）', 'warn');
              }
            }}
          >复制链接</Button>
        </div>
      ),
    });
  }, [say]);


  const themeMenu = (
    <Dropdown.Menu>
      {SKINS.map((s) => (
        <Dropdown.Item
          key={s}
          active={s === skin}
          onClick={() => switchSkin(s)}
          icon={(
            <span style={{
              display: 'inline-flex', width: 30, height: 16, borderRadius: 3,
              overflow: 'hidden', border: '1px solid var(--semi-color-border)',
            }}>
              {SKIN_SWATCH[s].map((c, i) => (
                <i key={i} style={{ flex: 1, background: c }} />
              ))}
            </span>
          )}
        >
          {`${SKIN_LABEL[s]}（${SKIN_DESC[s]}）`}
        </Dropdown.Item>
      ))}
    </Dropdown.Menu>
  );

  const settingsMenu = (
    <Dropdown.Menu>
      <Dropdown.Item onClick={() => afterMenu(() => {
        try { dismissShotPromptPreview(); } catch { /* */ }
        setGsTab(undefined);
        setGsSection(undefined);
        setGlobalOpen(true);
      })}>
        全局设置
      </Dropdown.Item>
      <Dropdown
        trigger="hover"
        position="rightTop"
        render={themeMenu}
        mouseEnterDelay={100}
        mouseLeaveDelay={150}
      >
        <Dropdown.Item icon={<IconColorPalette />}>
          切换主题
        </Dropdown.Item>
      </Dropdown>
      <Dropdown.Item onClick={() => afterMenu(() => {
        onOpenLog();
        try { window.dispatchEvent(new Event('drama:open-log')); } catch { /* ignore */ }
      })}>
        运行日志
      </Dropdown.Item>
      <Dropdown.Item onClick={() => afterMenu(() => { doClearCache(); })}>
        清理缓存
      </Dropdown.Item>
      <Dropdown.Item onClick={() => afterMenu(() => { doOpenClone(); })}>
        启动分身
      </Dropdown.Item>
      <Dropdown.Item
        icon={<IconInfoCircle />}
        onClick={() => afterMenu(() => { setAboutOpen(true); })}
      >
        关于软件
      </Dropdown.Item>
    </Dropdown.Menu>
  );

  return (
    <header className="drama-topbar">
      {/* ≤768px 才显示（CSS 控制）——打开左侧抽屉 */}
      {onToggleNav && (
        <Button
          className="drama-navtoggle"
          size="small" icon={<IconMenu />}
          theme="borderless" type="tertiary"
          onClick={onToggleNav}
          aria-label="打开菜单"
        />
      )}
      <div className="drama-brand">
        <span className="drama-brand-logo">🎬</span>
        <span className="drama-brand-text">漫剧桌面端</span>
      </div>

      <div className="drama-topbar-right">
        {/* ⭐ 进度 pill：抽屉默认收起时用户看不到任何百分比，所以吸在顶部。
            覆盖两类任务：pipeline（zone 流程）与旁路（定妆照/场景图等同步请求）。 */}
        {running && (
          <span className="drama-runpill" onClick={onOpenLog} style={{ cursor: 'pointer' }}
            title="点开看进度与日志">
            <span className="drama-runpill-text">
              {pipelineRunning
                ? (snap?.current_step
                  ? snap.current_step.stage_name
                    + (snap.current_step.shot ? ` · 第 ${snap.current_step.shot} 镜` : '')
                  : '执行中')
                : sideText}
            </span>
            {pipelineRunning ? (
              <>
                <span className="drama-runpill-bar"><i style={{ width: `${pct}%` }} /></span>
                <span className="drama-runpill-pct">{Math.round(pct)}%</span>
              </>
            ) : (
              <span className="drama-runpill-pct">运行中…</span>
            )}
          </span>
        )}

        {/* ⭐ 云服务器开关：开机 / 关机 / 打开，全部在顶栏一点即达。 */}
        <CloudSwitch />

        {/* 连接状态 */}
        <Tooltip content={comfy?.desc || '未检测'}>
          <Tag
            color={comfy?.ok ? 'green' : 'red'}
            prefixIcon={<IconServer />}
            size="small"
            style={{ cursor: 'default' }}
          >
            {comfy?.ok ? 'ComfyUI 已连接' : 'ComfyUI 未连接'}
          </Tag>
        </Tooltip>

        {/* 工作流信息（有空间时保留） */}
        {boot?.workflow?.nodes ? (
          <Tooltip content={`${boot.workflow.path || ''}${boot.workflow.mtime ? ' · ' + boot.workflow.mtime : ''}`}>
            <Tag color="blue" size="small" className="drama-topbar-wftag" style={{ cursor: 'default' }}>
              工作流 {boot.workflow.nodes} 节点 · {shortMtime(boot.workflow.mtime)}
            </Tag>
          </Tooltip>
        ) : null}

        {/* 右上角用户簇：头像 | 分享 | 设置（对齐创客AI 截图；无 OS 窗控） */}
        <div className="drama-topbar-user">
          <Tooltip content="漫剧桌面端">
            <span className="drama-topbar-avatar" role="img" aria-label="漫剧桌面端">
              <AvatarMark />
            </span>
          </Tooltip>

          <Button
            className="drama-btn-share"
            size="small"
            icon={<IconShareStroked />}
            onClick={() => { void doShare(); }}
          >分享</Button>

          <Dropdown
            trigger="click"
            position="bottomRight"
            visible={settingsOpen}
            onVisibleChange={setSettingsOpen}
            render={settingsMenu}
          >
            <Button
              className={`drama-btn-settings${settingsOpen ? ' is-open' : ''}`}
              size="small"
              icon={<IconSettingStroked />}
              aria-expanded={settingsOpen}
            >设置</Button>
          </Dropdown>
        </div>
      </div>

      <GlobalSettingsModal
        visible={globalOpen}
        initialTab={gsTab}
        initialSection={gsSection}
        onClose={() => { setGlobalOpen(false); setGsTab(undefined); setGsSection(undefined); }}
      />

      <Modal
        title="关于软件"
        visible={aboutOpen}
        onCancel={() => setAboutOpen(false)}
        footer={(
          <Button theme="solid" type="primary" onClick={() => setAboutOpen(false)}>关闭</Button>
        )}
        width={480}
        maskClosable
      >
        <Typography.Title heading={5} style={{ marginTop: 0 }}>漫剧桌面端</Typography.Title>
        <Typography.Paragraph>版本 {APP_VERSION}</Typography.Paragraph>
        <Typography.Paragraph>
          编排服务：http://127.0.0.1:8760（本机固定端口）
        </Typography.Paragraph>
        <Typography.Paragraph>
          ComfyUI：{comfy?.ok ? '已连接' : '未连接'}
          {comfy?.desc ? ` | ${comfy.desc}` : ''}
        </Typography.Paragraph>
        {boot?.workflow?.nodes != null ? (
          <Typography.Paragraph>
            工作流 {boot.workflow.nodes} 节点
            {boot.workflow.mtime ? ` | ${boot.workflow.mtime}` : ''}
          </Typography.Paragraph>
        ) : (
          <Typography.Paragraph type="tertiary">工作流信息尚未加载</Typography.Paragraph>
        )}
        {String(boot?.settings?.root || '').trim() ? (
          <Typography.Paragraph type="tertiary" style={{ wordBreak: 'break-all' }}>
            默认项目根：{String(boot?.settings?.root)}
          </Typography.Paragraph>
        ) : null}
        <Typography.Paragraph type="tertiary" style={{ fontSize: 12 }}>
          「运行日志」打开右侧进度/日志抽屉；「清理缓存」只清浏览器 drama.* 键；「启动分身」新开同址标签页。
        </Typography.Paragraph>
      </Modal>
    </header>
  );
}
