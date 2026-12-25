/* 项目进度阶段条（jobStageStates / jobEtaText）单测
 * ⭐ 为什么必须测：阶段条是「项目进度」的主视图，全靠一个计算源。
 *   最要紧的边界：
 *   · 单跑某阶段（如只跑配音）时，前面的槽位必须保持 pending —— **不能谎报 done**；
 *   · 循环阶段带镜级进度（出图 8/26）；
 *   · 失败镜聚合成 ✗ 计数；
 *   · ETA 只在有速率时给出，且 running 才有。 */
import { describe, expect, it } from 'vitest';
import { jobEtaText, jobStageStates } from '../hooks/useProgress';
import type { Snapshot, StageKey } from '../api/types';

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
    side_tasks: [],
    job: null,
    ...p,
  };
}

describe('jobStageStates', () => {
  it('空快照 → 全部 pending', () => {
    const st = jobStageStates(null);
    expect(st).toHaveLength(7);
    expect(st.every((x) => x.state === 'pending')).toBe(true);
  });

  it('只跑配音：剧本/分镜保持 pending，不谎报 done', () => {
    const s = snap({
      pipeline_state: 'running',
      plan_total: 26,
      plan_done: 3,
      shots_total: 26,
      shots_done: 3,
      current_step: { stage: 'voice' as StageKey, stage_name: '整集配音', shot: 4 },
    });
    const st = jobStageStates(s);
    const byId = Object.fromEntries(st.map((x) => [x.id, x]));
    expect(byId.zone0.state).toBe('pending');
    expect(byId.zone1.state).toBe('pending');
    expect(byId.voice.state).toBe('running');
    expect(byId.compose.state).toBe('pending');
  });

  it('zone2 跑到第 9 镜：出图槽 running + 镜级进度 8/26', () => {
    const results = Array.from({ length: 26 }, (_, i) => ({
      stage: 'zone2' as StageKey,
      shot: i + 1,
      status: i < 8 ? 'ok' : 'error',
      error: i < 8 ? '' : 'x',
      title: '',
    }));
    const s = snap({
      pipeline_state: 'running',
      plan_total: 26,
      plan_done: 8,
      shots_total: 26,
      shots_done: 8,
      current_step: { stage: 'zone2' as StageKey, stage_name: '区二 · 逐镜出图', shot: 9 },
      step_results: results.slice(0, 9),
    });
    const st = jobStageStates(s);
    const z2 = st.find((x) => x.id === 'zone2')!;
    expect(z2.state).toBe('running');
    expect(z2.shots).toEqual({ done: 8, total: 26 });
    // 其余槽位 pending
    expect(st.filter((x) => x.id !== 'zone2' && x.state !== 'pending')).toHaveLength(0);
  });

  it('任务结束带失败镜：该槽位 error + ✗ 计数', () => {
    const s = snap({
      pipeline_state: 'error',
      plan_total: 26,
      plan_done: 26,
      shots_total: 26,
      shots_done: 26,
      current_step: null,
      step_results: [
        { stage: 'zone2', shot: 1, status: 'ok', error: '', title: '' },
        { stage: 'zone2', shot: 2, status: 'error', error: '500', title: '' },
        { stage: 'zone2', shot: 3, status: 'error', error: 'reset', title: '' },
      ],
      failed_steps: [
        { stage: 'zone2', shot: 2, error: '500', title: '' },
        { stage: 'zone2', shot: 3, error: 'reset', title: '' },
      ],
    });
    const z2 = jobStageStates(s).find((x) => x.id === 'zone2')!;
    expect(z2.state).toBe('error');
    expect(z2.failed).toBe(2);
  });

  it('全流程跑完：走过的槽位 done', () => {
    const s = snap({
      pipeline_state: 'done',
      plan_total: 30,
      plan_done: 30,
      current_step: null,
      step_results: [
        { stage: 'zone0', shot: null, status: 'ok', error: '', title: '' },
        { stage: 'zone1', shot: null, status: 'ok', error: '', title: '' },
        { stage: 'zone2', shot: 1, status: 'ok', error: '', title: '' },
        { stage: 'voice', shot: 1, status: 'ok', error: '', title: '' },
        { stage: 'srt', shot: null, status: 'ok', error: '', title: '' },
        { stage: 'compose', shot: null, status: 'ok', error: '', title: '' },
      ],
    });
    const byId = Object.fromEntries(jobStageStates(s).map((x) => [x.id, x]));
    for (const id of ['zone0', 'zone1', 'zone2', 'voice', 'srt', 'compose']) {
      expect(byId[id].state).toBe('done');
    }
    expect(byId.video.state).toBe('pending');
  });
});

describe('jobEtaText', () => {
  it('running 且有速率 → 给出预计剩余', () => {
    const s = snap({
      pipeline_state: 'running',
      plan_total: 26,
      plan_done: 13,
      job: { elapsed: 780, log: [], outputs: [], progress: null, current_label: '' } as never,
    });
    expect(jobEtaText(s)).toBe('约剩 13 分钟');
  });

  it('没速率或没在跑 → 空串', () => {
    expect(jobEtaText(snap({ plan_total: 26, job: { elapsed: 100, log: [], outputs: [], progress: null, current_label: '' } as never }))).toBe('');
    expect(jobEtaText(snap({ pipeline_state: 'done', plan_done: 26, plan_total: 26, job: { elapsed: 100, log: [], outputs: [], progress: null, current_label: '' } as never }))).toBe('');
  });
});
