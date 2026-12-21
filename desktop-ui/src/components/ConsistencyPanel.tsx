/* ══════════════════════════════════════════════════════════════════
   一致性检查面板（生成后校验）
   · 启发式：pHash/色相（原有）
   · P1-5 Vision 抽检：多模态模型抽样；可一键把未通过镜喂给 P1-2 重试
   · 路标不是判决：绝不据此阻断任何操作
   ══════════════════════════════════════════════════════════════════ */
import { useState } from 'react';
import { Button, Card, Tag, Typography } from '@douyinfe/semi-ui';
import { IconShield, IconRefresh, IconEyeOpened } from '@douyinfe/semi-icons';
import * as api from '../api';
import type { VisionConsistencyReport } from '../api/types';
import { useApp } from '../store/AppContext';

const { Text } = Typography;

const LEVEL_LABEL: Record<string, string> = {
  ok: '一致', warn: '有偏差', bad: '差异大', skip: '未校验',
  pass: '通过', fail: '未通过',
};

export function ConsistencyPanel() {
  const { cons, loadConsistency, say, busy, setBusy } = useApp();
  const [vision, setVision] = useState<VisionConsistencyReport | null>(null);
  const [vBusy, setVBusy] = useState(false);
  const [rBusy, setRBusy] = useState(false);

  const runVision = async (asMock = false) => {
    setVBusy(true);
    try {
      const rep = await api.checkConsistencyVision(
        asMock ? { mock: true, kind: 'character', max_shots: 8 } : { kind: 'character', max_shots: 8 },
      );
      setVision(rep);
      if (!rep.available) {
        say('Vision 抽检不可用：' + (rep.reason || '未配置'), 'warn', 9000);
      } else {
        const h = rep.summary?.headline || 'Vision 抽检完成';
        const v = rep.summary?.verdict || 'skip';
        say(h, v === 'pass' ? 'ok' : v === 'skip' ? 'warn' : 'warn', 8000);
      }
    } catch (e) {
      say('Vision 抽检失败：' + (e as Error).message, 'err', 9000);
    } finally {
      setVBusy(false);
    }
  };

  const retryFailed = async () => {
    const shots = vision?.failed_shots || [];
    if (!shots.length) {
      say('没有 Vision 未通过镜可重试', 'warn', 5000);
      return;
    }
    setRBusy(true);
    setBusy?.(true);
    try {
      const out = await api.retryConsistencyFailed({ shots, stage: 'zone2' });
      say(
        `已按 Vision 未通过镜启动重试：${out.steps || shots.length} 步（镜 ${shots.join(',')}）`,
        'info',
        8000,
      );
    } catch (e) {
      say('重试失败：' + (e as Error).message, 'err', 9000);
    } finally {
      setRBusy(false);
      setBusy?.(false);
    }
  };

  const heuristicBlock = (() => {
    if (!cons) {
      return (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <Text type="tertiary" size="small">
            启发式校验各镜与参考图（色相/结构）—— 生成后把关，只提示不阻断。
          </Text>
          <Button size="small" icon={<IconShield />} onClick={() => void loadConsistency()}
            style={{ marginLeft: 'auto' }}>启发式检查</Button>
        </div>
      );
    }
    if (!cons.available) {
      return (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <Tag color="orange">启发式不可用</Tag>
          <Text size="small">{cons.reason || '环境不支持'}</Text>
          <Button size="small" icon={<IconShield />} onClick={() => void loadConsistency()}
            style={{ marginLeft: 'auto' }}>重试</Button>
        </div>
      );
    }
    const s = cons.summary || ({} as NonNullable<typeof cons.summary>);
    const v = s.verdict || 'skip';
    const th = cons.thresholds || { ok: 0.8, warn: 0.68 };
    const bits: string[] = [];
    if (s.checked) bits.push(`校验 ${s.checked} 镜`);
    if (s.ok) bits.push(`${s.ok} 一致`);
    if (s.warn) bits.push(`${s.warn} 有偏差`);
    if (s.bad) bits.push(`${s.bad} 差异大`);
    if (s.skipped) bits.push(`${s.skipped} 未校验`);
    const stats: string[] = [];
    if (s.median != null) stats.push(`中位 ${s.median.toFixed(3)}`);
    if (s.min != null) stats.push(`最低 ${s.min.toFixed(3)}`);
    if (s.max != null) stats.push(`最高 ${s.max.toFixed(3)}`);
    if (s.pairwise?.avg != null) stats.push(`跨镜均值 ${s.pairwise.avg.toFixed(3)}`);
    return (
      <>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <Tag color={v === 'ok' ? 'green' : v === 'skip' ? 'grey' : v === 'bad' ? 'red' : 'orange'}>
            {LEVEL_LABEL[v] || v}
          </Tag>
          <Text strong size="small">{s.headline || ''}</Text>
          <Button size="small" icon={<IconShield />} onClick={() => void loadConsistency()}
            style={{ marginLeft: 'auto' }}>重新启发式检查</Button>
        </div>
        {(s.outliers?.length || 0) > 0 && (
          <div style={{
            marginTop: 10, padding: '8px 10px', borderRadius: 4, fontSize: 12.5,
            lineHeight: 1.9, background: 'var(--semi-color-warning-light-default)',
          }}>
            同集里明显偏低：
            {s.outliers!.map((o) => <b key={o.index}> 镜{o.index}（{o.score.toFixed(3)}）</b>)}
            　—— 最可能角色不一致，建议优先复核。
          </div>
        )}
        <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 10, lineHeight: 1.9 }}>
          {bits.length ? bits.join('｜') : ''}
          {stats.length ? <><br />{stats.join('｜')}</> : null}
          <br />
          判据：色相 0.62 ＋ 结构 0.24 ＋ 明度 0.14；通过线 {th.ok}，告警线 {th.warn}
        </Text>
        {s.disclaimer && (
          <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 8, lineHeight: 1.8 }}>
            {s.disclaimer}
          </Text>
        )}
      </>
    );
  })();

  const failed = vision?.failed_shots || [];
  const vs = vision?.summary;

  return (
    <Card bodyStyle={{ padding: 14 }}>
      {heuristicBlock}

      <div style={{
        marginTop: 14, paddingTop: 12,
        borderTop: '1px solid var(--semi-color-border)',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <Text strong size="small">Vision 抽检</Text>
          <Text type="tertiary" size="small">多模态核对角色/场景一致性（抽样）</Text>
          <Button
            size="small"
            icon={<IconEyeOpened />}
            loading={vBusy}
            disabled={busy || vBusy}
            onClick={() => void runVision(false)}
            style={{ marginLeft: 'auto' }}
          >Vision 抽检</Button>
          <Button
            size="small"
            type="tertiary"
            loading={vBusy}
            disabled={busy || vBusy}
            onClick={() => void runVision(true)}
          >离线 mock</Button>
        </div>

        {vision && !vision.available && (
          <div style={{ marginTop: 10 }}>
            <Tag color="orange">Vision 不可用</Tag>{' '}
            <Text size="small">{vision.reason || '未配置 vision_model'}</Text>
            {vision.summary?.disclaimer && (
              <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 6 }}>
                {vision.summary.disclaimer}
              </Text>
            )}
          </div>
        )}

        {vision && vision.available && (
          <div style={{ marginTop: 10 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <Tag color={
                vs?.verdict === 'pass' ? 'green'
                  : vs?.verdict === 'fail' ? 'red'
                    : vs?.verdict === 'warn' ? 'orange' : 'grey'
              }>
                {LEVEL_LABEL[vs?.verdict || 'skip'] || vs?.verdict}
              </Tag>
              <Text size="small">{vs?.headline || ''}</Text>
              {vision.used_mock ? <Tag color="violet">mock</Tag> : null}
              {vision.provider?.model ? (
                <Text type="tertiary" size="small">模型 {vision.provider.model}</Text>
              ) : null}
            </div>
            {(vision.shots || []).filter((x) => x.level !== 'skip').slice(0, 12).map((sh) => (
              <div key={sh.sid} style={{ fontSize: 12.5, lineHeight: 1.8, marginTop: 4 }}>
                <Tag size="small" color={
                  sh.level === 'pass' ? 'green' : sh.level === 'fail' ? 'red'
                    : sh.level === 'warn' ? 'orange' : 'grey'
                }>{LEVEL_LABEL[sh.level] || sh.level}</Tag>
                {' '}镜{sh.index ?? sh.sid}
                {sh.score != null ? ` · ${Number(sh.score).toFixed(2)}` : ''}
                {' — '}{(sh.reasons || [sh.note || '']).join('；')}
              </div>
            ))}
            {failed.length > 0 && (
              <div style={{ marginTop: 10, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <Button
                  size="small"
                  theme="solid"
                  type="warning"
                  icon={<IconRefresh />}
                  loading={rBusy}
                  disabled={busy || rBusy}
                  onClick={() => void retryFailed()}
                >重试未通过镜（{failed.length}）</Button>
                <Text type="tertiary" size="small">
                  将镜 {failed.join(',')} 写入失败清单并走 P1-2「只重试失败镜」（默认区二）
                </Text>
              </div>
            )}
            {vs?.disclaimer && (
              <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 8, lineHeight: 1.8 }}>
                {vs.disclaimer}
              </Text>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}
