/* ══════════════════════════════════════════════════════════════════
   共享表单控件 —— 统一「标签 + 提示 + 控件」的排布与间距。
   ⚠️ 提示必须**直接显示**而不是只藏在 title 里：像「宽/高只在尺寸预设选
      Custom 时生效」这种，看不见就等于没有 —— 用户会改了没反应还不知道为什么。
   ══════════════════════════════════════════════════════════════════ */
import type { ReactNode } from 'react';
import { Card, Typography } from '@douyinfe/semi-ui';

const { Text } = Typography;

interface FieldProps {
  label: ReactNode;
  /** 控件下方的说明文字（可含代码样式） */
  tip?: ReactNode;
  children: ReactNode;
  /** 控件右侧的附加元素（如「已配置」状态灯） */
  extra?: ReactNode;
  /** 该控件在当前工作流里不存在 —— 置灰并打标，绝不静默 */
  missing?: boolean;
}

export function Field({ label, tip, children, extra, missing }: FieldProps) {
  return (
    <div className="drama-sc-field" style={{ opacity: missing ? 0.55 : 1 }}>
      <label className="drama-sc-label" style={{
        display: 'flex', alignItems: 'center', gap: 6,
        whiteSpace: 'normal', lineHeight: 1.5,
      }}>
        <span>{label}</span>
        {missing && (
          <Text type="danger" size="small">（工作流里没有）</Text>
        )}
        {extra}
      </label>
      {children}
      {tip ? (
        <div style={{
          fontSize: 11.5, color: 'var(--semi-color-text-3)', lineHeight: 1.65,
        }}>{tip}</div>
      ) : null}
    </div>
  );
}

interface SectionCardProps {
  title: ReactNode;
  /** 标题右侧的说明 / 徽标 */
  hint?: ReactNode;
  /** 页头右侧的操作按钮 */
  actions?: ReactNode;
  children: ReactNode;
  id?: string;
}

export function SectionCard({ title, hint, actions, children, id }: SectionCardProps) {
  return (
    <Card
      className={id ? `drama-anchor-${id}` : undefined}
      title={(
        <div style={{
          display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap',
        }}>
          <span style={{ fontSize: 14, fontWeight: 600 }}>{title}</span>
          {hint ? (
            <Text type="tertiary" size="small" style={{ fontWeight: 400 }}>{hint}</Text>
          ) : null}
        </div>
      )}
      headerExtraContent={actions}
      style={{ width: '100%' }}
      bodyStyle={{ padding: 16 }}
    >
      {children}
    </Card>
  );
}

/** 两列自适应网格 —— 设置类页面统一用它排布，窄屏自动落成单列 */
export function FieldGrid({ children, min = 260 }: { children: ReactNode; min?: number }) {
  return (
    <div style={{
      display: 'grid',
      gridTemplateColumns: `repeat(auto-fit, minmax(${min}px, 1fr))`,
      gap: 14,
    }}>{children}</div>
  );
}

/** 键值展示行 */
export function KV({ k, children }: { k: ReactNode; children: ReactNode }) {
  return (
    <div className="drama-kv">
      <span>{k}</span>
      <span>{children}</span>
    </div>
  );
}

export { Text };
