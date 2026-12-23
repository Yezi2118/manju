/* ══════════════════════════════════════════════════════════════════
   进度计算 —— 全应用**唯一**的计算源。
   ⚠️ 为什么必须唯一：进度要显示在四处（顶栏 pill / 底栏 / 抽屉 / 分镜卡），
      如果各算各的就会出现「顶栏 40%、抽屉 62%」这种界面在骗人的情况。
      旧前端就是踩了这个坑才把这段抽成 jobProgressPct()。
   ══════════════════════════════════════════════════════════════════ */
import type { Snapshot } from '../api/types';

export function jobProgressPct(s: Snapshot | null | undefined): number {
  if (!s) return 0;
  const total = s.plan_total || 0;
  const done = s.plan_done || 0;
  let pct = total > 0 ? (done / total) * 100 : 0;
  const j = s.job;
  // 当前这一拍里，节点级进度换算成「占总步数的一小格」
  if (j && j.progress && j.progress.max) {
    pct = Math.min(99, pct + (j.progress.value / j.progress.max) * (100 / Math.max(total, 1)));
  }
  if (s.pipeline_state === 'done') pct = 100;
  return Math.max(0, Math.min(100, pct));
}

/** 当前阶段的中文描述（顶栏 / 底栏共用） */
export function stageText(s: Snapshot | null | undefined): string {
  if (!s) return '空闲';
  if (s.current_step) {
    return s.current_step.stage_name
      + (s.current_step.shot ? ` · 第 ${s.current_step.shot} 镜` : '');
  }
  switch (s.pipeline_state) {
    case 'done': return '全部完成';
    case 'error': return '出错';
    case 'stopped': return '已停止';
    case 'running': return '执行中';
    case 'starting': return '启动中';
    default: return '空闲';
  }
}

/** 明细行（底栏进度块下方那行） */
export function stageSub(s: Snapshot | null | undefined): string {
  if (!s) return '';
  const parts: string[] = [];
  if (s.plan_total) parts.push(`步骤 ${s.plan_done}/${s.plan_total}`);
  if (s.shots_total) {
    parts.push(`镜头 ${Math.min(s.shots_done || 0, s.shots_total)}/${s.shots_total}`);
  }
  const j = s.job;
  if (j) {
    if (j.elapsed != null) parts.push(`耗时 ${j.elapsed}s`);
    if (j.progress && j.progress.max) parts.push(`采样 ${j.progress.value}/${j.progress.max}`);
    if (j.current_label) parts.push(j.current_label);
  }
  return parts.join('　·　');
}

export const STATE_LABEL: Record<string, string> = {
  idle: '空闲', running: '执行中', done: '已完成',
  error: '出错', stopped: '已停止', starting: '启动中',
};

/** 旁路任务（定妆照/场景图等）是否在跑 */
export function runningSideTasks(s: Snapshot | null | undefined) {
  return (s?.side_tasks || []).filter((t) => t.state === 'running');
}

/** 任意任务在跑？（pipeline 或旁路）—— 顶栏 pill 的唯一判据 */
export function anyTaskRunning(s: Snapshot | null | undefined): boolean {
  const st = s?.pipeline_state;
  return st === 'running' || st === 'starting' || runningSideTasks(s).length > 0;
}

/** 旁路任务的展示文案：「定妆照生成 · 32s」；多条时只取第一条 + 计数 */
export function sideTaskText(s: Snapshot | null | undefined): string {
  const run = runningSideTasks(s);
  if (!run.length) return '';
  const t = run[0];
  const el = t.elapsed != null ? `${Math.round(t.elapsed)}s` : '…';
  const more = run.length > 1 ? ` 等 ${run.length} 项` : '';
  return `${t.name} · ${el}${more}`;
}
