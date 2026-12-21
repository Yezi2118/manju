/* 生图「模型名」：自动拉取下拉 + 可手填 + 生图测试 */
/* IMGMODEL_CUSTOM_LIST_V3: Input + custom panel; no Semi Select filter */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Button, Input, Progress, Tag, Typography } from '@douyinfe/semi-ui';
import { IconRefresh, IconPlay, IconCaretdown } from '@douyinfe/semi-icons';
import * as api from '../api';
import { API_BASE } from '../api';

const { Text } = Typography;

export type ImgModelChannel = 'direct' | 'doubao';

interface Props {
  /** 绑定的设置字段值 */
  value: string;
  onChange: (v: string) => void;
  channel: ImgModelChannel;
  /** 拉取用凭据（界面上当前值，可未保存） */
  base?: string;
  apiKey?: string;
  placeholder?: string;
  tip?: string;
  /** 一并传给生图测试的额外字段 */
  testExtra?: Record<string, unknown>;
  disabled?: boolean;
}

export function ImgModelField({
  value, onChange, channel, base, apiKey,
  placeholder, testExtra, disabled,
}: Props) {
  const [loading, setLoading] = useState(false);
  const [models, setModels] = useState<string[]>([]);
  const [listDesc, setListDesc] = useState<string>('');
  const [listOk, setListOk] = useState<boolean | null>(null);
  const [testing, setTesting] = useState(false);
  const [testElapsedSec, setTestElapsedSec] = useState(0);
  const [testRes, setTestRes] = useState<api.DirectImgTestResult | null>(null);
  const [open, setOpen] = useState(false);
  const [panelQuery, setPanelQuery] = useState('');
  const testStartedAt = useRef<number | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setListDesc('');
    try {
      const r = await api.fetchDirectImgModels({
        channel,
        base: base ?? '',
        key: apiKey ?? '',
      });
      const list = Array.isArray(r.models) ? r.models.filter(Boolean) : [];
      setModels(list);
      const ok = !!r.ok;
      setListOk(ok);
      console.info('[ImgModelField]', channel, 'models', list.length);
      if (ok) {
        setListDesc(r.desc?.includes('已拉取') ? r.desc : `已拉取 ${list.length} 个`);
        if (channel === 'direct' && list.length <= 1) {
          console.warn('[ImgModelField] unexpected: channel=direct fetched <=1 model', list);
        }
      } else {
        setListDesc(r.desc || '拉取失败，可手动输入');
      }
    } catch (e) {
      setModels([]);
      setListOk(false);
      setListDesc((e as Error).message || '拉取失败');
      console.info('[ImgModelField]', channel, 'models', 0, 'error', e);
    } finally {
      setLoading(false);
    }
  }, [channel, base, apiKey]);

  // 凭据变化后自动拉一次
  useEffect(() => {
    const ready = channel === 'doubao'
      ? !!(apiKey && String(apiKey).trim())
      : !!(base && String(base).trim() && apiKey && String(apiKey).trim());
    if (!ready) {
      setModels(value ? [value] : []);
      setListOk(null);
      setListDesc(channel === 'doubao' ? '填 Key 后可自动拉取' : '填地址和 Key 后可自动拉取');
      return;
    }
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [channel, base, apiKey]);

  // 生图测试：前端 elapsed 计时（后端同步接口无 SSE）
  useEffect(() => {
    if (!testing) {
      testStartedAt.current = null;
      return;
    }
    testStartedAt.current = Date.now();
    setTestElapsedSec(0);
    const id = window.setInterval(() => {
      const t0 = testStartedAt.current;
      if (t0 == null) return;
      setTestElapsedSec(Math.max(0, Math.floor((Date.now() - t0) / 1000)));
    }, 1000);
    return () => {
      window.clearInterval(id);
    };
  }, [testing]);

  // 点击外部关闭面板
  useEffect(() => {
    if (!open) return;
    const onDoc = (ev: MouseEvent) => {
      const el = wrapRef.current;
      if (!el) return;
      if (!el.contains(ev.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDoc);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDoc);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  useEffect(() => {
    if (open) {
      setPanelQuery('');
      // 打开后聚焦面板内搜索框
      window.setTimeout(() => {
        try {
          const root = wrapRef.current;
          const inp = root?.querySelector('input');
          (inp as HTMLInputElement | null | undefined)?.focus();
        } catch { /* ignore */ }
      }, 0);
    }
  }, [open]);

  /** 全量选项：models 全部 + 当前值（若不在列表中） */
  const allOptions = useMemo(() => {
    const set = new Set<string>();
    const out: string[] = [];
    const push = (m: string) => {
      const v = String(m || '').trim();
      if (!v || set.has(v)) return;
      set.add(v);
      out.push(v);
    };
    for (const m of models) push(m);
    if (value) push(value);
    return out;
  }, [models, value]);

  /** 仅过滤自定义列表；空搜索 = 显示全部 */
  const visibleOptions = useMemo(() => {
    const q = String(panelQuery ?? '').trim().toLowerCase();
    if (!q) return allOptions;
    return allOptions.filter((m) => m.toLowerCase().includes(q));
  }, [allOptions, panelQuery]);

  const runTest = useCallback(async () => {
    setTesting(true);
    setTestRes(null);
    setTestElapsedSec(0);
    try {
      const body: Parameters<typeof api.testDirectImg>[0] = {
        channel,
        ...(testExtra || {}),
      };
      if (channel === 'direct') {
        body.force_direct = true;
        body.img_api_base = base;
        body.img_api_key = apiKey;
        body.img_api_model = value;
      } else {
        body.doubao_img_model = value;
        if (apiKey) body.doubao_api_key = apiKey;
        if (base) body.doubao_base_url = base;
      }
      const r = await api.testDirectImg(body);
      setTestRes(r);
    } catch (e) {
      setTestRes({
        ok: false,
        stage: 'fail',
        desc: (e as Error).message || '请求失败',
      });
    } finally {
      setTesting(false);
    }
  }, [channel, base, apiKey, value, testExtra]);

  const canTest = !disabled && !!String(value || '').trim() && (
    channel === 'doubao'
      ? !!(apiKey && String(apiKey).trim())
      : !!(base && String(base).trim() && apiKey && String(apiKey).trim())
  );

  const thumbSrc = testRes?.ok && testRes.url
    ? (testRes.url.startsWith('http') ? testRes.url : `${API_BASE}${testRes.url}`)
    : '';

  const pick = (m: string) => {
    onChange(m);
    setOpen(false);
  };

  return (
    <div>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        <div ref={wrapRef} style={{ flex: 1, minWidth: 0, position: 'relative' }}>
          <div style={{ display: 'flex', gap: 0, alignItems: 'stretch' }}>
            <Input
              value={value || ''}
              onChange={(v) => onChange(String(v ?? ''))}
              placeholder={placeholder || '选择或输入模型名'}
              disabled={disabled}
              style={{ flex: 1, minWidth: 0 }}
              onFocus={() => { /* 允许手填；不强制打开列表 */ }}
            />
            <Button
              icon={<IconCaretdown />}
              disabled={disabled}
              loading={loading}
              theme="outline"
              type="tertiary"
              onClick={() => setOpen((o) => !o)}
              title={open ? '收起模型列表' : '展开模型列表'}
              style={{ marginLeft: 4, flexShrink: 0 }}
            />
          </div>
          {open && (
            <div
              style={{
                position: 'absolute',
                zIndex: 1050,
                left: 0,
                right: 0,
                top: '100%',
                marginTop: 4,
                background: 'var(--semi-color-bg-3)',
                border: '1px solid var(--semi-color-border)',
                borderRadius: 6,
                boxShadow: 'var(--semi-shadow-elevated)',
                padding: 8,
              }}
            >
              <Input
                value={panelQuery}
                onChange={(v) => setPanelQuery(String(v ?? ''))}
                placeholder={`在 ${allOptions.length} 个模型中搜索…`}
                size="small"
                style={{ marginBottom: 8 }}
              />
              <div style={{ maxHeight: 320, overflowY: 'auto' }}>
                {loading && (
                  <div style={{ padding: '8px 10px', color: 'var(--semi-color-text-2)', fontSize: 13 }}>
                    加载中…
                  </div>
                )}
                {!loading && visibleOptions.length === 0 && (
                  <div style={{ padding: '8px 10px', color: 'var(--semi-color-text-2)', fontSize: 13 }}>
                    {listOk === false ? '拉取失败，可直接在上方输入模型名' : '暂无匹配，可直接在上方输入'}
                  </div>
                )}
                {!loading && visibleOptions.map((m) => {
                  const selected = m === value;
                  return (
                    <div
                      key={m}
                      role="option"
                      aria-selected={selected}
                      onMouseDown={(e) => { e.preventDefault(); pick(m); }}
                      style={{
                        padding: '6px 10px',
                        cursor: 'pointer',
                        borderRadius: 4,
                        fontSize: 13,
                        lineHeight: 1.4,
                        wordBreak: 'break-all',
                        background: selected ? 'var(--semi-color-primary-light-default)' : 'transparent',
                        color: selected ? 'var(--semi-color-primary)' : 'var(--semi-color-text-0)',
                      }}
                      onMouseEnter={(e) => {
                        if (!selected) {
                          (e.currentTarget as HTMLDivElement).style.background = 'var(--semi-color-fill-0)';
                        }
                      }}
                      onMouseLeave={(e) => {
                        (e.currentTarget as HTMLDivElement).style.background = selected
                          ? 'var(--semi-color-primary-light-default)'
                          : 'transparent';
                      }}
                    >
                      {m}
                    </div>
                  );
                })}
              </div>
              <div style={{ marginTop: 6, fontSize: 11.5, color: 'var(--semi-color-text-2)' }}>
                显示 {visibleOptions.length} / {allOptions.length}
                {panelQuery.trim() ? `（筛选：${panelQuery.trim()}）` : '（全部）'}
              </div>
            </div>
          )}
        </div>
        <Button
          size="small"
          icon={<IconRefresh />}
          loading={loading}
          disabled={disabled}
          onClick={() => void load()}
          theme="borderless"
          type="tertiary"
          title="刷新模型列表"
        />
      </div>
      <div style={{ marginTop: 6, display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <Button
          size="small"
          icon={<IconPlay />}
          loading={testing}
          disabled={!canTest || testing}
          onClick={() => void runTest()}
          theme="solid"
          type="secondary"
        >
          生图测试
        </Button>
        {listOk === true && !loading && (
          <Tag size="small" color={models.length <= 1 && channel === 'direct' ? 'amber' : 'green'}>
            已拉取 {models.length} 个
          </Tag>
        )}
        {(loading || listDesc || listOk === true) && (
          <Text size="small" type={listOk === false && !loading ? 'danger' : 'tertiary'} strong={listOk === true}>
            {loading ? '正在拉取模型…' : (listDesc || `已拉取 ${models.length} 个`)}
          </Text>
        )}
      </div>

      {testing && (
        <div style={{
          marginTop: 8, padding: '8px 10px', borderRadius: 4,
          background: 'var(--semi-color-fill-0)',
          border: '1px solid var(--semi-color-border)',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginBottom: 6 }}>
            <Text size="small">生图测试中… 已等待 {testElapsedSec}s</Text>
            <Text size="small" type="tertiary">通常约 15–60 秒</Text>
          </div>
          <Progress percent={50} indeterminate showInfo={false} size="small" aria-label="生图测试进度" />
        </div>
      )}

      {testRes && !testing && (
        <div style={{
          marginTop: 8, padding: '8px 10px', borderRadius: 4, fontSize: 12.5, lineHeight: 1.7,
          background: testRes.ok
            ? 'var(--semi-color-success-light-default)'
            : 'var(--semi-color-danger-light-default)',
          border: `1px solid ${testRes.ok
            ? 'var(--semi-color-success-light-active)'
            : 'var(--semi-color-danger-light-active)'}`,
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <Tag size="small" color={testRes.ok ? 'green' : 'red'}>
              {testRes.ok ? 'PASS' : 'FAIL'}
            </Tag>
            <b>{testRes.desc}</b>
            {typeof testRes.ms === 'number' && (
              <Text size="small" type="tertiary">{testRes.ms} ms</Text>
            )}
          </div>
          {testRes.model && (
            <div style={{ color: 'var(--semi-color-text-2)' }}>模型：{testRes.model}</div>
          )}
          {testRes.path && (
            <div style={{ color: 'var(--semi-color-text-2)', wordBreak: 'break-all' }}>
              路径：<code className="drama-mono">{testRes.path}</code>
            </div>
          )}
          {thumbSrc && (
            <div style={{ marginTop: 6 }}>
              <img
                src={thumbSrc}
                alt="生图测试"
                style={{ maxWidth: 160, maxHeight: 160, borderRadius: 4, border: '1px solid var(--semi-color-border)' }}
              />
            </div>
          )}
          {!thumbSrc && testRes.ok && testRes.path && (
            <div style={{ marginTop: 4, color: 'var(--semi-color-text-3)', fontSize: 11.5 }}>
              （无预览 URL，见上方路径）
            </div>
          )}
          {!testRes.ok && testRes.detail && testRes.detail !== testRes.desc && (
            <div style={{ marginTop: 4, color: 'var(--semi-color-text-3)', fontSize: 11.5, wordBreak: 'break-all' }}>
              {testRes.detail}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
