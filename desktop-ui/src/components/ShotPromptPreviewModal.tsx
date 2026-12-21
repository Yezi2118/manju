/* ══════════════════════════════════════════════════════════════════
   预览分镜提示词 —— zone1/拆镜之后的确认节点
   v6：打开时若落盘/本会话已有合格提示词 → 直接展示，绝不自动重写；
       仅空/不合格才自动重写；生成成功写入会话缓存 + onDraftReady 落盘；
       「按剧本重生成」仍强制重写。
   ══════════════════════════════════════════════════════════════════ */
import { useEffect, useMemo, useRef, useState } from 'react';
import { Banner, Button, InputNumber, Modal, TextArea, Typography, Toast } from '@douyinfe/semi-ui';
import { dispatchOpenSettings } from '../hotkeys';
import type { ShotPromptPreviewRow } from '../shotPromptPreview';
import {
  normalizePreviewRows,
  previewRowsReady,
  previewStats,
  shotsToPreviewRows,
  type ShotLike,
} from '../shotPromptPreview';
import {
  generateDraftVisualRows,
  looksLikeRawScriptPrompt,
  makePlaceholderPreviewRows,
  previewRowsAllPass,
  previewRowsNeedVisualRewrite,
  recallPreviewDraft,
  rememberPreviewDraft,
  sanitizePreviewRowsForRewrite,
} from '../scriptDraftVisual';

const { Text } = Typography;

export type ShotPromptPreviewConfirm = {
  rows: ShotPromptPreviewRow[];
};

function oneEmptyRow(n = 1): ShotPromptPreviewRow {
  return {
    sid: String(n),
    shot_no: String(n),
    prompt: '',
    dialogue: '',
    seconds: 4,
    camera: '推近',
    index: n,
  };
}

/** 仅非空且像拼贴的行（空=待生成，不算拼贴告警） */
function collageBadCount(rows: ShotPromptPreviewRow[]): number {
  return rows.filter((r) => String(r.prompt || '').trim() && looksLikeRawScriptPrompt(r.prompt)).length;
}

function withGeneratingPlaceholders(rows: ShotPromptPreviewRow[]): ShotPromptPreviewRow[] {
  return rows.map((r, i) => ({
    ...r,
    sid: String(r.sid || i + 1),
    shot_no: String(r.shot_no || i + 1),
    // 保留已有合格词；空行留给 UI 显示「生成中」
    prompt: String(r.prompt || '').trim(),
    dialogue: String(r.dialogue || '').trim(),
    seconds: Number(r.seconds) > 0 ? Number(r.seconds) : 4,
    camera: String(r.camera || '').trim() || '推近',
    index: i + 1,
  }));
}

/** 按镜号把 LLM 结果写回占位行；多出来的追加 */
function mergeSeedRows(
  placeholders: ShotPromptPreviewRow[],
  seeded: ShotPromptPreviewRow[],
): ShotPromptPreviewRow[] {
  if (!seeded.length) return placeholders;
  if (!placeholders.length) return seeded;
  const byNo = new Map<string, ShotPromptPreviewRow>();
  seeded.forEach((r, i) => {
    byNo.set(String(r.shot_no || r.sid || i + 1), r);
  });
  const used = new Set<string>();
  const out = placeholders.map((ph, i) => {
    const key = String(ph.shot_no || ph.sid || i + 1);
    const hit = byNo.get(key) || seeded[i];
    if (!hit) return ph;
    used.add(String(hit.shot_no || hit.sid || i + 1));
    return {
      ...ph,
      ...hit,
      sid: String(hit.sid || ph.sid || i + 1),
      shot_no: String(hit.shot_no || ph.shot_no || i + 1),
      prompt: String(hit.prompt || '').trim(),
      dialogue: String(hit.dialogue ?? ph.dialogue ?? '').trim(),
      seconds: Number(hit.seconds) > 0 ? Number(hit.seconds) : ph.seconds || 4,
      camera: String(hit.camera || ph.camera || '').trim() || '推近',
      index: i + 1,
    };
  });
  seeded.forEach((r, i) => {
    const key = String(r.shot_no || r.sid || i + 1);
    if (used.has(key)) return;
    if (i >= placeholders.length) {
      out.push({ ...r, index: out.length + 1 });
      used.add(key);
    }
  });
  return out;
}

export function ShotPromptPreviewModal({
  visible,
  shots,
  script = '',
  characters = '',
  dramaName = '',
  title = '预览分镜提示词',
  confirmText = '认可并导入分镜台',
  onConfirm,
  onCancel,
  onDraftReady,
}: {
  visible: boolean;
  shots: ShotLike[] | null | undefined;
  script?: string;
  characters?: string;
  dramaName?: string;
  title?: string;
  confirmText?: string;
  onConfirm: (c: ShotPromptPreviewConfirm) => void | Promise<void>;
  onCancel: () => void;
  /** 生成成功后静默落盘（不关窗、不跳转），便于重开直接展示 */
  onDraftReady?: (c: ShotPromptPreviewConfirm) => void | Promise<void>;
}) {
  const [rows, setRows] = useState<ShotPromptPreviewRow[]>([]);
  const [saving, setSaving] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const [seedNote, setSeedNote] = useState('');
  const genRef = useRef(0);
  const rowsRef = useRef<ShotPromptPreviewRow[]>([]);
  rowsRef.current = rows;

  // 打开瞬间快照，避免 shots/settings 轮询改引用把进行中的生成取消掉
  const shotsRef = useRef(shots);
  const scriptRef = useRef(script);
  const charactersRef = useRef(characters);
  const dramaNameRef = useRef(dramaName);
  const onDraftReadyRef = useRef(onDraftReady);
  shotsRef.current = shots;
  scriptRef.current = script;
  charactersRef.current = characters;
  dramaNameRef.current = dramaName;
  onDraftReadyRef.current = onDraftReady;

  const cacheKey = () => ({
    dramaName: String(dramaNameRef.current || ''),
    script: String(scriptRef.current || ''),
    shotCount: Math.max(
      shotsToPreviewRows(shotsRef.current).length,
      rowsRef.current.length,
      1,
    ),
  });

  const safeFallback = (preferred: ShotPromptPreviewRow[]) => {
    const cleaned = sanitizePreviewRowsForRewrite(preferred);
    if (cleaned.length) return cleaned;
    const n = Math.max(1, shotsToPreviewRows(shotsRef.current).length || 6);
    return makePlaceholderPreviewRows(n);
  };

  const persistDraft = (merged: ShotPromptPreviewRow[]) => {
    rememberPreviewDraft({
      dramaName: String(dramaNameRef.current || ''),
      script: String(scriptRef.current || ''),
      shotCount: merged.length || cacheKey().shotCount,
    }, merged);
    const cb = onDraftReadyRef.current;
    if (!cb) return;
    void Promise.resolve(cb({ rows: merged })).catch(() => {
      /* 静默落盘失败不打断预览 */
    });
  };

  const applySeedResult = (
    r: Awaited<ReturnType<typeof generateDraftVisualRows>>,
    fallback: ShotPromptPreviewRow[],
    reason: 'open' | 'reseed' | 'rewrite',
  ) => {
    if (r.rows.length) {
      const merged = mergeSeedRows(fallback, r.rows);
      setRows(merged);
      setSeedNote(
        reason === 'open' && r.source === 'llm'
          ? (fallback.length ? r.note : `尚未拆镜。${r.note}`)
          : r.note,
      );
      // 写入会话缓存（全合格才进缓存）+ 静默落盘，重开不再自动重写
      persistDraft(merged);
      return;
    }
    const keep = safeFallback(fallback);
    setRows(keep);
    setSeedNote(
      (r.note || '重写失败')
      + ' 未保留剧本拼贴；画面提示词已留空。请检查豆包文本通道后点「按剧本重生成草稿行」。',
    );
  };

  const runLlmSeed = async (s: string, reason: 'open' | 'reseed' | 'rewrite') => {
    const gen = ++genRef.current;
    const base = rowsRef.current.length
      ? rowsRef.current
      : (shotsToPreviewRows(shotsRef.current).length
        ? shotsToPreviewRows(shotsRef.current)
        : makePlaceholderPreviewRows(6));
    // 强制重生成：洗掉旧词，避免和「打开跳过」混淆
    const fallback = withGeneratingPlaceholders(
      reason === 'reseed'
        ? sanitizePreviewRowsForRewrite(base.map((r) => ({ ...r, prompt: '' })))
        : safeFallback(base),
    );
    setRows(fallback);
    setSeeding(true);
    setSeedNote(
      reason === 'reseed' || reason === 'rewrite'
        ? '正在用文本模型按五条铁律重写画面提示词（约 1–3 分钟，请勿关闭）…'
        : '正在用文本模型生成画面提示词草稿（约 1–3 分钟）…',
    );
    try {
      const r = await generateDraftVisualRows(s, {
        characters: String(charactersRef.current || ''),
        dramaName: String(dramaNameRef.current || ''),
        targetShots: fallback.length || undefined,
      });
      if (gen !== genRef.current) return;
      applySeedResult(r, fallback, reason);
    } catch (e) {
      if (gen !== genRef.current) return;
      const err = e instanceof Error ? e.message : String(e || 'unknown');
      setRows(fallback);
      setSeedNote(`生成失败（${err}）。未保留剧本拼贴；请点「按剧本重生成草稿行」重试。`);
    } finally {
      if (gen === genRef.current) setSeeding(false);
    }
  };

  // 只在 visible: false→true 时启动一次；关闭时作废进行中的生成（保留已填 rows / 缓存）
  useEffect(() => {
    if (!visible) {
      genRef.current += 1;
      setSeeding(false);
      return;
    }
    const gen = ++genRef.current;
    let cancelled = false;
    const boot = async () => {
      const fromShots = shotsToPreviewRows(shotsRef.current);
      const s = String(scriptRef.current || '').trim();
      setSaving(false);

      const showGood = (good: ShotPromptPreviewRow[], note = '') => {
        if (cancelled || gen !== genRef.current) return;
        setRows(good);
        setSeedNote(note);
        setSeeding(false);
      };

      // ① 落盘分镜已全部合格 → 直接展示，绝不重写
      if (fromShots.length && previewRowsAllPass(fromShots)) {
        showGood(fromShots, '');
        rememberPreviewDraft({
          dramaName: String(dramaNameRef.current || ''),
          script: s,
          shotCount: fromShots.length,
        }, fromShots);
        return;
      }

      // ② 本会话刚生成过的合格草稿（含关闭未点「认可」）→ 直接展示
      const cached = recallPreviewDraft({
        dramaName: String(dramaNameRef.current || ''),
        script: s,
        shotCount: fromShots.length || rowsRef.current.length || 0,
      });
      if (cached && previewRowsAllPass(cached)) {
        // 镜数以落盘为准时对齐；否则用缓存
        if (!fromShots.length || cached.length === fromShots.length || previewRowsNeedVisualRewrite(fromShots)) {
          showGood(cached, '');
          // 若落盘仍空，补一次静默落盘
          if (fromShots.length && previewRowsNeedVisualRewrite(fromShots)) {
            persistDraft(cached);
          }
          return;
        }
      }

      // ③ 弹窗本地 state 仍保留合格行（同镜数）→ 直接展示，勿用空 CSV 冲掉
      if (
        rowsRef.current.length
        && previewRowsAllPass(rowsRef.current)
        && (!fromShots.length || rowsRef.current.length === fromShots.length || previewRowsNeedVisualRewrite(fromShots))
      ) {
        showGood(rowsRef.current, '');
        rememberPreviewDraft({
          dramaName: String(dramaNameRef.current || ''),
          script: s,
          shotCount: rowsRef.current.length,
        }, rowsRef.current);
        if (fromShots.length && previewRowsNeedVisualRewrite(fromShots)) {
          persistDraft(rowsRef.current);
        }
        return;
      }

      // ④ 落盘有行但不合格/空 + 有剧本 → 自动重写（保留已合格行，不整表抹成空再闪「已填0」）
      if (fromShots.length && previewRowsNeedVisualRewrite(fromShots) && s) {
        const cleaned = withGeneratingPlaceholders(sanitizePreviewRowsForRewrite(fromShots));
        const alreadyFilled = cleaned.filter((r) => String(r.prompt || '').trim()).length;
        setRows(cleaned);
        setSeeding(true);
        setSeedNote(
          alreadyFilled > 0
            ? `检测到 ${cleaned.length - alreadyFilled} 镜画面提示词不合格/为空。正在按五条铁律补写（已保留 ${alreadyFilled} 镜合格词）…`
            : '检测到画面提示词不合格或为空。正在按五条铁律重写（约 1–3 分钟，每行生成后会自动填入）…',
        );
        try {
          const r = await generateDraftVisualRows(s, {
            characters: String(charactersRef.current || ''),
            dramaName: String(dramaNameRef.current || ''),
            targetShots: cleaned.length || undefined,
          });
          if (cancelled || gen !== genRef.current) return;
          applySeedResult(r, cleaned, 'rewrite');
        } catch (e) {
          if (cancelled || gen !== genRef.current) return;
          const err = e instanceof Error ? e.message : String(e || 'unknown');
          // 失败时若有已合格行，继续展示它们，勿整表留空
          setRows(cleaned);
          setSeedNote(`重写失败（${err}）。未保留剧本拼贴；请点「按剧本重生成草稿行」重试。`);
        } finally {
          if (!cancelled && gen === genRef.current) setSeeding(false);
        }
        return;
      }

      if (fromShots.length) {
        if (cancelled || gen !== genRef.current) return;
        if (previewRowsNeedVisualRewrite(fromShots)) {
          const cleaned = sanitizePreviewRowsForRewrite(fromShots);
          setRows(cleaned);
          setSeedNote('现有画面提示词不合格且无剧本文本可重写。请手填合格提示词，或先到设定页粘贴剧本后重生成。');
          setSeeding(false);
          return;
        }
        showGood(fromShots, '');
        return;
      }

      if (s) {
        const placeholders = makePlaceholderPreviewRows(6);
        setRows(placeholders);
        setSeeding(true);
        setSeedNote('尚未拆镜。正在用文本模型生成画面提示词草稿（约 1–3 分钟）…');
        try {
          const r = await generateDraftVisualRows(s, {
            characters: String(charactersRef.current || ''),
            dramaName: String(dramaNameRef.current || ''),
          });
          if (cancelled || gen !== genRef.current) return;
          applySeedResult(r, placeholders, 'open');
        } catch (e) {
          if (cancelled || gen !== genRef.current) return;
          const err = e instanceof Error ? e.message : String(e || 'unknown');
          setRows(placeholders);
          setSeedNote(`生成失败（${err}）。已保留空占位行；请点「按剧本重生成草稿行」重试。`);
        } finally {
          if (!cancelled && gen === genRef.current) setSeeding(false);
        }
      } else {
        if (cancelled || gen !== genRef.current) return;
        setRows([oneEmptyRow()]);
        setSeedNote('还没有分镜，也没有剧本文本。可手填画面提示词后导入，或先到设定页粘贴剧本。');
        setSeeding(false);
      }
    };
    void boot();
    return () => {
      cancelled = true;
    };
    // 故意不依赖 shots/script：轮询/refreshBoot 改引用不得取消写回
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visible]);

  const stats = useMemo(() => previewStats(rows), [rows]);
  const ready = previewRowsReady(rows);
  const badCount = useMemo(() => collageBadCount(rows), [rows]);
  const emptyCount = useMemo(
    () => rows.filter((r) => !String(r.prompt || '').trim()).length,
    [rows],
  );
  const canImport = ready && badCount === 0 && emptyCount === 0 && !seeding;

  const patchRow = (idx: number, patch: Partial<ShotPromptPreviewRow>) => {
    setRows((prev) => prev.map((r, i) => (i === idx ? { ...r, ...patch } : r)));
  };

  const addEmptyRow = () => {
    setRows((prev) => {
      const n = prev.length + 1;
      return [...prev, oneEmptyRow(n)];
    });
  };

  const reseedFromScript = () => {
    const s = String(scriptRef.current || script || '').trim();
    if (!s) return;
    void runLlmSeed(s, 'reseed');
  };

  return (
    <Modal
      title={title}
      visible={visible}
      onCancel={onCancel}
      footer={null}
      width={720}
      centered
      maskClosable={false}
      zIndex={1100}
      bodyStyle={{ maxHeight: '72vh', overflow: 'auto' }}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <Text type="tertiary" size="small">
          每镜须含场景、景别、镜头角度、画面内容、整体色调；角色写定妆外貌；禁止集标题/△动作行/对白拼贴；取动作发生前定格。已有合格提示词时打开预览不会自动重写；不满意再点「按剧本重生成草稿行」。
        </Text>
        {seedNote ? (
          <Banner type={seeding ? 'info' : (badCount ? 'warning' : 'info')} closeIcon={null} description={seedNote} />
        ) : null}
        <Banner
          type={canImport ? 'success' : (seeding ? 'info' : 'warning')}
          closeIcon={null}
          description={
            seeding
              ? `共 ${stats.total} 镜 · 正在生成画面提示词（已填 ${stats.filled} / 空 ${emptyCount}），请稍候…`
              : canImport
                ? `共 ${stats.total} 镜 · 已填合格提示词 ${stats.filled} · 空 ${stats.empty}`
                : badCount
                  ? `共 ${stats.total} 镜 · 仍有 ${badCount} 镜像剧本拼贴/缺景别角度色调，请重生成或手改后再导入`
                  : `共 ${stats.total} 镜，画面提示词仍为空。请点「按剧本重生成草稿行」（走豆包文本），或手填合格描述。`
          }
        />
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          <Button size="small" onClick={addEmptyRow} disabled={saving || seeding}>加一镜空行</Button>
          {String(script || scriptRef.current || '').trim() ? (
            <Button
              size="small"
              theme="solid"
              type="secondary"
              loading={seeding}
              disabled={saving}
              onClick={reseedFromScript}
            >
              按剧本重生成草稿行
            </Button>
          ) : null}
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          {rows.map((r, i) => {
            const promptText = String(r.prompt || '');
            const bad = !!promptText.trim() && looksLikeRawScriptPrompt(promptText);
            const waiting = seeding && !promptText.trim();
            return (
              <div
                key={`${r.sid}-${i}`}
                style={{
                  padding: 12,
                  borderRadius: 10,
                  border: bad ? '1px solid var(--semi-color-danger)' : '1px solid var(--semi-color-border)',
                  background: 'var(--semi-color-bg-1)',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
                  <Text strong>镜 {r.shot_no || i + 1}</Text>
                  {waiting ? <Text type="secondary" size="small">生成中…</Text> : null}
                  {bad ? <Text type="danger" size="small">不合格（像剧本拼贴）</Text> : null}
                  {!waiting && !bad && promptText.trim() ? (
                    <Text type="success" size="small">已填</Text>
                  ) : null}
                  <Text type="tertiary" size="small">时长</Text>
                  <InputNumber
                    value={r.seconds}
                    min={0.5}
                    max={60}
                    step={0.5}
                    style={{ width: 88 }}
                    disabled={seeding}
                    onChange={(v) => patchRow(i, { seconds: Number(v) || 4 })}
                  />
                  <Text type="tertiary" size="small">运镜</Text>
                  <TextArea
                    value={r.camera}
                    autosize={{ minRows: 1, maxRows: 1 }}
                    style={{ width: 120, marginBottom: 0 }}
                    disabled={seeding}
                    onChange={(v) => patchRow(i, { camera: v })}
                  />
                </div>
                <Text strong size="small">画面提示词（可改）</Text>
                <TextArea
                  value={waiting ? '' : promptText}
                  onChange={(v) => patchRow(i, { prompt: v })}
                  autosize={{ minRows: 2, maxRows: 8 }}
                  disabled={seeding && waiting}
                  placeholder={
                    waiting
                      ? '正在按五条铁律生成：景别+角度+场景+外貌+色调（完成后自动填入）…'
                      : '景别 + 镜头角度 + 场景 + 角色外貌与姿态 + 整体色调（动作发生前定格；不要集标题/△/对白）'
                  }
                  style={{ marginTop: 6, marginBottom: 8 }}
                />
                <Text strong size="small">台词 / 文案</Text>
                <TextArea
                  value={r.dialogue}
                  onChange={(v) => patchRow(i, { dialogue: v })}
                  autosize={{ minRows: 1, maxRows: 4 }}
                  disabled={seeding && waiting}
                  placeholder={waiting ? '生成中…' : '对白 / 旁白（可空）'}
                  style={{ marginTop: 6 }}
                />
              </div>
            );
          })}
        </div>
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 4 }}>
          <Button
            type="tertiary"
            disabled={saving}
            title="关闭预览并前往全局资产生成定妆照"
            onClick={() => {
              onCancel();
              try { dispatchOpenSettings({ tab: 'script' }); } catch { /* */ }
            }}
          >先去生成定妆照</Button>
          <Button onClick={onCancel} disabled={saving}>稍后再说</Button>
          <Button
            theme="solid"
            type="primary"
            loading={saving}
            disabled={!canImport}
            onClick={async () => {
              const norm = normalizePreviewRows(rows);
              const stillBad = norm.filter((r) => looksLikeRawScriptPrompt(r.prompt));
              if (stillBad.length) {
                Toast.warning({
                  content: `还有 ${stillBad.length} 镜画面提示词不合格（集号/△/对白拼贴或缺景别角度色调），无法导入`,
                  duration: 5,
                });
                return;
              }
              if (!norm.some((r) => r.prompt.trim())) {
                Toast.warning({ content: '画面提示词全空，无法导入', duration: 4 });
                return;
              }
              setSaving(true);
              try {
                await onConfirm({ rows: norm });
              } finally {
                setSaving(false);
              }
            }}
          >
            {confirmText}
          </Button>
        </div>
      </div>
    </Modal>
  );
}