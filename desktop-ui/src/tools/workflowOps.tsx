/* ══════════════════════════════════════════════════════════════════
   工作流自检 / 本步预览 —— TopBar 与「实用工具」页共用
   直接调 api.checkWorkflow / api.previewStage，结果用 Modal 展示。
   ══════════════════════════════════════════════════════════════════ */
import type { CSSProperties, ReactNode } from 'react';
import { Modal, Tag, Typography } from '@douyinfe/semi-ui';
import * as api from '../api';
import type { Bootstrap, PreviewReport, WorkflowCheck } from '../api/types';
import type { BannerKind } from '../store/AppContext';

const { Text } = Typography;

export type SayFn = (text: string, kind?: BannerKind, ms?: number) => void;

const preStyle: CSSProperties = {
  background: 'var(--semi-color-fill-0)',
  padding: 10, borderRadius: 4, fontSize: 11.5, lineHeight: 1.7,
  maxHeight: 300, overflow: 'auto', whiteSpace: 'pre-wrap', wordBreak: 'break-all',
  marginTop: 8,
};

function checkContent(j: WorkflowCheck): ReactNode {
  const errs = (j.errors || []).filter((e) => e.severity !== 'warn');
  const warns = (j.errors || []).filter((e) => e.severity === 'warn');
  const r = j.report || ({} as WorkflowCheck['report']);
  return (
    <div style={{ lineHeight: 1.9, fontSize: 12.5 }}>
      {j.ok
        ? <Tag color="green">✓ 转换 + 校验通过（{j.nodes} 个节点，ComfyUI 会接受）</Tag>
        : <Tag color="red">✗ 发现 {errs.length} 个阻塞问题，工作流可能无法执行</Tag>}
      {errs.length > 0 && (
        <pre style={preStyle}>{errs.map((e) =>
          `#${e.node} ${e.class_type} [${e.kind}] ${e.detail}`).join('\n')}</pre>
      )}
      {warns.length > 0 && (
        <>
          <div style={{ marginTop: 10, color: 'var(--semi-color-warning)' }}>
            ⚠ {warns.length} 条提醒（不影响执行，ComfyUI 也不拦）
          </div>
          <pre style={preStyle}>{warns.slice(0, 12).map((e) =>
            `#${e.node} ${e.class_type} [${e.kind}] ${e.detail}`).join('\n')}</pre>
        </>
      )}
      <div style={{ marginTop: 10, color: 'var(--semi-color-text-2)' }}>
        控件名来源：inputs[] {r.widget_source_inputs || 0} ·
        object_info {r.widget_source_object_info || 0}<br />
        动态输入改名 {(r.renamed_dynamic || []).length} ·
        补默认值 {(r.filled_defaults || []).length} ·
        丢弃尾部控件值 {(r.dropped_widget_values || []).length} 个节点
      </div>
      <div style={{ marginTop: 6, color: 'var(--semi-color-text-3)', fontSize: 12 }}>
        「丢弃尾部控件值」是正常现象（ComfyUI 前端的按钮类控件不是 API 输入）。
      </div>
    </div>
  );
}

function previewContent(j: PreviewReport): ReactNode {
  return (
    <div style={{ fontSize: 12.5 }}>
      <p>阶段「{j.stage}」需要执行 <b>{j.count}</b> 个节点（整个工作流 {j.total} 个）。</p>
      <pre style={preStyle}>
        {j.nodes.map((n) => `#${n.id}  ${n.type}\n      ${n.title}`).join('\n')}
      </pre>
    </div>
  );
}

/** 工作流自检：与 TopBar「工作流自检」同一端点 / 同一 Modal 展示。 */
export async function runWorkflowCheck(say: SayFn): Promise<WorkflowCheck | null> {
  const loading = Modal.info({
    title: '工作流自检',
    content: <Text type="tertiary">检查中…</Text>,
    okText: '关闭', hasCancel: false,
  });
  try {
    const j = await api.checkWorkflow();
    loading.destroy();
    Modal.info({
      title: '工作流自检',
      width: 720, okText: '关闭', hasCancel: false,
      content: checkContent(j),
    });
    return j;
  } catch (e) {
    loading.destroy();
    say('自检失败：' + (e as Error).message, 'err', 8000);
    return null;
  }
}

/** 本步预览：默认取 bootstrap.stages[0]，与 TopBar「本步预览」一致。 */
export async function runStagePreview(boot: Bootstrap | null | undefined, say: SayFn): Promise<PreviewReport | null> {
  const first = boot?.stages?.[0]?.key || 'zone1';
  const loading = Modal.info({
    title: '本步会跑什么',
    content: <Text type="tertiary">计算中…</Text>,
    okText: '关闭', hasCancel: false,
  });
  try {
    const j = await api.previewStage(first);
    loading.destroy();
    Modal.info({
      title: '本步会跑什么',
      width: 640, okText: '关闭', hasCancel: false,
      content: previewContent(j),
    });
    return j;
  } catch (e) {
    loading.destroy();
    say('预览失败：' + (e as Error).message, 'err', 8000);
    return null;
  }
}
