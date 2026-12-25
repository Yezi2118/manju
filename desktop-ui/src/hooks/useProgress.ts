/* ══════════════════════════════════════════════════════════════════
   进度计算 —— 全应用**唯一**的计算源。
   ⚠️ 为什么必须唯一：进度要显示在四处（顶栏 pill / 底栏 / 抽屉 / 分镜卡），
      如果各算各的就会出现「顶栏 40%、抽屉 62%」这种界面在骗人的情况。
      旧前端就是踩了这个坑才把这段抽成 jobProgressPct()。
   ══════════════════════════════════════════════════════════════════ */
import type { Snapshot, StageKey } from '../api/types';

/** 七段流水线槽位（视频三引擎并成一个「视频」槽）。与 app.py FULL_ORDER 一致。 */
export const PIPELINE_SLOTS: { id: string; label: string; keys: StageKey[] }[] = [
  { id: 'zone0', label: '剧本', keys: ['zone0'] },
  { id: 'zone1', label: '分镜', keys: ['zone1'] },
  { id: 'zone2', label: '出图', keys: ['zone2'] },
  { id: 'video', label: '视频', keys: ['i2v', 't2v', 'r2v', 'vid_direct'] },
  { id: 'voice', label: '配音', keys: ['voice'] },
  { id: 'srt', label: '字幕', keys: ['srt'] },
  { id: 'compose', label: '合成', keys: ['compose'] },
];

export function stageSlot(key: StageKey | null | undefined): string {
  if (!key) return '';
  const hit = PIPELINE_SLOTS.find((s) => s.keys.includes(key));
  return hit ? hit.id : '';
}

/** 一个流水线槽位的运行时状态（阶段条的唯一数据源） */
export interface StageState {
  id: string;
  label: string;
  state: 'pending' | 'running' | 'done' | 'error';
  /** loop 阶段的镜级进度（出图 8/26） */
  shots?: { done: number; total: number };
  /** 本任务里该槽位失败的镜数 */
  failed?: number;
}

/** ⭐ 项目进度：把快照换算成 7 段槽位状态。
 *  规则（不谎报）：
 *  · 只有**本任务计划内**的槽位才标 done/running —— 单跑配音时剧本/分镜保持 pending；
 *  · 计划内判定：current_step 命中 或 step_results/failed_steps 里有该阶段；
 *  · 失败镜数从 failed_steps 聚合（阶段条上标红）。 */
export function jobStageStates(s: Snapshot | null | undefined): StageState[] {
  const idle = PIPELINE_SLOTS.map((sl) => ({
    id: sl.id, label: sl.label, state: 'pending' as const,
  }));
  if (!s) return idle;
  const cur = s.current_step ? stageSlot(s.current_step.stage) : '';
  const active = s.pipeline_state === 'running' || s.pipeline_state === 'starting';

  const results = s.step_results || [];
  const failed = s.failed_steps || [];
  const out: StageState[] = PIPELINE_SLOTS.map((sl) => {
    const mine = results.filter((r) => stageSlot(r.stage) === sl.id);
    const mineFail = failed.filter((f) => stageSlot(f.stage) === sl.id);
    const inPlan = cur === sl.id || mine.length > 0 || mineFail.length > 0;
    if (!inPlan) return { id: sl.id, label: sl.label, state: 'pending' as const };
    const okN = mine.filter((r) => r.status === 'ok').length;
    const errN = mine.length - okN;
    const isRunning = active && cur === sl.id;
    // 镜级进度：running 时用全局 shots 计数（单循环阶段任务下等价），结束后用结果
    let shots: { done: number; total: number } | undefined;
    if (sl.keys.length && (mine.some((r) => r.shot != null) || (isRunning && s.shots_total))) {
      const total = Math.max(okN + errN, isRunning ? (s.shots_total || 0) : 0);
      if (total > 0) shots = { done: isRunning ? Math.min(s.shots_done || 0, total) : okN, total };
    }
    let state: StageState['state'];
    if (isRunning) state = 'running';
    else if (mineFail.length > 0 || (errN > 0 && okN === 0)) state = 'error';
    else if (okN > 0 || (mineFail.length === 0 && errN === 0 && mine.length > 0)) state = 'done';
    else state = 'pending';
    return {
      id: sl.id, label: sl.label, state,
      shots,
      failed: mineFail.length || undefined,
    };
  });
  return out;
}

/** 预计剩余时间（running 且有历史速率时才有值）：「约 12 分钟」 */
export function jobEtaText(s: Snapshot | null | undefined): string {
  if (!s) return '';
  const active = s.pipeline_state === 'running' || s.pipeline_state === 'starting';
  if (!active) return '';
  const done = s.plan_done || 0;
  const total = s.plan_total || 0;
  const elapsed = s.job?.elapsed;
  if (!total || !elapsed || done <= 0 || done >= total) return '';
  const remainSec = Math.max(0, (elapsed / done) * (total - done));
  if (remainSec < 45) return '即将完成';
  const min = Math.round(remainSec / 60);
  if (min < 1) return '约 1 分钟内';
  return `约剩 ${min} 分钟`;
}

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
