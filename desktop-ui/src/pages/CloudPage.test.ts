/* ==================================================================
   云服务器「一键打开」与状态归一
   ⭐ 为什么值得测：判错的代价是真金白银（误开机 = 开始计费）
      或者白等一场（以为打开了、其实机器还关着）。
   ⚠️ 判定规则必须与 statusView 保持一致，所以一起测。
   ================================================================== */
import { describe, expect, it } from 'vitest';
import { canOpenNow, pickPrimary, statusView } from './CloudPage';

describe('statusView（状态归一）', () => {
  const cases: Array<[string, string]> = [
    ['running', '运行中'],
    ['active', '运行中'],
    ['booting', '启动中'],
    ['starting', '启动中'],
    ['creating', '启动中'],
    ['shutdown', '已关机'],
    ['stopped', '已关机'],
    ['off', '已关机'],
    ['error', '异常'],
    ['failed', '异常'],
  ];

  it('常见状态值都归一到固定中文', () => {
    for (const [raw, want] of cases) {
      expect(statusView(raw).text).toBe(want);
    }
  });

  it('认不出的状态原样返回，绝不猜成「运行中」', () => {
    expect(statusView('weird_state').text).toBe('weird_state');
    expect(statusView('').text).toBe('未知');
    expect(statusView(undefined).text).toBe('未知');
  });
});

describe('canOpenNow（能否直接打开）', () => {
  it('运行中 + 有地址 → 可以打开', () => {
    expect(canOpenNow({ status: 'running', jupyter_url: 'https://x/jupyter' })).toBe(true);
  });

  it('运行中但还没给地址 → 不能打开（Jupyter 尚未就绪）', () => {
    expect(canOpenNow({ status: 'running', jupyter_url: '' })).toBe(false);
    expect(canOpenNow({ status: 'running' })).toBe(false);
  });

  it('有关键地址但实例已关机 → 不能打开（地址是上一次残留的）', () => {
    expect(canOpenNow({ status: 'shutdown', jupyter_url: 'https://x/jupyter' })).toBe(false);
    expect(canOpenNow({ status: 'stopped', jupyter_url: 'https://x/jupyter' })).toBe(false);
  });

  it('启动中 → 不能打开', () => {
    expect(canOpenNow({ status: 'booting', jupyter_url: 'https://x/jupyter' })).toBe(false);
    expect(canOpenNow({ status: 'starting', jupyter_url: 'https://x/jupyter' })).toBe(false);
  });

  it('空实例 → 不能打开', () => {
    expect(canOpenNow(null)).toBe(false);
    expect(canOpenNow(undefined)).toBe(false);
    expect(canOpenNow({})).toBe(false);
  });
});

describe('pickPrimary（默认展示哪一台）', () => {
  it('优先挑运行中的 —— 打开它不额外花钱', () => {
    const rows = [
      { id: 'a', status: 'shutdown' },
      { id: 'b', status: 'running' },
      { id: 'c', status: 'shutdown' },
    ];
    expect(pickPrimary(rows)?.id).toBe('b');
  });

  it('没有运行中的 → 退回第一台', () => {
    const rows = [{ id: 'a', status: 'shutdown' }, { id: 'b', status: 'shutdown' }];
    expect(pickPrimary(rows)?.id).toBe('a');
  });

  it('多台运行中 → 取第一台运行中的（顺序稳定，不会每次刷新换一台）', () => {
    const rows = [
      { id: 'a', status: 'shutdown' },
      { id: 'b', status: 'running' },
      { id: 'c', status: 'running' },
    ];
    expect(pickPrimary(rows)?.id).toBe('b');
  });

  it('空列表 → null', () => {
    expect(pickPrimary([])).toBeNull();
  });
});
