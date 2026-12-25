/* ══════════════════════════════════════════════════════════════════
   底部动作条 —— 一键全流程 + 7 个阶段按钮 + 停止
   ⭐ 进度条常驻在这里（就在「一键全流程 / 生成此镜」旁边），
      与顶栏 pill / 抽屉 / 分镜卡读的是**同一个** snapshot。
   ⚠️ 底栏是 fixed 定位，其高度会随内容换行变化（实测 57px → 206px），
      所以内容区的底部留白用 CSS 变量 `--drama-actionbar-h`，
      由这里用 ResizeObserver 量真实高度写回 —— 硬编码 padding 会遮住内容。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import { Button, Divider, Modal, Progress, Tooltip, Typography } from '@douyinfe/semi-ui';
import { IconPlay, IconStop, IconRefresh } from '@douyinfe/semi-icons';
import * as api from '../api';
import type { StageKey } from '../api/types';
import { useApp } from '../store/AppContext';
import { useRunner } from '../hooks/useRunner';
import { jobProgressPct, stageSub, stageText } from '../hooks/useProgress';
import { JobStageStrip } from '../components/JobStageStrip';

const { Text, Paragraph } = Typography;

export function ActionBar() {
  const { boot, snap, busy, say, shots, shotsDirty, persistShots, settings } = useApp();
  const { run, stop, retryFailed } = useRunner();
  const barRef = useRef<HTMLElement | null>(null);

  const stages = boot?.stages || [];
  const pct = useMemo(() => jobProgressPct(snap), [snap]);
  const running = snap?.pipeline_state === 'running' || snap?.pipeline_state === 'starting';
  const done = snap?.pipeline_state === 'done';
  const failedCount = snap?.failed_steps?.length || 0;
  const errored = snap?.pipeline_state === 'error' || failedCount > 0;
  const showProgress = running || done || (errored && failedCount > 0);

  /* ⭐ 最近一次任务里最长的那条文本产物（「分镜表预览」等）。
     ⚠️ 取最长的而不是最后一条：节点会输出多条文本，
        短的是状态提示（「✅ 分镜表已出」），长的才是真正的分镜内容。 */
  const lastText = useMemo(() => {
    const outs = snap?.job?.outputs || [];
    let best: { label: string; text: string } | null = null;
    for (const o of outs) {
      for (const t of (o.texts || [])) {
        const s = String(t || '');
        if (s.length > (best?.text.length || 0)) best = { label: o.label || '输出', text: s };
      }
    }
    return best;
  }, [snap?.job?.outputs]);

  /* ⭐ 把底栏**实测高度**写进 CSS 变量，供内容区算底部留白。
     ⚠️ 用 ResizeObserver 而不是只在挂载时量一次 —— 那时布局还没稳定
        （量到 57px），之后窄屏换行把底栏撑到 102px 却没人重量，
        内容就会被永久遮住。RO 在开始观察时会立即回调一次。 */
  useLayoutEffect(() => {
    const el = barRef.current;
    if (!el) return;
    const sync = () => {
      const h = Math.round(el.getBoundingClientRect().height);
      if (h > 0) document.documentElement.style.setProperty('--drama-actionbar-h', `${h}px`);
    };
    sync();
    if (typeof ResizeObserver === 'function') {
      const ro = new ResizeObserver(sync);
      ro.observe(el);
      return () => ro.disconnect();
    }
    window.addEventListener('resize', sync);
    return () => window.removeEventListener('resize', sync);
  }, []);

  /* 进度块显示/隐藏也会改变底栏高度 */
  useEffect(() => { /* 由 RO 覆盖，这里只保证 showProgress 变化时重排一次 */ }, [showProgress]);

  /** 一键全流程 */
  const onFull = useCallback(async () => {
    const script = String(settings.script ?? '');
    if (!script.trim() && !boot?.settings?.reuse_csv) {
      say('请先在「剧本」页粘贴或上传剧本', 'warn');
      return;
    }
    await run({ mode: 'full' });
  }, [boot, run, say, settings.script]);

  /** 分阶段执行（loop 阶段要问跑哪些镜） */
  const onStage = useCallback(async (st: { key: StageKey; name: string; loop: boolean }) => {
    if (busy) { say('已有任务在跑', 'warn'); return; }
    // ⚠️ 阶段执行前先落盘分镜，否则后端读到的是旧提示词
    if (shotsDirty) {
      try { await persistShots({ silent: true }); }
      catch (e) { say('保存分镜表失败：' + (e as Error).message, 'err'); return; }
    }
    let which: 'all' | number[] = 'all';
    if (st.loop) {
      const total = shots.length;
      const ans = window.prompt(
        `「${st.name}」一次只做一镜，会自动循环。\n\n要跑哪些镜头？\n`
        + `  all = 全部（共 ${total} 镜）\n  3   = 只跑第 3 镜\n  1-5 = 跑第 1~5 镜`,
        'all',
      );
      if (ans === null) return;
      const a = ans.trim().toLowerCase();
      if (a === 'all' || a === '') which = 'all';
      else if (/^\d+$/.test(a)) which = [Number(a)];
      else if (/^\d+\s*-\s*\d+$/.test(a)) {
        const m = a.match(/^(\d+)\s*-\s*(\d+)$/)!;
        const lo = Number(m[1]), hi = Number(m[2]);
        const arr: number[] = [];
        for (let i = lo; i <= hi; i++) arr.push(i);
        which = arr;
      } else { say('镜头范围写法不对，请用 all / 3 / 1-5', 'err'); return; }
    }
    const costShots = which === 'all' ? shots.length : which.length;
    await run({ mode: 'stage', stage: st.key, shots: which }, { costShots });
  }, [busy, persistShots, run, say, shots.length, shotsDirty]);

  return (
    <footer className="drama-actionbar" ref={barRef}>
      <Button
        theme="solid" type="primary" icon={<IconPlay />}
        onClick={onFull} disabled={busy}
        title="区零 → 区一 → 区二 → 静转动 → 配音 → 字幕 → 合成，一次跑完"
      >
        一键全流程
      </Button>

      <Divider layout="vertical" margin="4px" />

      <Text type="tertiary" size="small" style={{ whiteSpace: 'nowrap' }}>分步：</Text>
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        {stages.map((st) => (
          <Tooltip
            key={st.key}
            content={st.desc + (st.loop ? '（会按镜头数循环，可指定镜号）' : '')}
          >
            <Button
              size="small"
              disabled={busy}
              onClick={() => onStage({ key: st.key, name: st.name, loop: st.loop })}
            >
              {st.name.replace(/^区[零一二] · /, '').replace(' · ', ' ')}
            </Button>
          </Tooltip>
        ))}
      </div>

      {/* ⭐ 项目进度阶段条：常驻显示（空闲时全灰，跑起来点亮）。
          原来只在跑批时出现——用户空闲时根本找不到「项目进度」在哪。 */}
      <JobStageStrip compact style={{ flex: '1 1 auto', minWidth: 0, order: -1 }} />

      {/* 进度条（跑批/结束时显示：百分比行 + 明细行） */}
      {showProgress && (
        <div className="drama-ab-progress">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Text size="small" style={{ whiteSpace: 'nowrap', flex: '0 0 auto' }}>
              {stageText(snap)}
            </Text>
            <Progress
              percent={Number(pct.toFixed(1))}
              showInfo={false}
              size="small"
              style={{ flex: '1 1 auto', minWidth: 100 }}
              stroke={done ? 'var(--semi-color-success)' : undefined}
            />
            <Text
              size="small"
              strong
              style={{ fontVariantNumeric: 'tabular-nums', flex: '0 0 auto', minWidth: 38 }}
            >
              {Math.round(pct)}%
            </Text>
          </div>
          <div className="drama-ab-sub">{stageSub(snap) || '　'}</div>
        </div>
      )}

      <span style={{ flex: '1 1 auto' }} />

      {/* ⭐⭐ 刚跑完时有文本产物（如「分镜表预览」），这里给一个**明确入口**。
          ── 为什么需要（真实反馈）──────────────────────────────────
          以前文本产物只出现在明细行末尾（`[分镜表预览] ...`），
          被截断、不可点、也没有任何「点这里看」的提示。
          用户跑完区一，看到「全部完成」却找不到分镜表，只能去翻文件系统。
          这里直接给一个「查看分镜表」按钮，点了弹全文。 */}
      {lastText && (
        <Button
          size="small" theme="light" type="primary"
          onClick={() => {
            Modal.info({
              title: `${lastText.label} · 文本输出`,
              width: 720, okText: '关闭', hasCancel: false,
              content: (
                <Paragraph style={{
                  whiteSpace: 'pre-wrap', maxHeight: 460, overflow: 'auto',
                  fontSize: 12.5, lineHeight: 1.85,
                }}>{lastText.text}</Paragraph>
              ),
            });
          }}
        >查看{lastText.label}</Button>
      )}

      {failedCount > 0 && !running && (
        <Button
          size="small" theme="solid" type="warning"
          icon={<IconRefresh />}
          disabled={busy}
          onClick={() => void retryFailed()}
          title="只重跑失败镜；成功镜跳过，不重计费"
        >只重试失败镜（{failedCount}）</Button>
      )}

      <Button
        size="small" onClick={() => void api.openPath(String(boot?.episode?.dir || ''))}
        disabled={!boot?.episode?.dir}
      >打开剧集目录</Button>

      {running && (
        <Button
          theme="solid" type="danger" size="small" icon={<IconStop />}
          onClick={() => void stop()}
        >停止</Button>
      )}
    </footer>
  );
}
