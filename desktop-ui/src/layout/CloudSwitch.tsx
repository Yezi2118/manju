/* ══════════════════════════════════════════════════════════════════
   云服务器开关（顶栏常驻）
   · 一眼看到：没配令牌 / 没实例 / 已关机 / 启动中 / 运行中
   · 一点就能：开机 / 关机并释放 GPU —— 不用切到「云服务器」页
   ⭐ 为什么放顶栏：出图前最常做的动作就是「把 GPU 开起来」，
      而它现在藏在二级页面里。顶栏是全局控制面板，
      放这里等于把「花钱的那一下」放在用户每次都会看到的地方。
   ⚠️ 开机会计费 ⇒ 必须二次确认；关机分「保留 GPU」和「释放 GPU」两种，
      默认引导到「释放 GPU」（真正停止计费），另一个明确标注仍会扣费。
   ⚠️ 只轮询**已配置令牌**的账号，且间隔 30s —— 云接口有频率限制，
      顶栏组件每页都在，轮询太勤会拖慢整体响应。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Button, Modal, Popover, Tag, Typography } from '@douyinfe/semi-ui';
import { IconServer, IconPlay, IconExit, IconRefresh } from '@douyinfe/semi-icons';
import * as api from '../api';
import { useApp } from '../store/AppContext';
import { requestPage } from './pages';
import { dispatchOpenSettings } from '../hotkeys';

const { Text } = Typography;

type Tone = 'green' | 'blue' | 'grey' | 'red' | 'orange';

/** 实例状态归一 —— 与 CloudPage 的 statusView 保持同一套判定。
 *  ⚠️ 认不出的值原样显示（灰），**不要**猜成运行中：猜错会让用户
 *     以为机器开着，实际没开，出图直接失败。 */
function view(raw?: string): { text: string; tone: Tone } {
  const s = String(raw ?? '').toLowerCase();
  if (!s) return { text: '未知', tone: 'grey' };
  if (s.includes('booting') || s.includes('starting') || s.includes('creating')) {
    return { text: '启动中', tone: 'blue' };
  }
  if (s.includes('running') || s.includes('active')) return { text: '运行中', tone: 'green' };
  if (s.includes('shutdown') || s.includes('stopped') || s.includes('off')) {
    return { text: '已关机', tone: 'grey' };
  }
  if (s.includes('error') || s.includes('fail')) return { text: '异常', tone: 'red' };
  return { text: String(raw), tone: 'grey' };
}

/** 轮询间隔：30s。云接口有频率限制，顶栏又常驻所有页面，不能太勤。 */
const POLL_MS = 30_000;

export function CloudSwitch() {
  const { settings, say } = useApp();
  const token = String(settings.xgc_token ?? '').trim();
  const [rows, setRows] = useState<api.XgcInstance[]>([]);
  const [balance, setBalance] = useState<number | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const timer = useRef<number | null>(null);

  const load = useCallback(async (silent = true) => {
    if (!token) { setRows([]); setLoaded(true); return; }
    try {
      const r = await api.xgcInstances();
      if (r.ok) {
        setRows(r.instances || []);
        setBalance(typeof r.balance === 'number' ? r.balance : null);
      } else if (!silent) {
        say(`云服务器：${r.desc || '拉取失败'}`, 'err', 8000);
      }
    } catch {
      /* 静默：顶栏组件不能因为云接口抖动就弹错误 */
    } finally {
      setLoaded(true);
    }
  }, [say, token]);

  /* 令牌变了立刻重拉；之后每 30s 刷一次（页面隐藏时跳过，省流量） */
  useEffect(() => {
    void load(true);
    if (!token) return;
    timer.current = window.setInterval(() => {
      if (!document.hidden) void load(true);
    }, POLL_MS);
    return () => {
      if (timer.current) window.clearInterval(timer.current);
      timer.current = null;
    };
  }, [load, token]);

  /** 挑一台主实例：优先运行中的（操作它不额外花钱） */
  const primary = rows.find((r) => view(String(r.status ?? '')).text === '运行中') || rows[0];
  const st = view(String(primary?.status ?? ''));
  const id = String(primary?.id ?? '');
  const ready = st.text === '运行中';

  const act = useCallback(async (
    action: api.XgcAction, label: string, hint: string, danger = false,
  ) => {
    if (!id) return;
    const run = async () => {
      setBusy(true);
      try {
        const r = await api.xgcCall(action, id);
        if (!r.ok) {
          say(`${label}失败：${r.desc || '未知错误'}`, 'err', 10000);
        } else {
          say(`${label}已提交，状态刷新中…`, 'ok', 5000);
          /* 开机/关机是异步的，等 2s 再拉一次让标签尽快变化 */
          window.setTimeout(() => void load(true), 2000);
        }
      } catch (e) {
        say(`${label}失败：${(e as Error).message}`, 'err', 9000);
      } finally {
        setBusy(false);
        setOpen(false);
      }
    };
    if (!danger) { await run(); return; }
    Modal.confirm({
      title: `确认${label}？`,
      content: <div style={{ lineHeight: 1.8 }}>{hint}</div>,
      okText: `确认${label}`,
      cancelText: '取消',
      okButtonProps: { type: 'danger' },
      onOk: () => void run(),
    });
  }, [id, load, say]);

  /* 没填令牌：不显示。顶栏寸土寸金，没配置时不该占位。 */
  if (!token) return null;

  const body = (
    <div style={{ width: 288, fontSize: 12.5, lineHeight: 1.9 }}>
      {!loaded ? (
        <Text type="tertiary">读取中…</Text>
      ) : !primary ? (
        <div>
          <Text type="tertiary">
            账号下还没有实例。
          </Text>
          {/* ⭐ 无实例时最该给的是「怎么建」和「去建」，
              而不是一句干巴巴的说明 —— 用户看到这里就是想用机器。 */}
          <div style={{ display: 'flex', gap: 8, marginTop: 10, flexWrap: 'wrap' }}>
            <Button
              size="small" theme="solid" type="primary" icon={<IconServer />}
              onClick={() => { setOpen(false); dispatchOpenSettings({ tab: 'cloud' }); }}
            >去部署实例</Button>
            <Button
              size="small" theme="borderless" type="tertiary" icon={<IconRefresh />}
              loading={busy} onClick={() => void load(false)}
            >刷新</Button>
          </div>
          {balance !== null && (
            <div style={{
              marginTop: 10, paddingTop: 8,
              borderTop: '1px solid var(--semi-color-border)',
              color: 'var(--semi-color-text-3)', fontSize: 11.5,
            }}>
              余额 <b>¥{Number(balance).toFixed(2)}</b>
            </div>
          )}
        </div>
      ) : (
        <>
          <div style={{ fontWeight: 600 }}>{String(primary.name ?? id)}</div>
          <div style={{ color: 'var(--semi-color-text-2)', marginBottom: 8 }}>
            {st.text} · {String(primary.gpu_model ?? '—')}
            {primary.gpu_count ? ` × ${primary.gpu_count}` : ''}
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {!ready && (
              <Button
                size="small" theme="solid" type="primary" icon={<IconPlay />}
                loading={busy}
                onClick={() => void act('boot', '开机',
                  '开机会按 GPU 型号 × 时长开始计费。确认要开吗？', true)}
              >开机</Button>
            )}
            {ready && (
              <>
                <Button
                  size="small" theme="solid" type="primary"
                  onClick={() => {
                    const u = String(primary.jupyter_url ?? '').trim();
                    if (u) window.open(u, '_blank', 'noopener');
                    else say('实例还没给出访问地址，稍等几秒再试', 'warn', 5000);
                  }}
                >打开</Button>
                <Button
                  size="small" theme="light" type="danger" icon={<IconExit />}
                  loading={busy}
                  onClick={() => void act('release_gpu', '关机并释放 GPU',
                    '关机并释放 GPU，算力费停止；磁盘与数据保留，下次开机需重新分配 GPU。', true)}
                >关机</Button>
              </>
            )}
            <Button
              size="small" theme="borderless" type="tertiary" icon={<IconRefresh />}
              loading={busy} onClick={() => void load(false)}
            >刷新</Button>
          </div>

          <div style={{
            marginTop: 10, paddingTop: 8,
            borderTop: '1px solid var(--semi-color-border)',
            color: 'var(--semi-color-text-3)', fontSize: 11.5, lineHeight: 1.7,
          }}>
            {balance !== null && (
              <div style={{ marginBottom: 4 }}>
                余额 <b>¥{Number(balance).toFixed(2)}</b>
              </div>
            )}
            想彻底停止计费请用「关机」（释放 GPU）；
            普通关机若保留 GPU 仍可能继续扣费。
          </div>
        </>
      )}
    </div>
  );

  return (
    <Popover
      content={body}
      trigger="click"
      position="bottomRight"
      visible={open}
      onVisibleChange={setOpen}
    >
      <Tag
        color={st.tone}
        prefixIcon={<IconServer />}
        size="small"
        style={{ cursor: 'pointer', userSelect: 'none' }}
      >
        {!loaded ? '云机 …' : !primary ? '云机 无实例' : `云机 ${st.text}`}
      </Tag>
    </Popover>
  );
}
