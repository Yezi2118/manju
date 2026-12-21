/* ══════════════════════════════════════════════════════════════════
   OpenAI 兼容接口「连通性测试」按钮 + 结果展示
   ⭐ 为什么单独抽出来：生图 / 生视频两处逻辑完全一样，
      复制两份必然有一处漏改（本项目已经吃过这种亏）。
   ⚠️ 探测只发 GET {base}/models —— OpenAI 兼容规范里唯一不产生计费的读接口。
      绝不能在测试里发 images/generations（那会真扣钱）。
   ⚠️ 结果必须**直接显示**（不是只塞进 toast）：
      「401 = 地址通了但 Key 错」「404 = 地址错了」是两种完全不同的修法，
      一闪而过的提示用户根本来不及看。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useState } from 'react';
import { Button, Tag, Typography } from '@douyinfe/semi-ui';
import { IconLink } from '@douyinfe/semi-icons';
import * as api from '../api';

const { Text } = Typography;

interface Props {
  kind: 'img' | 'vid' | 'llm' | 'tts';
  /** 当前界面上的值（还没保存也能测） */
  base: string;
  apiKey: string;
  /** 没填齐时禁用，避免必然失败的请求 */
  disabled?: boolean;
  /** ⭐ 按钮行尾的附加内容（如「保存」）。
   *  ⚠️ 必须放这一行、不能放在组件后面：测试结果面板一展开就有几百像素高，
   *     会把组件之后的东西全推到看不见的地方 —— 用户填完 Key 后
   *     视线还在输入框附近，根本找不到保存按钮。 */
  extra?: React.ReactNode;
}

/** 各 stage 的中文修法建议 —— 用户看到就知道该改哪一格 */
const HINT: Record<api.ApiProbeResult['stage'], string> = {
  ok: '',
  config: '先把接口地址和 API Key 都填上。',
  auth: '地址是通的，问题在 Key。检查是否复制完整、有没有多余空格、是不是这一家的 Key。',
  url: '地址可达但路径不对。多数中转站要带 /v1（如 https://xxx.com/v1），'
    + '少数要带自己的前缀，以中转站文档为准。',
  http: '服务端返回了错误。看下面的详情，或换个时间再试。',
  net: '网络层就没通。检查地址有没有写错、服务是否在运行、是否需要代理。',
};

export function ApiProbeButton({ kind, base, apiKey, disabled, extra }: Props) {
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<api.ApiProbeResult | null>(null);

  const run = useCallback(async () => {
    setBusy(true);
    setRes(null);
    try {
      const r = await api.probeApi(kind, base, apiKey);
      setRes(r);
    } catch (e) {
      setRes({
        ok: false, stage: 'net', base,
        desc: (e as Error).message || '请求失败',
      });
    } finally {
      setBusy(false);
    }
  }, [kind, base, apiKey]);

  return (
    <div style={{ marginTop: 10 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <Button
          size="small"
          icon={<IconLink />}
          loading={busy}
          disabled={disabled}
          onClick={() => void run()}
          theme="light"
          type="primary"
        >
          测试连通
        </Button>
        <Text type="tertiary" size="small">
          只发一次 GET /models，不产生任何计费
        </Text>
        {extra}
      </div>

      {res && (() => {
        /* ⭐ 三态而不是两态：`ok:true` 但余额不足时**不能**显示绿色「连通」。
           /models 不校验余额，能列模型却出不了图 —— 绿色会让人以为万事俱备，
           然后白跑一整轮分镜才发现每次都是 403。 */
        const noMoney = res.ok && /余额不足/.test(res.desc || '');
        const tone = !res.ok ? 'bad' : (noMoney ? 'warn' : 'good');
        const bg = tone === 'good'
          ? 'var(--semi-color-success-light-default)'
          : tone === 'warn'
            ? 'var(--semi-color-warning-light-default)'
            : 'var(--semi-color-danger-light-default)';
        const bd = tone === 'good'
          ? 'var(--semi-color-success-light-active)'
          : tone === 'warn'
            ? 'var(--semi-color-warning-light-active)'
            : 'var(--semi-color-danger-light-active)';
        return (
        <div style={{
          marginTop: 10, padding: '10px 12px', borderRadius: 4,
          fontSize: 12.5, lineHeight: 1.85,
          background: bg,
          border: `1px solid ${bd}`,
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <Tag size="small" color={tone === 'good' ? 'green' : (tone === 'warn' ? 'orange' : 'red')}>
              {tone === 'good' ? '连通' : (tone === 'warn' ? '余额不足' : '失败')}
            </Tag>
            <b>{res.desc}</b>
          </div>

          {/* 归一后的实际请求地址 —— 用户最容易在这里发现「少写了 /v1」 */}
          {res.url && (
            <div style={{ marginTop: 6, color: 'var(--semi-color-text-2)' }}>
              实际请求：<code className="drama-mono">{res.url}</code>
            </div>
          )}

          {!res.ok && HINT[res.stage] && (
            <div style={{ marginTop: 6, color: 'var(--semi-color-text-1)' }}>
              💡 {HINT[res.stage]}
            </div>
          )}

          {res.ok && (res.model_count || 0) > 0 && (
            <div style={{ marginTop: 6, color: 'var(--semi-color-text-2)' }}>
              可用模型 {res.model_count} 个：
              <span style={{ color: 'var(--semi-color-text-1)' }}>
                {(res.models || []).slice(0, 8).join('、')}
                {(res.model_count || 0) > 8 ? ' …' : ''}
              </span>
            </div>
          )}

          {res.detail && (
            <div style={{
              marginTop: 6, color: 'var(--semi-color-text-3)', fontSize: 11.5,
              whiteSpace: 'pre-wrap', wordBreak: 'break-all',
            }}>
              服务端原文：{res.detail}
            </div>
          )}
        </div>
        );
      })()}
    </div>
  );
}
