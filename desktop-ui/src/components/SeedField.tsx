/* 种子选择：随机(-1) / 固定示例 / 自定义；镜卡可跟全局 */
import { useMemo, useState, type CSSProperties } from 'react';
import { InputNumber, Select } from '@douyinfe/semi-ui';

const PRESETS: { label: string; value: string }[] = [
  { label: '随机 (-1)', value: '-1' },
  { label: '固定 42', value: '42' },
  { label: '固定 777', value: '777' },
  { label: '固定 20250808', value: '20250808' },
  { label: '固定 20261103', value: '20261103' },
  { label: '自定义…', value: '__custom__' },
];

function normalizeSeed(v: number | string | null | undefined): number | null {
  if (v == null || v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

export function SeedField(props: {
  value: number | string | null | undefined;
  onChange: (v: number | null) => void;
  /** 镜卡：空=跟全局 */
  allowGlobal?: boolean;
  placeholder?: string;
  size?: 'small' | 'default' | 'large';
  style?: CSSProperties;
}) {
  const { value, onChange, allowGlobal, placeholder, size = 'small', style } = props;
  const num = normalizeSeed(value);
  const presetValues = useMemo(
    () => new Set(PRESETS.filter((p) => p.value !== '__custom__').map((p) => p.value)),
    [],
  );

  const isCustom = num != null && !presetValues.has(String(num)) && !(allowGlobal && num == null);
  const [forceCustom, setForceCustom] = useState(false);
  const showCustom = forceCustom || isCustom;

  let selectValue: string | undefined;
  if (showCustom) selectValue = '__custom__';
  else if (num == null) selectValue = allowGlobal ? '__global__' : undefined;
  else selectValue = String(num);

  const options = [
    ...(allowGlobal ? [{ label: '全局', value: '__global__' }] : []),
    ...PRESETS,
  ];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4, width: '100%', ...style }}>
      <Select
        value={selectValue}
        placeholder={placeholder || (allowGlobal ? '全局' : '选种子')}
        size={size}
        style={{ width: '100%' }}
        showClear={!allowGlobal}
        optionList={options}
        onChange={(v) => {
          if (v == null || v === '') {
            setForceCustom(false);
            onChange(null);
            return;
          }
          const s = String(v);
          if (s === '__global__') {
            setForceCustom(false);
            onChange(null);
            return;
          }
          if (s === '__custom__') {
            setForceCustom(true);
            if (num == null || presetValues.has(String(num))) onChange(42);
            return;
          }
          setForceCustom(false);
          onChange(Number(s));
        }}
      />
      {showCustom && (
        <InputNumber
          value={num == null ? undefined : num}
          placeholder="输入整数种子"
          size={size}
          step={1}
          style={{ width: '100%' }}
          onChange={(v) => onChange(v == null || v === '' ? null : Number(v))}
        />
      )}
    </div>
  );
}
