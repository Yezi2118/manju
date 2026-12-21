/* ══════════════════════════════════════════════════════════════════
   成本护栏 + 任务启动
   ⭐ 红线：**点任何花钱操作前先显示成本**。
      云端出图 / 生视频是真扣费，跑之前必须让用户明确看到「本次会跑几个
      计费节点、会不会按镜循环放大」，并点确认。
   ⚠️ 护栏**不能变成故障点**：后端算不准（查不到 / 超时）时一律放行，
      绝不因为成本接口挂了就挡住用户干活。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback } from 'react';
import { Modal } from '@douyinfe/semi-ui';
import * as api from '../api';
import type { CostReport, RunPayload, StageKey } from '../api/types';
import { useApp } from '../store/AppContext';

/** 全流程会依次经过的阶段（与 app.py:FULL_ORDER 一致） */
const FULL_ORDER: StageKey[] = ['zone0', 'zone1', 'zone2', 'i2v', 'voice', 'srt', 'compose'];

function fmtBilling(rep: CostReport): string[] {
  return (rep.billing || []).map((h) =>
    `· ${h.display_name || h.class_type}${h.drivers && h.drivers.length ? `（${h.drivers.join('，')}）` : ''}`);
}

/** 弹一次成本确认。返回 true = 用户同意继续。 */
export function confirmCostDialog(title: string, lines: string[], head: string): Promise<boolean> {
  return new Promise((resolve) => {
    Modal.confirm({
      title,
      okText: '继续执行',
      cancelText: '取消',
      content: (
        <div style={{ lineHeight: 1.8 }}>
          <div style={{ color: 'var(--semi-color-warning)', fontWeight: 600 }}>{head}</div>
          <div style={{ marginTop: 8, whiteSpace: 'pre-wrap', fontSize: 12.5 }}>{lines.join('\n')}</div>
          <div style={{ marginTop: 10, color: 'var(--semi-color-text-2)', fontSize: 12 }}>
            云端调用会消耗你的 Comfy 额度。未选中的引擎分支不会执行、不计费。
          </div>
        </div>
      ),
      onOk: () => resolve(true),
      onCancel: () => resolve(false),
    });
  });
}

export function useRunner() {
  const { collect, say, setBusy, busy } = useApp();

  /** 单阶段成本确认。stage='' 表示全流程（逐阶段汇总）。 */
  const guardCost = useCallback(async (
    stage: StageKey | '', shots: number,
  ): Promise<boolean> => {
    if (!stage) {
      // 全流程：没有单一 stage，逐个问后端把「会花钱的阶段」汇总
      const totals: { count: number; stages: string[]; lines: string[] } =
        { count: 0, stages: [], lines: [] };
      for (const key of FULL_ORDER) {
        let rep: CostReport | null = null;
        try { rep = await api.getCost(key, shots); } catch { continue; }
        if (rep && rep.count) {
          totals.count += rep.count;
          totals.stages.push(`${key}×${rep.count}`);
          totals.lines.push(...fmtBilling(rep));
        }
      }
      if (!totals.count) return true;
      const uniq = Array.from(new Set(totals.lines));
      return confirmCostDialog(
        '确认成本',
        [`计费阶段：${totals.stages.join('、')}`, '', ...uniq],
        '⚠ 全流程会依次跑到这些云端计费阶段',
      );
    }

    let rep: CostReport | null = null;
    try { rep = await api.getCost(stage, shots); } catch { return true; }
    if (!rep || !rep.count) return true;
    const head = (rep.times || 1) > 1
      ? `⚠ 本次会跑 ${rep.count} 个云端计费节点，并按镜循环 ×${rep.times} 次`
      : `⚠ 本次会跑 ${rep.count} 个云端计费节点`;
    return confirmCostDialog('确认成本', fmtBilling(rep), head);
  }, []);

  /** ⭐ 启动任务（已含成本确认）。返回是否真的启动了。 */
  const run = useCallback(async (
    payload: Omit<RunPayload, 'params'> & { params?: Record<string, unknown> },
    opts?: { skipCostGuard?: boolean; costShots?: number },
  ): Promise<boolean> => {
    if (busy) { say('已有任务在跑，请先等它结束或点「停止」', 'warn'); return false; }

    if (!opts?.skipCostGuard) {
      const shots = opts?.costShots
        ?? (payload.shots === 'all' ? 0 : (Array.isArray(payload.shots) ? payload.shots.length : 0));
      say('正在检查启动条件…', 'info', 2500);
      const ok = await guardCost(payload.stage ?? '', shots);
      if (!ok) { say('已取消（成本确认未通过）', 'info'); return false; }
    }

    try {
      const j = await api.runJob({ ...payload, params: payload.params ?? collect() });
      setBusy(true);
      say(`已启动：共 ${j.steps} 步`, 'info', 3500);
      return true;
    } catch (e) {
      say('启动失败：' + (e as Error).message, 'err', 8000);
      return false;
    }
  }, [busy, collect, guardCost, say, setBusy]);

  const stop = useCallback(async () => {
    try { await api.stopJob(); say('已请求停止', 'warn', 3000); } catch { /* 忽略 */ }
  }, [say]);

  /** P1-2：一键只重试失败镜 */
  const retryFailed = useCallback(async (opts?: { stage?: StageKey }) => {
    if (busy) { say('已有任务在跑，请先等它结束或点「停止」', 'warn'); return false; }
    try {
      const j = await api.retryFailedJob({ stage: opts?.stage, params: collect() });
      setBusy(true);
      say(`只重试失败镜：共 ${j.steps} 步（成功镜跳过）`, 'info', 4000);
      return true;
    } catch (e) {
      say('重试失败镜启动失败：' + (e as Error).message, 'err', 8000);
      return false;
    }
  }, [busy, collect, say, setBusy]);

  return { run, stop, guardCost, retryFailed };
}

