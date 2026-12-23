/* ══════════════════════════════════════════════════════════════════
   版本回退弹窗 —— 定妆照 / 无人场景图的历史版本（_vN）挑一版退回。
   · 数据全部来自 /api/ref/list（文件名 + 预览 URL），不新增轮询
   · 回退 = POST /api/refs/rollback：旧定稿先归档为新 _vN，可再退回
   · 后端回退后自动重绑分镜台（overwrite）
   ══════════════════════════════════════════════════════════════════ */
import { useMemo, useState } from 'react';
import { Button, Modal, Tag, Typography } from '@douyinfe/semi-ui';
import * as api from '../api';
import { useApp } from '../store/AppContext';
import type { RefLibrary } from '../api/types';

const { Text } = Typography;

type Kind = 'character' | 'scene';

interface AssetVersions {
  name: string;
  final?: string;
  versions: { file: string; n: number }[];
}

function groupAssets(files: string[] | undefined): AssetVersions[] {
  const map = new Map<string, AssetVersions>();
  for (const f of files || []) {
    const stem = String(f).replace(/\.(png|jpe?g|webp|bmp)$/i, '');
    const m = /^(.*?)_v(\d+)$/.exec(stem);
    const name = m ? m[1] : stem;
    const n = m ? Number(m[2]) : 0;
    let e = map.get(name);
    if (!e) {
      e = { name, versions: [] };
      map.set(name, e);
    }
    if (m) e.versions.push({ file: String(f), n });
    else e.final = String(f);
  }
  const out = Array.from(map.values());
  out.forEach((e) => e.versions.sort((a, b) => b.n - a.n));
  return out;
}

function AssetBlock({ kind, lib, onPick, onRegen, regenBusy, onDelete, delBusy }: {
  kind: Kind;
  lib: RefLibrary | null;
  onPick: (kind: Kind, name: string, version: string, file: string) => void;
  onRegen: (kind: Kind, name: string) => void;
  regenBusy: string | null;
  onDelete: (kind: Kind, name: string, version: string) => void;
  delBusy: string | null;
}) {
  const assets = useMemo(() => groupAssets(lib?.[kind]), [lib, kind]);
  const urls = kind === 'character' ? lib?.character_urls : lib?.scene_urls;
  if (!assets.length) {
    return <Text type="tertiary" size="small">（暂无资产）</Text>;
  }
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {assets.map((a) => {
        const busy = regenBusy === `${kind}/${a.name}`;
        return (
        <div key={a.name}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
            <Text strong>{a.name}</Text>
            <Tag size="small" color="grey">{a.versions.length + (a.final ? 1 : 0)} 版</Tag>
            <span style={{ flex: 1 }} />
            <Button
              size="small"
              theme="borderless"
              loading={busy}
              disabled={!!regenBusy && !busy}
              onClick={() => onRegen(kind, a.name)}
              title="只重新生成这一张（旧图自动存为新版本）"
            >
              重新生成
            </Button>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {[a.final ? { file: a.final, n: 0 } : null, ...a.versions]
              .filter(Boolean)
              .map((v) => {
                const file = v!.file;
                const url = urls?.[file] || '';
                const isFinal = v!.n === 0;
                return (
                  <button
                    key={file}
                    type="button"
                    onClick={() => onPick(kind, a.name, isFinal ? '' : `_v${v!.n}`, file)}
                    style={{
                      position: 'relative', width: 92, height: 132, borderRadius: 8,
                      border: isFinal ? '2px solid var(--semi-color-success)'
                        : '1px solid var(--semi-color-border)',
                      padding: 0, overflow: 'hidden', cursor: 'pointer', background: '#0000',
                    }}
                    title={isFinal ? '当前定稿' : `回退到 ${file}`}
                  >
                    {url ? (
                      <img
                        src={url}
                        alt={file}
                        style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
                      />
                    ) : (
                      <span style={{
                        display: 'flex', alignItems: 'center', justifyContent: 'center',
                        height: '100%', fontSize: 11, color: 'var(--semi-color-text-2)',
                      }}>{file}</span>
                    )}
                    <span
                      role="button"
                      tabIndex={0}
                      title="删除这一版（不可恢复）"
                      onClick={(e) => {
                        e.stopPropagation();
                        onDelete(kind, a.name, isFinal ? '' : `_v${v!.n}`);
                      }}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault(); e.stopPropagation();
                          onDelete(kind, a.name, isFinal ? '' : `_v${v!.n}`);
                        }
                      }}
                      style={{
                        position: 'absolute', right: 2, top: 2, width: 18, height: 18,
                        borderRadius: '50%', background: 'rgba(0,0,0,0.6)', color: '#fff',
                        fontSize: 12, lineHeight: '18px', textAlign: 'center',
                        cursor: delBusy ? 'wait' : 'pointer', userSelect: 'none',
                      }}
                    >×</span>
                    <span style={{
                      position: 'absolute', left: 0, right: 0, bottom: 0,
                      background: 'rgba(0,0,0,0.55)', color: '#fff', fontSize: 11,
                      padding: '2px 4px', textAlign: 'center',
                    }}>{isFinal ? '当前定稿' : `v${v!.n}`}</span>
                  </button>
                );
              })}
          </div>
        </div>
        );
      })}
    </div>
  );
}

export function RefRollbackModal({ visible, onClose }: {
  visible: boolean;
  onClose: () => void;
}) {
  const { refLib, reloadRefLib, say } = useApp();
  const [regenBusy, setRegenBusy] = useState<string | null>(null);
  const [delBusy, setDelBusy] = useState<string | null>(null);

  /** 单资产重新生成：只出这一张（旧图自动归档为新版本，可在本弹窗切换） */
  const regenAsset = async (kind: Kind, name: string) => {
    setRegenBusy(`${kind}/${name}`);
    try {
      const r = kind === 'character'
        ? await api.generateCharacterSheets({ names: [name], overwrite: true })
        : await api.generateSceneSheets({ names: [name], overwrite: true });
      if (!r.ok) {
        say('重新生成失败：' + (r.error || '未知错误'), 'err', 9000);
        return;
      }
      const errs = (r.errors || []).filter((e) => e && e.error);
      if (errs.length) {
        say(`重新生成失败：${errs[0].name || name} ${errs[0].error}`, 'err', 9000);
        return;
      }
      say(`${name} 已重新生成（旧图已存为新版本，可在本弹窗切换）`, 'ok', 7000);
      try { await reloadRefLib(); } catch { /* */ }
    } catch (e) {
      say('重新生成失败：' + ((e as Error).message || '未知错误'), 'err', 9000);
    } finally {
      setRegenBusy(null);
    }
  };

  /** 删除某个版本（不可恢复）；删当前定稿时最近旧版自动顶上 */
  const deleteAsset = (kind: Kind, name: string, version: string) => {
    if (delBusy) return;
    const isFinal = !version;
    Modal.confirm({
      title: isFinal ? `删除 ${name} 当前定稿？` : `删除 ${name} 的 ${version} 版？`,
      width: 470,
      okText: '删除',
      okType: 'danger',
      cancelText: '取消',
      content: isFinal
        ? '删除后该资产暂无定稿，分镜台里引用它的镜头需重新选一版。此操作不可恢复。'
        : '这一版将从磁盘删除，不再出现在选择器和版本列表里。此操作不可恢复。',
      onOk: async () => {
        setDelBusy(`${kind}/${name}${version}`);
        try {
          const r = await api.refsDelete({ kind, name, version });
          if (!r.ok) {
            say('删除失败：' + (r.error || '未知错误'), 'err', 8000);
            return;
          }
          say(r.desc || '已删除', 'ok', 6000);
          try { await reloadRefLib(); } catch { /* */ }
        } catch (e) {
          say('删除失败：' + ((e as Error).message || '未知错误'), 'err', 8000);
        } finally {
          setDelBusy(null);
        }
      },
    });
  };

  const pick = (kind: Kind, name: string, version: string, file: string) => {
    if (!version) {
      say('这一版已是当前定稿，无需回退', 'info', 3000);
      return;
    }
    Modal.confirm({
      title: `回退 ${name} → ${file}？`,
      width: 460,
      okText: '回退',
      cancelText: '取消',
      content: '分镜台绑定会立即切到这一版；回退前的定稿会自动存为新版本，随时可以再切回来。',
      onOk: async () => {
        try {
          const r = await api.refsRollback({ kind, name, version });
          if (!r.ok) {
            say('回退失败：' + (r.error || '未知错误'), 'err', 6000);
            return;
          }
          say(r.desc || '已回退', 'ok', 6000);
          try { await reloadRefLib(); } catch { /* 列表刷新失败不阻断 */ }
        } catch (e) {
          say('回退失败：' + ((e as Error).message || '未知错误'), 'err', 8000);
        }
      },
    });
  };

  return (
    <Modal
      title="版本回退（定妆照 / 场景图）"
      visible={visible}
      onCancel={onClose}
      footer={null}
      width={860}
      centered
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 16, maxHeight: '62vh', overflow: 'auto', paddingRight: 4 }}>
        <Text type="tertiary" size="small">
          点某一张图即回退到该版本；「当前定稿」带绿框。回退不会丢版本——退之前的定稿会自动存为最新一版。
        </Text>
        <div>
          <Text strong style={{ display: 'block', marginBottom: 8 }}>角色定妆照</Text>
          <AssetBlock kind="character" lib={refLib} onPick={pick} onRegen={regenAsset}
            regenBusy={regenBusy} onDelete={deleteAsset} delBusy={delBusy} />
        </div>
        <div>
          <Text strong style={{ display: 'block', marginBottom: 8 }}>无人场景图</Text>
          <AssetBlock kind="scene" lib={refLib} onPick={pick} onRegen={regenAsset}
            regenBusy={regenBusy} onDelete={deleteAsset} delBusy={delBusy} />
        </div>
      </div>
    </Modal>
  );
}
