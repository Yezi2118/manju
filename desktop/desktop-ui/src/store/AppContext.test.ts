/* ══════════════════════════════════════════════════════════════════
   全局 store reducer 单测
   ⭐ 为什么必须测：`boot/ok` 不只用于首屏 —— `refreshBoot()` 在**每次任务
      跑完**都会派发它（轮询 useEffect）。如果它整体替换 settings，
      用户刚粘贴/上传的剧本、刚改的参数就会被后端旧值冲掉，
      表现为「上传了剧本，跑一次就没了 / 无法生成分镜」。
   ⚠️ 这是真实踩过的坑，单测锁死。
   ══════════════════════════════════════════════════════════════════ */
import { describe, expect, it } from 'vitest';
import { collectFailureText, explainFailure, initialState, reducer, type AppState } from './AppContext';
import type { Bootstrap, Snapshot } from '../api/types';

function boot(p: Partial<Bootstrap> = {}): Bootstrap {
  return {
    settings: {}, current: {}, presets: {} as Bootstrap['presets'],
    ...p,
  } as Bootstrap;
}

const SCRIPT = '雨夜，苏晚撑着黑伞站在街角。';

describe('reducer: boot/ok', () => {
  it('首屏：settings 合并 current → settings（后写的胜）', () => {
    const s = reducer(initialState, {
      type: 'boot/ok',
      boot: boot({ current: { genre: '工作流里的' }, settings: { genre: '用户存的' } }),
    });
    expect(s.settings.genre).toBe('用户存的');
  });

  it('⭐ 首屏：state.settings 是空对象，不会干扰', () => {
    expect(initialState.settings).toEqual({});
    const s = reducer(initialState, {
      type: 'boot/ok',
      boot: boot({ settings: { shots: 8 } }),
    });
    expect(s.settings.shots).toBe(8);
  });

  it('⭐⭐ 回归：refreshBoot 不能冲掉本地已改的剧本（防「上传了剧本跑一次就没了」）', () => {
    // 用户刚粘贴了剧本（还在防抖窗口内，没落盘）
    const editing: AppState = { ...initialState, settings: { script: SCRIPT, shots: 12 } };
    // 任务跑完 → refreshBoot() → 后端返回的 settings 里 script 还是空的
    const after = reducer(editing, {
      type: 'boot/ok',
      boot: boot({ settings: { script: '', shots: 8 } }),
    });
    expect(after.settings.script).toBe(SCRIPT);
  });

  it('⭐⭐ 回归：本地改动优先于后端旧值（逐字段）', () => {
    const editing: AppState = {
      ...initialState,
      settings: { script: SCRIPT, drama_name: '本地新剧名' },
    };
    const after = reducer(editing, {
      type: 'boot/ok',
      boot: boot({ settings: { script: '', drama_name: '后端旧剧名', shots: 6 } }),
    });
    expect(after.settings.script).toBe(SCRIPT);
    expect(after.settings.drama_name).toBe('本地新剧名');
    // 本地没有的 key 仍取后端值
    expect(after.settings.shots).toBe(6);
  });

  it('刷新 shots / episodeDir / busy', () => {
    const s = reducer(initialState, {
      type: 'boot/ok',
      boot: boot({
        shot_data: { shots: [{ prompt: 'a' }], episode_dir: '/ep' } as Bootstrap['shot_data'],
        busy: true,
      }),
    });
    expect(s.shots).toHaveLength(1);
    expect(s.episodeDir).toBe('/ep');
    expect(s.busy).toBe(true);
    expect(s.ready).toBe(true);
  });

  /* ── ⭐⭐ 分镜不能被 refreshBoot 冲掉 ──
     这是「改了一半提示词、点执行，跑完发现改动没了」的根因。
     原来 boot/ok 无条件写 shots + shotsDirty:false，
     连 reloadShots 的守卫和关窗提醒都一起失效（都读同一个脏标记）。 */
  it('⭐⭐ 回归：有未保存改动时，boot/ok 不能覆盖本地分镜、也不能清脏标记', () => {
    const editing: AppState = {
      ...initialState,
      shots: [{ prompt: '我改过的提示词' }, { prompt: '第二镜' }] as AppState['shots'],
      shotsDirty: true,
    };
    const after = reducer(editing, {
      type: 'boot/ok',
      // 后端还是旧的（同样 2 镜，说明没拆镜）
      boot: boot({
        shot_data: { shots: [{ prompt: '后端旧提示词' }, { prompt: '第二镜' }] } as Bootstrap['shot_data'],
      }),
    });
    expect(after.shots[0].prompt).toBe('我改过的提示词');
    expect(after.shotsDirty).toBe(true);
  });

  it('没有脏改动时，boot/ok 照常刷新分镜', () => {
    const idle: AppState = { ...initialState, shots: [], shotsDirty: false };
    const after = reducer(idle, {
      type: 'boot/ok',
      boot: boot({
        shot_data: { shots: [{ prompt: '新镜' }, { prompt: '新镜2' }] } as Bootstrap['shot_data'],
      }),
    });
    expect(after.shots).toHaveLength(2);
    expect(after.shotsDirty).toBe(false);
  });

  it('⭐ 区一刚拆完镜（镜数变多）：即使有脏改动也让位，否则看不到新分镜', () => {
    const editing: AppState = {
      ...initialState,
      shots: [{ prompt: '旧镜' }] as AppState['shots'],
      shotsDirty: true,
    };
    const after = reducer(editing, {
      type: 'boot/ok',
      boot: boot({
        shot_data: {
          shots: [{ prompt: '新1' }, { prompt: '新2' }, { prompt: '新3' }],
        } as Bootstrap['shot_data'],
      }),
    });
    expect(after.shots).toHaveLength(3);
    expect(after.shotsDirty).toBe(false);
  });

  it('镜数变少（用户在删镜）：不能拿后端旧数据覆盖', () => {
    const editing: AppState = {
      ...initialState,
      shots: [{ prompt: 'a' }, { prompt: 'b' }, { prompt: 'c' }] as AppState['shots'],
      shotsDirty: true,
    };
    const after = reducer(editing, {
      type: 'boot/ok',
      boot: boot({
        shot_data: { shots: [{ prompt: 'a' }, { prompt: 'b' }] } as Bootstrap['shot_data'],
      }),
    });
    expect(after.shots).toHaveLength(3);
    expect(after.shotsDirty).toBe(true);
  });
});

describe('reducer: settings/patch', () => {
  it('合并而非替换', () => {
    const s0: AppState = { ...initialState, settings: { a: 1, b: 2 } };
    const s1 = reducer(s0, { type: 'settings/patch', patch: { b: 9, c: 3 } });
    expect(s1.settings).toEqual({ a: 1, b: 9, c: 3 });
  });
});

describe('reducer: shots', () => {
  it('shots/patch 只改指定镜并置脏', () => {
    const s0: AppState = {
      ...initialState,
      shots: [{ prompt: 'a' }, { prompt: 'b' }] as AppState['shots'],
      shotsDirty: false,
    };
    const s1 = reducer(s0, { type: 'shots/patch', index: 1, patch: { prompt: 'B' } });
    expect(s1.shots[1].prompt).toBe('B');
    expect(s1.shots[0].prompt).toBe('a');
    expect(s1.shotsDirty).toBe(true);
  });

  it('越界 index 不改动、不抛', () => {
    const s0: AppState = { ...initialState, shots: [{ prompt: 'a' }] as AppState['shots'] };
    expect(reducer(s0, { type: 'shots/patch', index: 9, patch: { prompt: 'x' } })).toBe(s0);
  });
});

describe('reducer: boot/err', () => {
  it('记错误并结束 loading（界面不能卡在加载态）', () => {
    const s = reducer(initialState, { type: 'boot/err', error: '连不上' });
    expect(s.bootError).toBe('连不上');
    expect(s.loading).toBe(false);
    expect(s.ready).toBe(true);
  });
});

/* ══════════════════════════════════════════════════════════════════
   collectFailureText —— 从产物里捞业务错误
   ⭐ 背景：ComfyUI 节点把错误写进**文本输出**（「❌ 拆镜失败：HTTP 400 …」），
      任务状态仍是 done、job_errors 为空。不检查就是
      「显示完成、实际 0 镜、什么都不说」——用户最难自查的失败形态。
   ══════════════════════════════════════════════════════════════════ */
function snap(outputs: Snapshot['job'] extends null ? never : {
  label: string; texts?: string[];
}[]): Snapshot {
  return {
    pipeline_state: 'done', pipeline_log: [], job_errors: [],
    plan_left: 0, plan_total: 1, plan_done: 1,
    shots_total: 0, shots_done: 0, current_step: null,
    job: { state: 'done', outputs },
  } as Snapshot;
}

describe('collectFailureText', () => {
  it('识别 ❌ 开头的失败行（区一真实报错形态）', () => {
    const s = snap([{
      label: '「区一 状态」文本输出',
      texts: ['❌ 拆镜失败：HTTP 400 {"code":11128,"msg":"request illegal"}'],
    }]);
    const msg = collectFailureText(s);
    expect(msg).toBeTruthy();
    // 11128 会被翻译成人话（不是原样 JSON）
    expect(msg).toContain('11128');
    expect(msg).toContain('空跑');
  });

  it('成功产物（无 ❌）返回 null —— 不能误报', () => {
    const s = snap([{
      label: '「分镜表预览」文本输出',
      texts: ['镜号,画面,台词\n1,雨夜街头,你来了'],
    }]);
    expect(collectFailureText(s)).toBeNull();
  });

  it('多行文本里只挑 ❌ 行，不带正常内容', () => {
    const s = snap([{
      label: 'x',
      texts: ['镜1 正常内容\n❌ 第 2 步失败：超时\n镜3 正常'],
    }]);
    const msg = collectFailureText(s)!;
    expect(msg).toContain('第 2 步失败');
    expect(msg).not.toContain('镜1');
    expect(msg).not.toContain('镜3');
  });

  it('多个输出组、多条失败会合并去重', () => {
    const s = snap([
      { label: 'a', texts: ['❌ 错误A'] },
      { label: 'b', texts: ['❌ 错误A', '❌ 错误B'] },
    ]);
    const msg = collectFailureText(s)!;
    expect(msg).toContain('错误A');
    expect(msg).toContain('错误B');
    expect(msg.split('错误A').length - 1).toBe(1); // 只出现一次
  });

  it('超长错误会截断（横幅塞不下整段响应体）', () => {
    const s = snap([{ label: 'x', texts: ['❌ ' + 'A'.repeat(1000)] }]);
    const msg = collectFailureText(s)!;
    expect(msg.length).toBeLessThanOrEqual(301);
    expect(msg.endsWith('…')).toBe(true);
  });

  it('null / 空产物不崩', () => {
    expect(collectFailureText(null)).toBeNull();
    expect(collectFailureText(snap([]))).toBeNull();
    expect(collectFailureText(snap([{ label: 'x' }]))).toBeNull();
  });
});

/* ⭐ 原始报错 → 用户能照着修的话。
   ⚠️ 后端返回的是给开发者看的 JSON（requestId / 双语 displayMsg），
      直接怼到界面用户还是不知道改什么。 */
describe('explainFailure', () => {
  it('11128 渠道校验 → 指向换接口 / 空跑', () => {
    const m = explainFailure(
      '❌ 拆镜失败：HTTP 400 {"code":11128,"msg":"request illegal"}');
    expect(m).toContain('11128');
    expect(m).toContain('渠道校验');
    expect(m).toContain('空跑');
    // 不应把原始 JSON 的噪音带出来
    expect(m).not.toContain('requestId');
  });

  it('401 → 指向检查 Key', () => {
    expect(explainFailure('HTTP 401 invalid_api_key')).toContain('API Key');
  });

  it('模型名不存在 → 指向检查模型名', () => {
    expect(explainFailure('model_not_found: gpt-9')).toContain('模型名');
  });

  it('余额不足 → 指向充值', () => {
    expect(explainFailure('insufficient quota')).toContain('余额');
  });

  it('超时 → 指向检查地址/代理', () => {
    expect(explainFailure('urlopen error timed out')).toContain('代理');
  });

  it('未知错误原样返回（不吞信息）', () => {
    const raw = '某个我们从没见过的错误 XYZ';
    expect(explainFailure(raw)).toBe(raw);
  });
});
