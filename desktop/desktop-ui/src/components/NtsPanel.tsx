/* ══════════════════════════════════════════════════════════════════
   剧情结构体检（NTS）—— 情绪曲线 + 节奏建议 + 角色出场
   ⭐ 定位：**生成画面之前**的骨架体检。短剧成败在情绪节奏，不在画面质量 ——
      出完 20 张图才发现节奏是平的，返工成本是这里的几十倍。
   ⚠️ 只提示、不阻断：没有情绪数据时给出「怎么产生」的指引，不报错。
   ⚠️ 颜色全部取自 CSS 变量（跟随明暗主题），不写死 —— 否则换肤后曲线看不清。
   ══════════════════════════════════════════════════════════════════ */
import { useMemo } from 'react';
import { Button, Card, Tag, Typography } from '@douyinfe/semi-ui';
import { IconPulse } from '@douyinfe/semi-icons';
import type { NtsReport } from '../api/types';
import { useApp } from '../store/AppContext';

const { Text } = Typography;

/* 从 CSS 变量读色（跟随皮肤） */
function cssVar(name: string, fallback: string): string {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return v || fallback;
}

/** 情绪曲线 SVG。x = 镜序，y = 情绪强度(1~5)。 */
function EmotionCurve({ points }: { points: NtsReport['emotion']['points'] }) {
  if (!points?.length) return null;
  const W = 640, H = 130, PL = 30, PR = 12, PT = 12, PB = 24;
  const iw = W - PL - PR, ih = H - PT - PB;
  const n = points.length;

  const cLine = cssVar('--semi-color-primary', '#0064fa');
  const cPeak = cssVar('--semi-color-danger', '#d64545');
  const cDip = cssVar('--semi-color-text-3', '#9aa3b5');
  const cGrid = cssVar('--semi-color-border', '#e2e6ee');
  const cTxt = cssVar('--semi-color-text-3', '#9aa3b5');

  const x = (i: number) => PL + (n === 1 ? iw / 2 : (iw * i) / (n - 1));
  const y = (e: number) => PT + ih - ((Math.max(1, Math.min(5, e)) - 1) / 4) * ih;

  const line = points
    .map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.emotion).toFixed(1)}`)
    .join(' ');

  const step = Math.max(1, Math.ceil(n / 14));

  return (
    <div className="drama-curve-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H}
        preserveAspectRatio="none" role="img" aria-label="情绪曲线">
        {/* 网格：1~5 五条水平线 */}
        {[1, 2, 3, 4, 5].map((e) => (
          <g key={e}>
            <line x1={PL} y1={y(e).toFixed(1)} x2={W - PR} y2={y(e).toFixed(1)}
              stroke={cGrid} strokeWidth={1} />
            <text x={PL - 6} y={y(e) + 3.5} fontSize={9} fill={cTxt} textAnchor="end">{e}</text>
          </g>
        ))}
        {/* 面积 + 折线 */}
        <path
          d={`${line} L${x(n - 1).toFixed(1)},${(PT + ih).toFixed(1)} L${x(0).toFixed(1)},${(PT + ih).toFixed(1)} Z`}
          fill={cLine} opacity={0.1}
        />
        <path d={line} fill="none" stroke={cLine} strokeWidth={2} strokeLinejoin="round" />
        {/* 数据点：爆点红、低谷灰、普通主色 */}
        {points.map((p, i) => {
          const col = p.is_peak ? cPeak : (p.is_dip ? cDip : cLine);
          const r = (p.is_peak || p.is_dip) ? 4 : 2.6;
          return (
            <circle key={i} cx={x(i).toFixed(1)} cy={y(p.emotion).toFixed(1)} r={r} fill={col}>
              <title>
                镜 {p.idx}｜情绪 {p.emotion}
                {p.is_peak ? '（爆点）' : ''}{p.is_dip ? '（低谷）' : ''}
                {p.text ? `\n${p.text}` : ''}
              </title>
            </circle>
          );
        })}
        {/* 镜号（点太密时抽稀，避免糊成一团） */}
        {points.map((p, i) => (i % step ? null : (
          <text key={`t${i}`} x={x(i).toFixed(1)} y={H - 7} fontSize={9}
            fill={cTxt} textAnchor="middle">{p.idx}</text>
        )))}
      </svg>
    </div>
  );
}

export function NtsPanel() {
  const { nts, loadNts } = useApp();

  const rep = nts;
  const e = rep?.emotion;
  const ppl = rep?.people;

  const bits = useMemo(() => {
    if (!e) return [] as string[];
    const b: string[] = [];
    if (e.peak != null) b.push(`峰值 ${e.peak}`);
    if (e.dip != null) b.push(`低谷 ${e.dip}`);
    if (e.peaks) b.push(`${e.peaks} 个爆点`);
    if (e.total) b.push(`${e.covered}/${e.total} 镜有标注`);
    return b;
  }, [e]);

  if (!rep) {
    return (
      <Card bodyStyle={{ padding: 14 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <Text type="tertiary" size="small">
            还没体检。点右侧按钮看这一集的情绪曲线与节奏问题。
          </Text>
          <Button size="small" icon={<IconPulse />} onClick={() => void loadNts()}
            style={{ marginLeft: 'auto' }}>剧情体检</Button>
        </div>
      </Card>
    );
  }

  if (!rep.available) {
    return (
      <Card bodyStyle={{ padding: 14 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <Tag color="grey">暂无数据</Tag>
          <Text size="small">{e?.summary || '还没有情绪数据'}</Text>
          <Button size="small" icon={<IconPulse />} onClick={() => void loadNts()}
            style={{ marginLeft: 'auto' }}>重新体检</Button>
        </div>
        <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 8, lineHeight: 1.8 }}>
          情绪 / 角色数据由「剧本 → 分镜表」自动产出（拆镜提示词会多要两列）。
          先跑一次区一，这里就会显示这一集的节奏曲线。旧分镜表没有这两列时，
          重跑一次即可自动补上，不会报错。
        </Text>
      </Card>
    );
  }

  const warns = (e?.issues || []).filter((x) => x.level === 'warn');
  const infos = (e?.issues || []).filter((x) => x.level !== 'warn');
  const people = ppl?.people || [];

  return (
    <Card bodyStyle={{ padding: 14 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <Tag color={e?.ok ? 'green' : 'orange'}>
          节奏{e?.score != null ? ` ${e.score}` : ''}
        </Tag>
        <Text strong size="small">情绪曲线</Text>
        <Text type="tertiary" size="small">{bits.join(' · ')}</Text>
        <Button size="small" icon={<IconPulse />} onClick={() => void loadNts()}
          style={{ marginLeft: 'auto' }}>重新体检</Button>
      </div>

      <div style={{ marginTop: 10 }}>
        <EmotionCurve points={e?.points || []} />
      </div>

      {warns.length > 0 ? (
        <div style={{
          marginTop: 10, padding: '8px 10px', borderRadius: 4, fontSize: 12.5,
          lineHeight: 1.9, background: 'var(--semi-color-warning-light-default)',
        }}>
          <b>节奏建议</b>
          <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>
            {warns.map((x, i) => <li key={i}>{x.text}</li>)}
          </ul>
        </div>
      ) : (e?.points?.length ? (
        <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 8 }}>
          ✔ 节奏没有明显问题：有钩子、有爆点、有起伏。
        </Text>
      ) : null)}

      {infos.length > 0 && (
        <div style={{ marginTop: 8 }}>
          {infos.map((x, i) => (
            <Text key={i} type="tertiary" size="small"
              style={{ display: 'block', lineHeight: 1.9 }}>{x.text}</Text>
          ))}
        </div>
      )}

      {people.length > 0 && (
        <div style={{ marginTop: 12 }}>
          <Text type="tertiary" size="small">角色出场</Text>
          <div style={{ marginTop: 6 }}>
            {people.map((p) => (
              <span className="drama-chip" key={p.name} title={`出场镜：${p.shots.join('、')}`}>
                {p.name}<b>{p.count}</b>
              </span>
            ))}
          </div>
        </div>
      )}

      {(rep.missing || []).length > 0 && (
        <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 10, lineHeight: 1.8 }}>
          角色设定里写了但本集没出现：<b>{rep.missing.join('、')}</b>
          　—— 可能是拆镜漏了人，也可能是这个角色还没到出场的时候。
        </Text>
      )}
    </Card>
  );
}
