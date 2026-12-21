/* 小云雀流水线步骤条（紧凑）——步骤可点跳转，不因缺资产而禁用 */
import type { CSSProperties } from 'react';
import { Tag, Typography } from '@douyinfe/semi-ui';
import { PIPELINE_STEPS, type PipelineStepId, pipelineStepIndex } from '../pipelineFlow';

const { Text } = Typography;

export function PipelineStrip({
  active,
  doneThrough,
  onStepClick,
  style,
}: {
  /** 当前高亮步骤 */
  active?: PipelineStepId;
  /** 已完成到哪一步（含） */
  doneThrough?: PipelineStepId;
  /** 点击步骤；不传则仅展示。导航不得被资产门闸拦截。 */
  onStepClick?: (id: PipelineStepId) => void;
  style?: CSSProperties;
}) {
  const activeIdx = active ? pipelineStepIndex(active) : -1;
  const doneIdx = doneThrough ? pipelineStepIndex(doneThrough) : -1;
  const clickable = typeof onStepClick === 'function';
  return (
    <div
      className="drama-pipeline-strip"
      style={{
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        gap: 6,
        marginBottom: 12,
        ...style,
      }}
    >
      <Text type="tertiary" size="small" style={{ marginRight: 4 }}>流水线</Text>
      {PIPELINE_STEPS.map((s, i) => {
        const done = i <= doneIdx;
        const cur = i === activeIdx;
        return (
          <span key={s.id} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            {i > 0 ? <Text type="tertiary" size="small">→</Text> : null}
            <span title={clickable ? `前往：${s.label}` : s.label} style={{ display: 'inline-flex' }}>
              <Tag
                size="small"
                color={cur ? 'blue' : done ? 'green' : 'grey'}
                type={cur ? 'solid' : 'light'}
                style={clickable ? { cursor: 'pointer', userSelect: 'none' } : undefined}
                onClick={clickable ? () => onStepClick!(s.id) : undefined}
              >
                {s.short}
              </Tag>
            </span>
          </span>
        );
      })}
      {clickable ? (
        <Text type="tertiary" size="small" style={{ marginLeft: 4 }}>
          （可点跳转 · 缺资产也可进分镜）
        </Text>
      ) : null}
    </div>
  );
}
