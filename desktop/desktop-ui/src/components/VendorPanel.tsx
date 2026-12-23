/* ══════════════════════════════════════════════════════════════════
   引擎厂商面板（可复用）
   —— 出图 / 文生视频 / 图生视频 / 图像编辑 / 参考生视频 五组共用一个渲染器。
   ⭐ 厂商名单和每家的参数**不是前端写死的**：后端按工作流接线
      （ImpactSwitch 的 input1..inputN）现场生成，随 bootstrap 下发。
      生成器加/删一家引擎，面板自动跟着变 —— 前端不用改。
   ══════════════════════════════════════════════════════════════════ */
import { useMemo } from 'react';
import { InputNumber, Select, Switch, Tag, Typography } from '@douyinfe/semi-ui';
import type { EngineGroup, Vendor, VendorField } from '../api/types';
import { useApp } from '../store/AppContext';
import { Field } from './Field';

const { Text } = Typography;

/** 该档位是否**声明了**这个参数。
 *  ⚠️ 不能用「选项列表为空」判断：数值型参数的选项本来就是空的
 *     （Flux 的 width/height），会被误判成「这一档没这个参数」而把控件藏起来。
 *     后端专门给了 models_with。 */
export function fieldVisible(f: VendorField, modelKey: string): boolean {
  const mw = f.models_with || [];
  if (!mw.length) return true;         // 顶层参数，与档位无关
  return mw.indexOf(modelKey) >= 0;
}

export function fieldOptions(f: VendorField, modelKey: string): string[] {
  const obm = f.options_by_model || {};
  if (Object.keys(obm).length && obm[modelKey]) return obm[modelKey];
  return f.options || [];
}

/** 解析「当前生效的档位」。
 *
 *  ⭐ 存的值必须**自己**回落到 models[0]，不能只让下拉框回落：
 *     下面的参数过滤（fieldVisible / fieldOptions）读的就是这个返回值。
 *     若存的值不在 models 里（换过厂商、或工作流改过档位）却仍取旧值，
 *     就会出现「下拉框显示档位 A、参数却按不存在的档位过滤」⇒
 *     fieldVisible 全 false ⇒ **整个参数区消失**，界面在骗人。
 *  ⚠️ 这是真实修过的 bug，单测见 VendorPanel.test.ts。 */
export function resolveTier(rawValue: unknown, models: string[]): string {
  const raw = String(rawValue ?? '');
  if (models.indexOf(raw) >= 0) return raw;
  return models[0] ?? '';
}

export function VendorPanel({ group }: { group: EngineGroup }) {
  const { settings, setSetting } = useApp();
  const vendors = group.vendors || [];

  /** 当前选中的厂商序号（存在 `<prefix>_vendor` 里） */
  const curN = useMemo(() => {
    const raw = settings[group.switch_key];
    const n = Number(raw);
    if (vendors.some((v) => v.n === n)) return n;
    return vendors[0]?.n ?? 0;
  }, [settings, group.switch_key, vendors]);

  const vendor: Vendor | undefined =
    vendors.find((v) => v.n === curN) || vendors[0];

  /** 档位（model）：优先 v.models，其次从 fields 里的 model 字段取 */
  const models = useMemo(() => {
    if (!vendor) return [] as string[];
    if (vendor.models && vendor.models.length) return vendor.models;
    const mf = (vendor.fields || []).find((f) => f.name === 'model');
    return mf?.options || [];
  }, [vendor]);

  /* ⚠️ curModel 必须**自己**回落到 models[0]，不能只让下拉框回落：
     下面的参数过滤（fieldVisible / fieldOptions）读的是 curModel。
     若存的值不在 models 里（换过厂商、或工作流改过档位）而 curModel 仍取旧值，
     就会出现「下拉框显示档位 A、参数却按不存在的档位过滤」⇒ fieldVisible 全 false
     ⇒ **整个参数区消失**，界面在骗人。 */
  const curModel = vendor?.model_key
    ? resolveTier(settings[vendor.model_key], models)
    : '';

  if (!vendors.length) {
    return (
      <div style={{ marginTop: 12 }}>
        <Text type="tertiary" size="small">
          {group.group_label || group.prefix}：这一组没找到对应的工作流节点，不会生效。
        </Text>
      </div>
    );
  }

  return (
    <div style={{ marginTop: 14 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
        <Text strong size="small">{group.group_label || group.prefix}</Text>
        <Tag size="small" color="grey">可选 · 不选则保持工作流默认</Tag>
      </div>

      <div style={{
        display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
        gap: 14,
      }}>
        <Field label="引擎" tip="成员按工作流接线自动发现，生成器加一家这里就多一项">
          <Select
            value={String(curN)}
            onChange={(v) => setSetting(group.switch_key, Number(v))}
            style={{ width: '100%' }}
            optionList={vendors.map((v) => ({
              value: String(v.n),
              label: `${v.n}. ${v.label || v.class_type}`,
            }))}
          />
        </Field>

        {/* 档位下拉：它决定下面显示哪些字段、每个字段有哪些选项。
            ⚠️ 没有 model 输入的节点（Kling 只有 model_name；Flux 3 连都没有）
               后端不会给 model 字段、models 也为空 ⇒ 这里直接跳过档位下拉，
               只渲染它真正有的参数。别硬造一个 model 下拉，那会指向不存在的控件。 */}
        {models.length > 0 && vendor?.model_key && (
          <Field label="档位 / 模型" tip="换档位会重画下面的参数（各家各档位的参数并不一样）">
            <Select
              value={curModel}
              onChange={(v) => setSetting(vendor.model_key!, String(v))}
              style={{ width: '100%' }}
              optionList={models.map((m) => ({ label: m, value: m }))}
              filter
            />
          </Field>
        )}
      </div>

      {/* 登录提示（Flux 2 / GPT-Image 需要 Comfy 账号） */}
      {vendor?.needs_login && (
        <div style={{
          marginTop: 10, padding: '6px 10px', borderRadius: 4, fontSize: 12,
          background: 'var(--semi-color-warning-light-default)',
          color: 'var(--semi-color-text-1)', lineHeight: 1.7,
        }}>
          ⚠ 这家要登录 Comfy 官方账号；没登录时一运行就报
          「Unauthorized: Please login first」。没登录请换别家。
        </div>
      )}

      {/* 该档位真正有的参数 */}
      <div style={{
        display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
        gap: 14, marginTop: 12,
      }}>
        {(vendor?.fields || [])
          .filter((f) => f.name !== 'model')
          .filter((f) => !curModel || fieldVisible(f, curModel))
          .map((f) => {
            const opts = fieldOptions(f, curModel);
            const raw = settings[f.key];

            if (f.kind === 'bool') {
              const val = raw === undefined || raw === null ? !!f.default : !!raw;
              return (
                <Field key={f.key} label={f.label} tip={f.hint}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10, height: 32 }}>
                    <Switch checked={val} onChange={(v) => setSetting(f.key, v)} />
                    <Text type="tertiary" size="small">{val ? '开' : '关'}</Text>
                  </div>
                </Field>
              );
            }

            if (f.kind === 'combo') {
              const val = raw === undefined || raw === null
                ? (opts[0] ?? '') : String(raw);
              return (
                <Field
                  key={f.key}
                  label={f.label}
                  tip={f.hint}
                >
                  <Select
                    value={opts.indexOf(val) >= 0 ? val : opts[0]}
                    onChange={(v) => setSetting(f.key, String(v))}
                    style={{ width: '100%' }}
                    optionList={opts.map((o) => ({ label: o, value: o }))}
                  />
                </Field>
              );
            }

            // number
            const val = raw === undefined || raw === null ? undefined : Number(raw);
            return (
              <Field
                key={f.key}
                label={f.label}
                tip={
                  <>
                    {f.hint}
                    {f.min != null && f.max != null
                      ? <span style={{ color: 'var(--semi-color-text-3)' }}>
                        　范围 {f.min}~{f.max}
                      </span> : null}
                  </>
                }
              >
                <InputNumber
                  value={val}
                  onChange={(v) => setSetting(f.key, v ?? null)}
                  min={f.min} max={f.max} step={f.step}
                  style={{ width: '100%' }}
                  placeholder={f.default == null ? '' : String(f.default)}
                />
              </Field>
            );
          })}
      </div>

      <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 8 }}>
        只提交你改过的值；没碰过的工作流保持原样。未选中的分支不执行、不扣费。
      </Text>
    </div>
  );
}
