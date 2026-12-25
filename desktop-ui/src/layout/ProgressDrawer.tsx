/* ══════════════════════════════════════════════════════════════════
   进度 / 日志抽屉
   · 大号百分比 + 进度条（与顶栏 pill / 底栏 / 分镜卡同一个数）
   · 产物列表（打开 / 查看 / 复制）
   · 日志（流水线日志 + 当前任务日志合并）
   · 错误横幅（job_errors 显式呈现 —— 不能只看 HTTP 状态码）
   ══════════════════════════════════════════════════════════════════ */
import { useEffect, useMemo, useRef } from 'react';
import {
  Button, Modal, Progress, Tag, Typography,
} from '@douyinfe/semi-ui';
import * as api from '../api';
import type { OutputGroup } from '../api/types';
import { useApp } from '../store/AppContext';
import { useRunner } from '../hooks/useRunner';
import { STATE_LABEL, jobProgressPct, stageSub, stageText } from '../hooks/useProgress';
import { JobStageStrip } from '../components/JobStageStrip';

const { Text, Paragraph } = Typography;

export function ProgressDrawer() {
  const { snap, say, boot, busy } = useApp();
  const { retryFailed } = useRunner();
  const logRef = useRef<HTMLDivElement | null>(null);

  const pct = useMemo(() => jobProgressPct(snap), [snap]);
  const j = snap?.job;

  /* 日志：流水线日志 + 当前任务日志合并（旧前端就是这么做的） */
  const lines = useMemo(() => {
    const out: { t?: string; level?: string; text: string }[] = [];
    (snap?.pipeline_log || []).forEach((l) => out.push({ level: l.level, text: l.text }));
    (j?.log || []).forEach((l) => out.push(l));
    return out.slice(-300);
  }, [snap?.pipeline_log, j?.log]);

  /* 自动滚到底（用户往上翻时不打断） */
  useEffect(() => {
    const el = logRef.current;
    if (!el) return;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
    if (atBottom) el.scrollTop = el.scrollHeight;
  }, [lines]);

  const outputs: OutputGroup[] = j?.outputs || [];
  const state = snap?.pipeline_state || 'idle';

  const openOutput = async (o: OutputGroup, filename: string, sub?: string, isAbs?: boolean) => {
    let p: string;
    if (isAbs) {
      p = filename;
    } else {
      const root = String(boot?.settings?.root || '').replace(/\\/g, '/').replace(/\/+$/, '');
      const name = String(boot?.settings?.drama_name || '我的漫剧');
      // 图片落在 shots/，视频落在 clips/，按文件名粗判
      const folder = /\.(mp4|webm|gif|mov|mkv)$/i.test(filename) ? 'clips/' : 'shots/';
      p = `${root}/${name}/${folder}${sub ? sub + '/' : ''}${filename}`;
    }
    try { await api.openPath(p); } catch (e) { say('打开失败：' + (e as Error).message, 'err'); }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {/* ⭐ 项目进度：七段阶段条（唯一计算源 jobStageStates） */}
      <div>
        <Text strong size="small">项目进度</Text>
        <div style={{ marginTop: 8 }}>
          <JobStageStrip />
        </div>
      </div>

      {/* 正在运行的任务（pipeline 当前步 + 旁路任务）+ 最近完成的旁路任务 */}
      {(() => {
        const side = snap?.side_tasks || [];
        const run = side.filter((t) => t.state === 'running');
        const done = side.filter((t) => t.state !== 'running').slice(-4).reverse();
        if (!run.length && !done.length && state !== 'running') return null;
        return (
          <div>
            <Text strong size="small">正在运行的任务</Text>
            <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 6 }}>
              {state === 'running' && (
                <div className="drama-out-row">
                  <Tag size="small" color="blue">流水线</Tag>
                  <span className="drama-out-name">{stageText(snap)}</span>
                  <span style={{ fontSize: 12, opacity: 0.75 }}>{Math.round(pct)}%</span>
                </div>
              )}
              {run.map((t, i) => (
                <div className="drama-out-row" key={`r${i}`}>
                  <Tag size="small" color="blue">{t.name}</Tag>
                  <span className="drama-out-name" title={t.detail}>{t.detail || '执行中…'}</span>
                  <span style={{ fontSize: 12, opacity: 0.75 }}>
                    {t.elapsed != null ? `${Math.round(t.elapsed)}s` : '…'}
                  </span>
                </div>
              ))}
              {run.length === 0 && state !== 'running' && (
                <Text type="tertiary" size="small">当前没有运行中的任务</Text>
              )}
              {done.map((t, i) => (
                <div className="drama-out-row" key={`d${i}`} title={t.err || ''}>
                  <Tag size="small" color={t.state === 'ok' ? 'green' : 'red'}>{t.name}</Tag>
                  <span className="drama-out-name">{t.state === 'ok' ? '完成' : (t.err || '失败')}</span>
                  <span style={{ fontSize: 12, opacity: 0.75 }}>
                    {t.elapsed != null ? `${Math.round(t.elapsed)}s` : ''}
                  </span>
                </div>
              ))}
            </div>
          </div>
        );
      })()}

      {/* 状态 + 大号百分比 */}
      <div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
          <Tag
            color={state === 'error' ? 'red' : state === 'done' ? 'green'
              : state === 'running' ? 'blue' : 'grey'}
          >
            {STATE_LABEL[state] || state}
          </Tag>
          <Text type="tertiary" size="small">{stageText(snap)}</Text>
        </div>
        <Progress percent={Number(pct.toFixed(1))} showInfo={false} />
        <div style={{
          display: 'flex', alignItems: 'baseline', gap: 8, marginTop: 6,
        }}>
          <span style={{
            fontSize: 26, fontWeight: 600, fontVariantNumeric: 'tabular-nums',
            color: 'var(--semi-color-primary)',
          }}>{Math.round(pct)}%</span>
          <Text type="tertiary" size="small">{stageSub(snap) || '空闲'}</Text>
        </div>
      </div>

      {/* 错误（job_errors 必须显式呈现） */}
      {(snap?.job_errors?.length || 0) > 0 && (
        <div style={{
          padding: 10, borderRadius: 4, fontSize: 12.5, lineHeight: 1.8,
          background: 'var(--semi-color-danger-light-default)',
          color: 'var(--semi-color-danger)',
        }}>
          <b>执行出错</b>
          {snap!.job_errors.map((e, i) => <div key={i}>· {e}</div>)}
          {(snap?.failed_steps?.length || 0) > 0 && (
            <div style={{ marginTop: 8 }}>
              <Button
                size="small" theme="solid" type="warning"
                disabled={busy}
                onClick={() => void retryFailed()}
              >只重试失败镜（{snap!.failed_steps!.length}）</Button>
              <div style={{ marginTop: 4, opacity: 0.85, fontSize: 12 }}>
                成功镜跳过，不重跑、不重计费。批量仍受资产批准门闸（单镜旁路）。
              </div>
            </div>
          )}
        </div>
      )}

      {/* 产物列表 */}
      <div>
        <Text strong size="small">产物</Text>
        <div style={{ marginTop: 8 }}>
          {outputs.length === 0
            ? <Text type="tertiary" size="small">还没有产物</Text>
            : outputs.map((o, oi) => (
              <div key={oi} style={{ marginBottom: 8 }}>
                {(o.files || []).map((f, fi) => (
                  <div className="drama-out-row" key={`f${fi}`}>
                    <Tag size="small" color="blue">{o.label}</Tag>
                    <span className="drama-out-name" title={f.filename}>{f.filename}</span>
                    <Button
                      size="small" theme="borderless"
                      onClick={() => void openOutput(o, f.filename, f.subfolder, f.type === 'abs')}
                    >打开</Button>
                  </div>
                ))}
                {(o.texts || []).map((t, ti) => (
                  <div className="drama-out-row" key={`t${ti}`}>
                    <Tag size="small" color="green">{o.label}</Tag>
                    <span className="drama-out-name" title={t.slice(0, 800)}>
                      {t.length > 90 ? t.slice(0, 90) + '…' : t}
                    </span>
                    <Button
                      size="small" theme="borderless"
                      onClick={() => {
                        // 文本产物用 Modal 展示全文（避免再叠一层抽屉）
                        Modal.info({
                          title: `${o.label} · 文本输出`,
                          width: 680, okText: '关闭', hasCancel: false,
                          content: (
                            <Paragraph style={{
                              whiteSpace: 'pre-wrap', maxHeight: 420, overflow: 'auto',
                              fontSize: 12.5, lineHeight: 1.8,
                            }}>{t}</Paragraph>
                          ),
                        });
                      }}
                    >查看</Button>
                    <Button
                      size="small" theme="borderless"
                      onClick={async () => {
                        try {
                          await navigator.clipboard.writeText(t);
                          say('已复制到剪贴板', 'ok', 2500);
                        } catch { say('复制失败（浏览器拒绝了剪贴板权限）', 'warn'); }
                      }}
                    >复制</Button>
                  </div>
                ))}
              </div>
            ))}
        </div>
      </div>

      {/* 日志 */}
      <div>
        <Text strong size="small">日志</Text>
        <div className="drama-log" ref={logRef} style={{ marginTop: 8 }}>
          {lines.length === 0
            ? (
              <div style={{ padding: '12px 4px', lineHeight: 1.7 }}>
                <Text type="tertiary" size="small" style={{ display: 'block' }}>
                  暂无运行日志。开始原创、单镜出图、合成或云任务后，流水线与任务日志会滚动显示在这里。
                </Text>
                <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 6 }}>
                  当前状态：{STATE_LABEL[state] || state} · 进度 {Math.round(pct)}%
                </Text>
              </div>
            )
            : lines.map((l, i) => (
              <div className="drama-log-line" key={i}>
                {l.t ? <span className="t">{l.t}</span> : null}
                <span className={l.level ? `level-${l.level}` : ''}>{l.text}</span>
              </div>
            ))}
        </div>
      </div>
    </div>
  );
}
