/* ══════════════════════════════════════════════════════════════════
   版本回退弹窗 —— 定妆照 / 无人场景图的历史版本（_vN）挑一版退回。
   · 数据全部来自 /api/ref/list（文件名 + 预览 URL），不新增轮询
   · 回退 = POST /api/refs/rollback：旧定稿先归档为新 _vN，可再退回
   · 后端回退后自动重绑分镜台（overwrite）
   ══════════════════════════════════════════════════════════════════ */
import { useMemo } from 'react';
import { Modal, Tag, Typography } from '@douyinfe/semi-ui';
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

function AssetBlock({ kind, lib, onPick }: {
  kind: Kind;
  lib: RefLibrary | null;
  onPick: (kind: Kind, name: string, version: string, file: string) => void;
}) {
  const assets = useMemo(() => groupAssets(lib?.[kind]), [lib, kind]);
  const urls = kind === 'character' ? lib?.character_urls : lib?.scene_urls;
  if (!assets.length) {
    return <Text type="tertiary" size="small">（暂无资产）</Text>;
  }
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {assets.map((a) => (
        <div key={a.name}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
            <Text strong>{a.name}</Text>
            <Tag size="small" color="grey">{a.versions.length + (a.final ? 1 : 0)} 版</Tag>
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
      ))}
    </div>
  );
}

export function RefRollbackModal({ visible, onClose }: {
  visible: boolean;
  onClose: () => void;
}) {
  const { refLib, reloadRefLib, say } = useApp();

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
          <AssetBlock kind="character" lib={refLib} onPick={pick} />
        </div>
        <div>
          <Text strong style={{ display: 'block', marginBottom: 8 }}>无人场景图</Text>
          <AssetBlock kind="scene" lib={refLib} onPick={pick} />
        </div>
      </div>
    </Modal>
  );
}
