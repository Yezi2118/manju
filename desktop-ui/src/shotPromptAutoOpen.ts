/* 任务结束后是否自动打开「预览分镜提示词」
   只允许 zone1 / 拆镜完成触发；定妆照、场景图、出图等其它任务即使
   残留了 await 旗，也不得跳到分镜预览。 */
import type { Snapshot } from './api/types';

export type JobSnapLike = Pick<Snapshot, 'step_results' | 'failed_steps' | 'current_step' | 'pipeline_log'> & {
  job?: { current_label?: string } | null;
};

export function jobStagesOf(snap: JobSnapLike | null | undefined): string[] {
  const out: string[] = [];
  const add = (st?: string | null) => {
    const v = String(st || '').trim();
    if (v && !out.includes(v)) out.push(v);
  };
  add(snap?.current_step?.stage);
  for (const r of snap?.step_results || []) add(r.stage);
  for (const r of snap?.failed_steps || []) add(r.stage);
  return out;
}

function jobBlob(snap: JobSnapLike | null | undefined): string {
  const label = String(snap?.job?.current_label || '');
  const logs = (snap?.pipeline_log || []).map((x) => String(x.text || '')).join('\n');
  return `${label}\n${logs}`;
}

/** 这次结束的任务是否包含拆镜（zone1） */
export function jobIncludesZone1(snap: JobSnapLike | null | undefined): boolean {
  const stages = jobStagesOf(snap);
  if (stages.includes('zone1')) return true;
  const blob = jobBlob(snap);
  if (/zone1|拆镜/.test(blob)) return true;
  return false;
}

/**
 * await 旗由「剧本→分镜表 / zone1」置位。
 * 有明确阶段且不含 zone1（例如 zone2 出图）→ 不打开。
 * 没有任何阶段元数据时：仅当日志/标题像拆镜才打开。
 * 完全无信息时不打开，避免进入定妆/资产/设置时误弹出预览盖住定妆入口。
 */
export function shouldAutoOpenShotPromptPreview(
  awaitFlag: boolean,
  snap: JobSnapLike | null | undefined,
): boolean {
  if (!awaitFlag) return false;
  const stages = jobStagesOf(snap);
  if (stages.includes('zone1')) return true;
  if (stages.length > 0) return false;
  const blob = jobBlob(snap);
  if (/zone1|拆镜/.test(blob)) return true;
  return false;
}
