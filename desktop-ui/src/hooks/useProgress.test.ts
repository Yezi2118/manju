/* ══════════════════════════════════════════════════════════════════
   进度计算单测
   ⭐ 为什么这个必须测：进度要显示在**四处**（顶栏 pill / 底栏 / 抽屉 /
      分镜卡），全靠这一个函数。一旦算错，四处一起错，而且属于
      「界面在骗人」——用户按错误百分比判断还要等多久。
   ⚠️ 边界值最要紧：total=0（避免除零）、pipeline_state=done（必须 100）、
      节点级进度叠加（不能超过 99，否则「卡在 100% 但没结束」）。
   ══════════════════════════════════════════════════════════════════ */
import { describe, expect, it } from 'vitest';
import { jobProgressPct, stageSub, stageText } from '../hooks/useProgress';
import type { Snapshot } from '../api/types';

/** 造一个最小可用的 Snapshot，只覆写关心的字段 */
function snap(p: Partial<Snapshot> = {}): Snapshot {
  return {
    pipeline_state: 'running',
    pipeline_log: [],
    job_errors: [],
    plan_left: 0,
    plan_total: 0,
    plan_done: 0,
    shots_total: 0,
    shots_done: 0,
    current_step: null,
    job: null,
    ...p,
  };
}

describe('jobProgressPct', () => {
  it('null / undefined 返回 0（不能抛）', () => {
    expect(jobProgressPct(null)).toBe(0);
    expect(jobProgressPct(undefined)).toBe(0);
  });

  it('total=0 时返回 0 —— 不出现除零得到 NaN/Infinity', () => {
    const r = jobProgressPct(snap({ plan_total: 0, plan_done: 0 }));
    expect(r).toBe(0);
    expect(Number.isFinite(r)).toBe(true);
  });

  it('按 plan_done / plan_total 计算百分比', () => {
    expect(jobProgressPct(snap({ plan_total: 10, plan_done: 5 }))).toBe(50);
    expect(jobProgressPct(snap({ plan_total: 4, plan_done: 1 }))).toBe(25);
  });

  it('节点级进度叠加成「一小格」，且封顶 99（不谎报 100）', () => {
    // 9/10 步 = 90%，当前节点跑满也只该加到不足 100
    const r = jobProgressPct(snap({
      plan_total: 10, plan_done: 9,
      job: { progress: { value: 10, max: 10 } } as Snapshot['job'],
    }));
    expect(r).toBeLessThanOrEqual(99);
    expect(r).toBeGreaterThan(90);
  });

  it('pipeline_state=done 时强制 100（哪怕 plan 没跑满）', () => {
    expect(jobProgressPct(snap({
      pipeline_state: 'done', plan_total: 10, plan_done: 3,
    }))).toBe(100);
  });

  it('永远落在 0..100 之间', () => {
    const cases: Partial<Snapshot>[] = [
      { plan_total: 3, plan_done: 999 },
      { plan_total: 100, plan_done: -5 },
      { plan_total: 1, plan_done: 1, job: { progress: { value: 999, max: 1 } } as Snapshot['job'] },
    ];
    for (const c of cases) {
      const r = jobProgressPct(snap(c));
      expect(r).toBeGreaterThanOrEqual(0);
      expect(r).toBeLessThanOrEqual(100);
    }
  });
});

describe('stageText', () => {
  it('空闲态', () => {
    expect(stageText(null)).toBe('空闲');
    expect(stageText(snap({ pipeline_state: 'idle' }))).toBe('空闲');
  });

  it('有 current_step 时带上镜号', () => {
    expect(stageText(snap({
      current_step: { stage: 'zone2', stage_name: '区二 · 逐镜出图', shot: 3 },
    }))).toBe('区二 · 逐镜出图 · 第 3 镜');
  });

  it('有 current_step 但无镜号时不加后缀', () => {
    expect(stageText(snap({
      current_step: { stage: 'voice', stage_name: '整集配音', shot: null },
    }))).toBe('整集配音');
  });

  it('各终态中文文案', () => {
    expect(stageText(snap({ pipeline_state: 'done' }))).toBe('全部完成');
    expect(stageText(snap({ pipeline_state: 'error' }))).toBe('出错');
    expect(stageText(snap({ pipeline_state: 'stopped' }))).toBe('已停止');
    expect(stageText(snap({ pipeline_state: 'starting' }))).toBe('启动中');
  });
});

describe('stageSub', () => {
  it('空快照返回空串', () => {
    expect(stageSub(null)).toBe('');
    expect(stageSub(snap())).toBe('');
  });

  it('拼装步骤 / 镜头 / 耗时 / 采样', () => {
    const s = stageSub(snap({
      plan_total: 7, plan_done: 2,
      shots_total: 6, shots_done: 3,
      job: { elapsed: 12, progress: { value: 4, max: 9 }, current_label: '采样中' } as Snapshot['job'],
    }));
    expect(s).toContain('步骤 2/7');
    expect(s).toContain('镜头 3/6');
    expect(s).toContain('耗时 12s');
    expect(s).toContain('采样 4/9');
    expect(s).toContain('采样中');
  });

  it('shots_done 超过 shots_total 时按 total 显示（不出现 8/6）', () => {
    const s = stageSub(snap({ shots_total: 6, shots_done: 8 }));
    expect(s).toContain('镜头 6/6');
  });
});
