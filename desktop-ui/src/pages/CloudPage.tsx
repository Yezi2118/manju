/* ══════════════════════════════════════════════════════════════════
   云服务器（仙宫云 GPU 实例控制台）
   · 填「访问令牌」→ 列出账号下的实例 → 开机 / 关机 / 释放 GPU / 销毁
   ⭐ 为什么做成页内控制台而不是跳浏览器：
      出图要跑本地 ComfyUI 时，用户得先去租 GPU、开机、等实例就绪、
      再回来改配置 —— 来回跳很容易漏步骤（最常见的是忘了关机，
      GPU 一直计费）。放在这里，一眼能看到「现在到底开没开机」。
   ⚠️ 危险动作（开机花钱 / 销毁删数据）一律二次确认，绝不做成
      点一下就执行的按钮。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useEffect, useState } from 'react';
import {
  Banner, Button, Input, InputNumber, Modal, Select, Table, Tag, Typography,
} from '@douyinfe/semi-ui';
import {
  IconRefresh, IconPlay, IconExit, IconDelete, IconKey,
} from '@douyinfe/semi-icons';
import * as api from '../api';
import { useApp } from '../store/AppContext';
import { Field, FieldGrid, SectionCard } from '../components/Field';
import { SaveSettingsButton } from '../components/SaveSettingsButton';

const { Text } = Typography;

/** 只有这几个字段影响连通性，保存按钮用它们判断「有没有改动」 */
const XGC_FIELDS = Object.freeze(['xgc_token', 'xgc_base']);

/** 实例状态 → 中文 + 颜色。接口给的英文值不完全统一，这里做归一。
 *  ⚠️ 认不出的状态一律原样显示（灰），**不要**猜成「运行中」——
 *     猜错的代价是用户以为机器开着、其实没开。 */
type TagColor = 'green' | 'blue' | 'grey' | 'red' | 'orange';

export function statusView(raw?: string): { text: string; color: TagColor } {
  const s = String(raw ?? '').toLowerCase();
  if (!s) return { text: '未知', color: 'grey' };
  if (s.includes('booting') || s.includes('starting') || s.includes('creating')) {
    return { text: '启动中', color: 'blue' };
  }
  if (s.includes('running') || s.includes('active')) return { text: '运行中', color: 'green' };
  if (s.includes('shutdown') || s.includes('stopped') || s.includes('off')) {
    return { text: '已关机', color: 'grey' };
  }
  if (s.includes('error') || s.includes('fail')) return { text: '异常', color: 'red' };
  return { text: String(raw), color: 'grey' };
}

/** ⭐ 判断「现在能不能直接打开」——抽出来是为了能单测。
 *
 *  ⚠️ 必须同时满足「运行中」+「有 jupyter_url」才算可打开：
 *     · 只看状态：刚转「运行中」的那几秒 Jupyter 还没起来，点了是白页；
 *     · 只看 url：接口在实例关机时也可能返回上一次的地址，
 *       直接打开会连到一个已经关掉的机器。
 *  两个条件缺一不可 —— 这是「一键打开」最容易出错的地方。 */
export function canOpenNow(inst?: {
  status?: unknown; jupyter_url?: unknown;
} | null): boolean {
  if (!inst) return false;
  return statusView(String(inst.status ?? '')).text === '运行中'
    && !!String(inst.jupyter_url ?? '').trim();
}

/** 选一台「最值得先打开」的实例：优先运行中的，否则第一台。
 *  ⭐ 账号里通常只有一台，但有多台时用户最想要的是「已经开着的」那台 ——
 *     打开它不花钱；而去开一台关着的机器是要计费的。 */
export function pickPrimary<T extends { status?: unknown }>(rows: T[]): T | null {
  if (!rows || rows.length === 0) return null;
  return rows.find((r) => statusView(String(r.status ?? '')).text === '运行中') || rows[0];
}

/** 从实例对象里尽力取一个显示用的名字 */
const instName = (r: api.XgcInstance) =>
  String(r.name ?? r.instance_name ?? r.id ?? '(未命名)');

export function CloudPage() {
  const { settings, setSetting, saveSettings, say } = useApp();

  const [rows, setRows] = useState<api.XgcInstance[]>([]);
  const [balance, setBalance] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState('');
  const [busyId, setBusyId] = useState('');
  /** 上次刷新时间 —— 让用户知道数据是新的还是旧的 */
  const [at, setAt] = useState<Date | null>(null);

  const token = String(settings.xgc_token ?? '');

  /* ── 部署新实例 ──
     ⭐ 只暴露「够用且不易选错」的几个参数。GPU 型号用下拉而不是自由文本：
        接口只认固定的几个字符串，填错就是一句看不懂的英文报错。
     ⚠️ 公共镜像 ID 来自官方文档；用户填自己的镜像 ID 也允许。 */
  const [deployOpen, setDeployOpen] = useState(false);
  const [dGpu, setDGpu] = useState('NVIDIA GeForce RTX 4090');
  const [dCount, setDCount] = useState(1);
  const [dImage, setDImage] = useState('02b564d3-9510-4f80-b56d-409900dab8da');
  const [dName, setDName] = useState('');
  const [dBusy, setDBusy] = useState(false);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setErr('');
    try {
      /* ⚠️ 必须先落盘再拉列表：后端读的是已保存的 token。
         刚粘贴完令牌就点刷新，若不落盘会读到旧（空）值，
         表现为「令牌明明填了却说没填」。 */
      await saveSettings();
      const r = await api.xgcInstances();
      if (!r.ok) {
        setRows([]);
        setErr(r.desc || '拉取实例失败');
        return;
      }
      setRows(r.instances || []);
      setBalance(typeof r.balance === 'number' ? r.balance : null);
      setAt(new Date());
    } catch (e) {
      setErr((e as Error).message || '请求失败');
    } finally {
      setLoading(false);
    }
  }, [saveSettings]);

  const doDeploy = useCallback(async () => {
    setDBusy(true);
    try {
      const r = await api.xgcCall('deploy', '', {
        gpu_model: dGpu,
        gpu_count: Number(dCount) || 1,
        data_center_id: 1,
        image: dImage.trim(),
        image_type: 'public',
        name: dName.trim() || undefined,
      });
      if (!r.ok) {
        say(`部署失败：${r.desc || '未知错误'}`, 'err', 10000);
        return;
      }
      say('部署已提交，实例创建中（约 1~3 分钟）…', 'ok', 7000);
      setDeployOpen(false);
      window.setTimeout(() => void load(true), 3000);
    } catch (e) {
      say(`部署失败：${(e as Error).message}`, 'err', 10000);
    } finally {
      setDBusy(false);
    }
  }, [dGpu, dCount, dImage, dName, load, say]);

  /* 填了令牌才自动拉一次；没填就别打空请求（会得到「令牌为空」的噪声） */
  useEffect(() => {
    if (token.trim()) void load(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /* ⭐⭐ 一键打开：把「开机 → 等就绪 → 打开 Jupyter」串成一个动作。
     为什么值得做：用户来这一页的唯一目的就是「用上那台机器」。
     手工流程要点 3 次、等 1~3 分钟、还得自己判断「运行中」，
     中间任何一步漏掉就会卡住（最常见：以为开了其实还在启动）。
     ⚠️ 会自动**开机**（= 开始计费），所以必须先二次确认。 */
  const [opening, setOpening] = useState('');
  const openInstance = useCallback(async (r: api.XgcInstance) => {
    const id = String(r.id ?? '');
    if (!id) return;
    const st = statusView(String(r.status ?? '')).text;
    const jup0 = String(r.jupyter_url ?? '').trim();

    /* 已就绪且有地址：直接开，不用问（没有额外成本） */
    if (canOpenNow(r)) {
      window.open(jup0, '_blank', 'noopener');
      return;
    }

    Modal.confirm({
      title: `打开云服务器「${instName(r)}」？`,
      content: (
        <div style={{ lineHeight: 1.8 }}>
          {st !== '运行中' && (
            <div>实例当前<b>未运行</b>，需要先开机 —— <b>开机会开始按 GPU 时长计费</b>。</div>
          )}
          <div style={{ marginTop: 8, color: 'var(--semi-color-text-2)', fontSize: 12 }}>
            开机后要等 1~3 分钟才会就绪，我会自动轮询并帮你打开。
          </div>
        </div>
      ),
      okText: '开机并打开',
      cancelText: '取消',
      onOk: async () => {
        setOpening(id);
        try {
          if (st !== '运行中') {
            const b = await api.xgcCall('boot', id);
            if (!b.ok) {
              say(`开机失败：${b.desc || '未知错误'}`, 'err', 10000);
              return;
            }
            say('已提交开机，等待实例就绪（最长 5 分钟）…', 'ok', 6000);
          }
          /* ⭐ 轮询到「运行中 + 有地址」为止。
             6 秒一次 × 50 次 ≈ 5 分钟：实测开机 1~3 分钟，
             留足余量但也不无限等（超时让用户手动刷新，避免页面假死）。 */
          for (let i = 0; i < 50; i += 1) {
            await new Promise((res) => { window.setTimeout(res, 6000); });
            const list = await api.xgcInstances();
            if (!list.ok) continue;
            const cur = (list.instances || []).find((x) => String(x.id ?? '') === id);
            if (!cur) continue;
            const now = statusView(String(cur.status ?? '')).text;
            const jup = String(cur.jupyter_url ?? '').trim();
            if (now === '运行中' && jup) {
              window.open(jup, '_blank', 'noopener');
              say('云服务器已就绪，已在浏览器打开', 'ok', 5000);
              void load(true);
              return;
            }
            if (now === '异常') {
              say('实例状态异常，请到仙宫云后台查看', 'err', 10000);
              return;
            }
          }
          say('等待超时（5 分钟）—— 请点「刷新实例列表」看当前状态', 'err', 10000);
          void load(true);
        } catch (e) {
          say(`打开失败：${(e as Error).message}`, 'err', 10000);
        } finally {
          setOpening('');
        }
      },
    });
  }, [load, say]);

  /** 危险动作统一走这里：先弹确认，确认后才真正调接口 */
  const act = useCallback(async (
    action: api.XgcAction, id: string, label: string, dangerHint?: string,
  ) => {
    const run = async () => {
      setBusyId(id);
      try {
        const r = await api.xgcCall(action, id);
        if (!r.ok) {
          say(`${label}失败：${r.desc || '未知错误'}`, 'err', 9000);
        } else {
          say(`${label}已提交，实例状态刷新中…`, 'ok', 5000);
          /* 开机/关机是异步的，等 2 秒再刷一次，让用户看到状态变了 */
          window.setTimeout(() => void load(true), 2000);
        }
      } catch (e) {
        say(`${label}失败：${(e as Error).message}`, 'err', 9000);
      } finally {
        setBusyId('');
      }
    };

    if (!dangerHint) { await run(); return; }
    Modal.confirm({
      title: `确认${label}？`,
      content: (
        <div style={{ lineHeight: 1.8 }}>
          <div>{dangerHint}</div>
          <div style={{ marginTop: 8, color: 'var(--semi-color-text-2)', fontSize: 12 }}>
            实例：<code className="drama-mono">{id}</code>
          </div>
        </div>
      ),
      okText: `确认${label}`,
      cancelText: '取消',
      okButtonProps: { type: 'danger' },
      onOk: () => void run(),
    });
  }, [load, say]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <SectionCard
        title="云服务器账号"
        hint="仙宫云 · GPU 算力租赁（豆包请到「生图生视频」页切换）"
        actions={
          <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            {balance !== null && (
              <Tag color={balance > 0 ? 'blue' : 'red'}>
                余额 ¥{Number(balance).toFixed(2)}
              </Tag>
            )}
            {token.trim() ? <Tag color="green">已填令牌</Tag> : <Tag color="orange">未配置</Tag>}
          </div>
        }
      >
        <FieldGrid>
          <Field
            label="访问令牌"
            tip={(
              <>
                在仙宫云后台「API / 访问令牌」生成。
                只存本机 <code className="drama-mono">data/settings.json</code>，
                不会写进工作流、也不会回显明文。
              </>
            )}
          >
            <Input
              mode="password"
              prefix={<IconKey />}
              value={token}
              onChange={(v) => setSetting('xgc_token', v)}
              placeholder="粘贴访问令牌"
            />
          </Field>

          <Field
            label="接口地址"
            tip="一般不用改。私有化部署时才需要换成自己的域名。"
          >
            <Input
              value={String(settings.xgc_base ?? '')}
              onChange={(v) => setSetting('xgc_base', v)}
              placeholder="https://api.xiangongyun.com"
            />
          </Field>
        </FieldGrid>

        <div style={{ marginTop: 16, display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <Button
            theme="solid" type="primary" icon={<IconRefresh />}
            loading={loading}
            disabled={!token.trim()}
            onClick={() => void load()}
          >刷新实例列表</Button>
          <Text type="tertiary" size="small">
            {at ? `上次刷新：${at.toLocaleTimeString()}` : '还没拉取过'}
          </Text>
        </div>

        <SaveSettingsButton fields={XGC_FIELDS} hint="云服务器令牌已保存" />
      </SectionCard>

      {err && (
        <Banner
          type="danger"
          title="无法获取实例"
          description={err}
          onClose={() => setErr('')}
        />
      )}

      <SectionCard
        title="我的实例"
        hint={rows.length ? `共 ${rows.length} 台` : undefined}
        actions={
          <Button
            size="small" theme="light" type="primary"
            disabled={!token.trim()}
            onClick={() => setDeployOpen(true)}
          >部署新实例</Button>
        }
      >
        {/* ⭐ 一键打开：只放「第一台运行中」或「第一台实例」的快捷入口。
            多数人账号里只有一台机器，让他先看到这个大按钮，
            而不是在一堆表格行里找。 */}
        {rows.length > 0 && (() => {
          const pick = pickPrimary(rows);
          if (!pick) return null;
          const st = statusView(String(pick.status ?? '')).text;
          return (
            <div style={{
              marginBottom: 14, padding: '12px 14px', borderRadius: 6,
              background: 'var(--semi-color-fill-0)',
              display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap',
            }}>
              <div style={{ flex: 1, minWidth: 180 }}>
                <div style={{ fontWeight: 600 }}>{instName(pick)}</div>
                <div style={{ fontSize: 12, color: 'var(--semi-color-text-2)', marginTop: 2 }}>
                  状态：{st} · {String(pick.gpu_model ?? '—')}
                  {pick.gpu_count ? ` × ${pick.gpu_count}` : ''}
                </div>
              </div>
              <Button
                theme="solid" type="primary" size="large"
                icon={<IconPlay />}
                loading={opening === String(pick.id ?? '')}
                onClick={() => void openInstance(pick)}
              >{st === '运行中' ? '打开云服务器' : '开机并打开'}</Button>
            </div>
          );
        })()}

        <Table
          dataSource={rows}
          rowKey={(r) => String((r as api.XgcInstance).id ?? Math.random())}
          pagination={false}
          size="small"
          empty={
            <div style={{ padding: '16px 4px', lineHeight: 1.9 }}>
              <Text type="tertiary">账号下还没有实例。</Text>
              <div style={{ marginTop: 8, fontSize: 12.5 }}>
                <Text type="tertiary">
                  新建实例前需要先在仙宫云完成<b>实名认证</b>
                  （个人中心 → 实名认证）。未认证时点「部署新实例」会直接失败。
                </Text>
              </div>
              <div style={{ marginTop: 10 }}>
                <Button
                  size="small" theme="light" type="primary"
                  onClick={() => window.open('https://www.xiangongyun.com/', '_blank', 'noopener')}
                >去仙宫云后台</Button>
              </div>
            </div>
          }
          columns={[
            {
              title: '实例',
              dataIndex: 'name',
              render: (_v: unknown, r: api.XgcInstance) => (
                <div style={{ lineHeight: 1.6 }}>
                  <div style={{ fontWeight: 600 }}>{instName(r)}</div>
                  <code className="drama-mono" style={{ fontSize: 11, opacity: 0.7 }}>
                    {String(r.id ?? '')}
                  </code>
                </div>
              ),
            },
            {
              title: '状态',
              dataIndex: 'status',
              width: 100,
              render: (v: unknown) => {
                const s = statusView(String(v ?? ''));
                return <Tag color={s.color}>{s.text}</Tag>;
              },
            },
            {
              title: 'GPU',
              width: 190,
              render: (_v: unknown, r: api.XgcInstance) => (
                <Text size="small">
                  {String(r.gpu_model ?? '—')}
                  {r.gpu_count ? ` × ${r.gpu_count}` : ''}
                </Text>
              ),
            },
            {
              /* ⭐ 「打开云服务器」的落点：实例就绪后，用户真正要做的是
                 **连上去用**（Jupyter / SSH），而不是盯着状态标签。
                 接口在运行中会返回 jupyter_url 与 ssh 域名+端口，
                 这里直接给成可点的入口，省得再回仙宫云后台找一遍。 */
              title: '连接',
              width: 210,
              render: (_v: unknown, r: api.XgcInstance) => {
                const jup = String(r.jupyter_url ?? '').trim();
                const dom = String(r.ssh_domain ?? '').trim();
                const port = String(r.ssh_port ?? '').trim();
                const usr = String(r.ssh_user ?? '').trim();
                const ssh = dom && port ? `${usr || 'root'}@${dom} -p ${port}` : '';
                const ready = statusView(String(r.status ?? '')).text === '运行中';
                if (!ready) {
                  return (
                    <div style={{ display: 'flex', gap: 6 }}>
                      <Button
                        size="small" theme="light" type="primary"
                        icon={<IconPlay />}
                        loading={opening === String(r.id ?? '')}
                        onClick={() => void openInstance(r)}
                      >开机并打开</Button>
                    </div>
                  );
                }
                return (
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    {jup && (
                      <Button
                        size="small" theme="light" type="primary"
                        onClick={() => window.open(jup, '_blank', 'noopener')}
                      >打开</Button>
                    )}
                    {ssh && (
                      <Button
                        size="small" theme="light"
                        onClick={() => {
                          void navigator.clipboard?.writeText(ssh);
                          say('SSH 命令已复制', 'ok', 3000);
                        }}
                      >复制 SSH</Button>
                    )}
                    {!jup && !ssh && (
                      <Text type="tertiary" size="small">无连接信息</Text>
                    )}
                  </div>
                );
              },
            },
            {
              title: '操作',
              width: 300,
              render: (_v: unknown, r: api.XgcInstance) => {
                const id = String(r.id ?? '');
                const busy = busyId === id;
                return (
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    <Button
                      size="small" theme="light" type="primary" icon={<IconPlay />}
                      loading={busy} disabled={!id}
                      onClick={() => void act('boot', id, '开机',
                        '开机会按 GPU 型号 × 时长开始计费，确认要开吗？')}
                    >开机</Button>
                    <Button
                      size="small" theme="light" icon={<IconExit />}
                      loading={busy} disabled={!id}
                      onClick={() => void act('release_gpu', id, '关机并释放 GPU',
                        '关机并释放 GPU，算力费停止；磁盘与数据保留，下次开机需重新分配 GPU。')}
                    >关机</Button>
                    <Button
                      size="small" theme="light" type="danger" icon={<IconDelete />}
                      loading={busy} disabled={!id}
                      onClick={() => void act('shutdown_destroy', id, '销毁',
                        '销毁实例会把磁盘数据一并删除，且不可恢复。确认继续吗？')}
                    >销毁</Button>
                  </div>
                );
              },
            },
          ]}
        />
      </SectionCard>

      <SectionCard title="怎么用" hint="三条最容易踩的坑">
        <Text type="tertiary" size="small" style={{ lineHeight: 2 }}>
          · <b>「关机」不等于停止计费</b>：关机但保留 GPU 时，GPU 仍可能继续计费。
          想真正停算力费，用<b>「关机并释放 GPU」</b>。<br />
          · <b>开机后要等状态变成「运行中」</b>才算就绪，通常 1~3 分钟；
          启动中就去连 ComfyUI 会连不上。<br />
          · <b>令牌等同于账号权限</b>：能开机关机、能花钱。不要截图外发，
          泄露了立刻去后台吊销重发。
        </Text>
      </SectionCard>

      {/* ⭐ 部署弹窗：把「部署」做成显式确认，而不是点了就下单。
          GPU 型号只给官方支持的几种；镜像默认给一个能跑 ComfyUI 的
          Miniconda + CUDA 12.8 公共镜像，用户也可以换自己的镜像 ID。 */}
      <Modal
        title="部署新实例"
        visible={deployOpen}
        onCancel={() => setDeployOpen(false)}
        onOk={() => void doDeploy()}
        okText="确认部署（开始计费）"
        cancelText="取消"
        okButtonProps={{ type: 'danger', loading: dBusy }}
        confirmLoading={dBusy}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <Banner
            type="warning"
            closeIcon={null}
            description="部署成功即开始按 GPU 型号 × 时长计费。用完记得「关机并释放 GPU」。"
          />
          <Field label="GPU 型号">
            <Select
              style={{ width: '100%' }}
              value={dGpu}
              onChange={(v) => setDGpu(String(v))}
              optionList={[
                { value: 'NVIDIA GeForce RTX 4090', label: 'RTX 4090（24G）' },
                { value: 'NVIDIA GeForce RTX 4090 D', label: 'RTX 4090 D（24G）' },
                { value: 'NVIDIA GeForce RTX 4090 D 48G', label: 'RTX 4090 D 48G' },
              ]}
            />
          </Field>
          <Field label="GPU 数量" tip="0 表示只租 CPU（跑不动出图，一般不用）">
            <InputNumber
              style={{ width: '100%' }} min={0} max={8}
              value={dCount} onChange={(v) => setDCount(Number(v) || 0)}
            />
          </Field>
          <Field
            label="镜像 ID"
            tip="默认是官方 Miniconda3 + CUDA 12.8（可自己装 ComfyUI）。也可以填你在仙宫云存的私有镜像 ID。"
          >
            <Input value={dImage} onChange={setDImage} />
          </Field>
          <Field label="实例名" tip="留空则由平台自动命名">
            <Input value={dName} onChange={setDName} placeholder="例如：漫剧出图机" />
          </Field>
        </div>
      </Modal>
    </div>
  );
}
