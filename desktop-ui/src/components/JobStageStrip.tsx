/* ══════════════════════════════════════════════════════════════════
   项目进度条（运行时阶段条）—— 剧本 → 分镜 → 出图 → 视频 → 配音 → 字幕 → 合成
   ⭐ 数据源：jobStageStates(snap)（useProgress，全应用唯一计算源），
      与顶栏 pill / 底栏进度条 / 抽屉读的是**同一个** snapshot。
   · 绿=已完成  蓝+呼吸=进行中  灰=未到  红=有失败镜
   · loop 阶段带镜级进度（出图 8/26）；running 时附预计剩余时间
   ══════════════════════════════════════════════════════════════════ */
import { Tag, Typography } from '@douyinfe/semi-ui';
import type { CSSProperties } from 'react';
import { jobEtaText, jobStageStates } from '../hooks/useProgress';
import { useApp } from '../store/AppContext';

const { Text } = Typography;

const COLOR: Record<string, 'green' | 'blue' | 'red' | 'grey'> = {
  done: 'green',
  running: 'blue',
  error: 'red',
  pending: 'grey',
};

export function JobStageStrip({
  compact,
  style,
}: {
  /** 紧凑版（底栏）：小字、不换行；默认完整版（抽屉） */
  compact?: boolean;
  style?: CSSProperties;
}) {
  const { snap } = useApp();
  const sts = jobStageStates(snap);
  const eta = jobEtaText(snap);
  const running = snap?.pipeline_state === 'running' || snap?.pipeline_state === 'starting';
  const curLabel = snap?.current_step?.stage_name || '';
  const curShot = snap?.current_step?.shot;
  return (
    <div
      className="drama-jobstage-strip"
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 4,
        flexWrap: compact ? 'nowrap' : 'wrap',
        overflow: 'hidden',
        ...style,
      }}
    >
      <Text type="tertiary" size="small" style={{ flex: '0 0 auto', marginRight: 2 }}>
        项目进度
      </Text>
      {sts.map((st, i) => (
        <span key={st.id} style={{ display: 'inline-flex', alignItems: 'center', gap: 4, flex: '0 0 auto' }}>
          {i > 0 && (
            <span
              style={{
                color: 'var(--semi-color-text-2)',
                fontSize: compact ? 11 : 12,
                userSelect: 'none',
              }}
            >→</span>
          )}
          <span
            className={st.state === 'running' ? 'drama-jobstage-pulse' : undefined}
            style={{ display: 'inline-flex' }}
            title={
              st.state === 'running'
                ? `进行中：${curLabel}${curShot ? `（第 ${curShot} 镜）` : ''}`
                : st.failed
                  ? `${st.label}：${st.failed} 镜失败，可一键只重试失败镜`
                  : st.label
            }
          >
            <Tag
              size={compact ? 'small' : 'small'}
              color={COLOR[st.state]}
              type={st.state === 'running' ? 'solid' : 'light'}
              style={{ margin: 0, cursor: 'default' }}
            >
              {st.label}
              {st.shots ? ` ${st.shots.done}/${st.shots.total}` : ''}
              {st.failed && st.state !== 'running' ? ` ✗${st.failed}` : ''}
            </Tag>
          </span>
        </span>
      ))}
      {running && eta && (
        <Text type="tertiary" size="small" style={{ flex: '0 0 auto', marginLeft: 4 }}>
          {eta}
        </Text>
      )}
      {running && !eta && curLabel && (
        <Text type="tertiary" size="small" style={{ flex: '0 0 auto', marginLeft: 4 }}>
          {curLabel}
          {curShot ? ` · 第 ${curShot} 镜` : ''}
        </Text>
      )}
    </div>
  );
}
