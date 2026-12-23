/* ══════════════════════════════════════════════════════════════════
   导入后「确认摘要」—— 小云雀风格单步：可改剧名/摘要，确认后再前进
   ══════════════════════════════════════════════════════════════════ */
import { useEffect, useState } from 'react';
import { Button, Input, Modal, TextArea, Typography } from '@douyinfe/semi-ui';
import type { ScriptSummaryDraft } from '../scriptSummary';
import { buildLocalScriptSummary, normalizeConfirmedSummary } from '../scriptSummary';

const { Text } = Typography;

export type ScriptSummaryConfirm = {
  title: string;
  summary: string;
  draft: ScriptSummaryDraft;
};

export function ScriptSummaryModal({
  visible,
  script,
  titleHint,
  targetShots,
  confirmText = '确认并继续',
  onConfirm,
  onCancel,
}: {
  visible: boolean;
  script: string;
  titleHint?: string;
  targetShots?: number;
  confirmText?: string;
  onConfirm: (c: ScriptSummaryConfirm) => void;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState('');
  const [summary, setSummary] = useState('');
  const [draft, setDraft] = useState<ScriptSummaryDraft | null>(null);

  useEffect(() => {
    if (!visible) return;
    const d = buildLocalScriptSummary(script, { titleHint, targetShots });
    setDraft(d);
    setTitle(d.title);
    setSummary(d.summary);
  }, [visible, script, titleHint, targetShots]);

  return (
    <Modal
      title="确认剧本摘要"
      visible={visible}
      onCancel={onCancel}
      footer={null}
      width={560}
      centered
      maskClosable={false}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <Text type="tertiary" size="small">
          导入后请先确认摘要（可改）。确认后才会写入项目并进入拆镜 / 资产准备。分镜按主要场景设计：同场连续对白/动作合并，预计镜数 ≈ 主场景×镜头密度（不是一行一镜）。
        </Text>
        <div>
          <Text strong size="small">剧名</Text>
          <Input
            value={title}
            onChange={setTitle}
            placeholder="剧名"
            style={{ marginTop: 6 }}
          />
        </div>
        <div>
          <Text strong size="small">摘要（可编辑）</Text>
          <TextArea
            value={summary}
            onChange={setSummary}
            autosize={{ minRows: 5, maxRows: 12 }}
            style={{ marginTop: 6 }}
          />
        </div>
        {draft?.preview ? (
          <div>
            <Text strong size="small">原文预览</Text>
            <pre style={{
              marginTop: 6, padding: 10, borderRadius: 8, fontSize: 12,
              background: 'var(--semi-color-fill-0)', whiteSpace: 'pre-wrap',
              maxHeight: 160, overflow: 'auto', color: 'var(--semi-color-text-2)',
            }}>{draft.preview}</pre>
                        <Text type="tertiary" size="small">
              {draft.chars.toLocaleString()} 字 · {draft.lines} 行 · 主场景 {draft.mainScenes}
              {' · '}粗估 {draft.estShots} 镜（≈ 主场景×镜头密度 {draft.shotDensity}）
              {draft.source === 'llm' ? ' · 模型润色' : ' · 本地摘要'}
            </Text>
          </div>
        ) : null}
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 4 }}>
          <Button onClick={onCancel}>返回修改</Button>
          <Button
            theme="solid"
            type="primary"
            disabled={!String(script || '').trim()}
            onClick={() => {
              const d = draft || buildLocalScriptSummary(script, { titleHint: title, targetShots });
              onConfirm({
                title: title.trim() || d.title,
                summary: normalizeConfirmedSummary({ summary }),
                draft: { ...d, title: title.trim() || d.title, summary: summary.trim() },
              });
            }}
          >{confirmText}</Button>
        </div>
      </div>
    </Modal>
  );
}
