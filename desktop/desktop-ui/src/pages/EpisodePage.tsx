/* ══════════════════════════════════════════════════════════════════
   当前剧集
   · 剧集信息卡（目录 / 分镜表 / 镜头数）
   · 产物状态（每镜的画面 / 片段 / 配音覆盖情况）
   · 产物浏览器（打开 / 预览）
   · 日志入口
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useMemo, useState } from 'react';
import {
  Button, Card, Descriptions, Progress, Tag, Typography,
} from '@douyinfe/semi-ui';
import { IconFolderOpen, IconFile, IconRefresh, IconTerminal } from '@douyinfe/semi-icons';
import * as api from '../api';
import { useApp } from '../store/AppContext';
import { SectionCard, Text as T } from '../components/Field';

const { Text } = Typography;

export function EpisodePage({ onOpenLog }: { onOpenLog: () => void }) {
  const { boot, shots, episodeDir, say, reloadShots, reloadRefLib, refreshBoot } = useApp();
  const [binding, setBinding] = useState(false);

  const handleAutobind = useCallback(async () => {
    setBinding(true);
    try {
      const r = await api.refsAutobind({});
      if (!r.ok) {
        say(r.error || '自动绑定失败', 'err', 10000);
        return;
      }
      const b = r.bind || {};
      const g = r.gate || {};
      const pct = (x?: number) => (typeof x === 'number' ? `${Math.round(x * 100)}%` : '?');
      let msg = `自动绑定：定妆 ${b.bound_char ?? 0}/${b.shots ?? 0}（${pct(b.char_ratio)}）｜场景 ${b.bound_scene ?? 0}/${b.shots ?? 0}（${pct(b.scene_ratio)}）`;
      if (g.ok === false) msg += `；门闸：${g.error || '未通过'}`;
      else if (g.ok) msg += '；门闸通过';
      say(msg, g.ok === false ? 'warn' : 'ok', 10000);
      try { await reloadShots({ silent: true, force: true }); } catch { /* ignore */ }
      try { await reloadRefLib(); } catch { /* ignore */ }
    } catch (e) {
      say('自动绑定失败：' + ((e as Error).message || '未知错误'), 'err', 10000);
    } finally {
      setBinding(false);
    }
  }, [say, reloadShots, reloadRefLib]);

  const stats = useMemo(() => {
    const total = shots.length;
    let img = 0, vid = 0, voice = 0, failed = 0;
    shots.forEach((s) => {
      const a = s.artifact || ({} as typeof s.artifact);
      if (a.has_image) img++;
      if (a.has_video) vid++;
      if (a.has_voice) voice++;
      if (s.status === 'failed') failed++;
    });
    return { total, img, vid, voice, failed };
  }, [shots]);

  const openPath = async (p: string) => {
    try { await api.openPath(p); }
    catch (e) { say('打开失败：' + (e as Error).message, 'err'); }
  };

  const refreshAll = async () => {
    await Promise.all([reloadShots({ silent: true, force: true }), reloadRefLib(), refreshBoot()]);
    say('已刷新剧集信息', 'ok', 2500);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <SectionCard
        title="剧集信息"
        hint={String(boot?.settings?.drama_name ?? '')}
        actions={(
          <div style={{ display: 'flex', gap: 8 }}>
            <Button size="small" icon={<IconRefresh />} onClick={() => void refreshAll()}>刷新</Button>
            <Button size="small" icon={<IconFolderOpen />}
              onClick={() => void openPath(episodeDir)} disabled={!episodeDir}
            >打开剧集目录</Button>
            <Button size="small" icon={<IconFile />}
              onClick={() => void openPath(`${episodeDir}/分镜表.csv`)} disabled={!episodeDir}
            >打开分镜表</Button>
            <Button size="small" icon={<IconTerminal />} onClick={onOpenLog}>进度 / 日志</Button>
          </div>
        )}
      >
        <Descriptions
          row
          size="small"
          data={[
            { key: '剧名', value: String(boot?.settings?.drama_name ?? '—') },
            { key: '题材', value: String(boot?.settings?.genre ?? '—') },
            { key: '平台', value: String(boot?.settings?.platform ?? '—') },
            { key: '画风', value: String(boot?.settings?.style_preset ?? '—') },
            {
              key: '剧集目录',
              value: <code className="drama-mono">{episodeDir || '—'}</code>,
              span: 2,
            },
            {
              key: '分镜表',
              value: <code className="drama-mono">{episodeDir ? `${episodeDir}/分镜表.csv` : '—'}</code>,
              span: 2,
            },
          ]}
        />
      </SectionCard>

      <SectionCard title="产物状态" hint="按镜统计 —— 一眼看出缺什么">
        <div style={{
          display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
          gap: 14,
        }}>
          <StatBar label="画面" done={stats.img} total={stats.total} color="blue" />
          <StatBar label="视频片段" done={stats.vid} total={stats.total} color="violet" />
          <StatBar label="配音" done={stats.voice} total={stats.total} color="green" />
        </div>
        {stats.failed > 0 && (
          <div style={{ marginTop: 12 }}>
            <Tag color="red">{stats.failed} 镜标记为失败</Tag>
          </div>
        )}
        {stats.total === 0 && (
          <div className="drama-empty" style={{ padding: '20px 0' }}>
            还没有分镜。先在「剧本」页执行「剧本 → 分镜表」。
          </div>
        )}
      </SectionCard>

      <SectionCard title="逐镜产物" hint="点缩略图打开原图">
        {shots.length === 0 ? (
          <div className="drama-empty">暂无分镜</div>
        ) : (
          <div style={{
            display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(120px, 1fr))',
            gap: 10,
          }}>
            {shots.map((s, i) => {
              const a = s.artifact || ({} as typeof s.artifact);
              const img = a.image
                ? api.artifactUrl(a.image)
                : null;
              return (
                <Card
                  key={s.sid || i}
                  bodyStyle={{ padding: 0 }}
                  style={{ overflow: 'hidden' }}
                >
                  <div
                    style={{
                      aspectRatio: '9 / 16',
                      background: 'var(--semi-color-fill-0)',
                      display: 'flex', alignItems: 'center', justifyContent: 'center',
                      cursor: img ? 'pointer' : 'default',
                    }}
                    onClick={() => { if (a.image) void openPath(a.image); }}
                  >
                    {img
                      ? <img src={img} alt={`镜 ${i + 1}`} loading="lazy"
                        style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                      : <Text type="tertiary" size="small">无画面</Text>}
                  </div>
                  <div style={{
                    padding: '5px 8px', display: 'flex', alignItems: 'center',
                    gap: 4, flexWrap: 'wrap',
                    borderTop: '1px solid var(--semi-color-border)',
                  }}>
                    <T>镜 {i + 1}</T>
                    {a.has_video && <Tag size="small" color="violet">片</Tag>}
                    {a.has_voice && <Tag size="small" color="green">配</Tag>}
                  </div>
                </Card>
              );
            })}
          </div>
        )}
      </SectionCard>

      <SectionCard
        title="参考素材库"
        hint="本剧集 refs/ 下已上传的素材；可一键挂到分镜 meta"
        actions={(
          <Button
            size="small"
            theme="solid"
            type="secondary"
            loading={binding}
            onClick={() => void handleAutobind()}
          >
            一键自动绑定
          </Button>
        )}
      >
        <RefLibSummary />
      </SectionCard>
    </div>
  );
}

function StatBar({ label, done, total, color }: {
  label: string; done: number; total: number;
  color: 'blue' | 'green' | 'violet';
}) {
  const pct = total > 0 ? Math.round((done / total) * 100) : 0;
  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
        <Text size="small" strong>{label}</Text>
        <Tag size="small" color={color}>{done} / {total}</Tag>
      </div>
      <Progress percent={pct} showInfo={false} size="small" />
    </div>
  );
}

function RefLibSummary() {
  const { refLib } = useApp();
  if (!refLib) {
    return <Text type="tertiary" size="small">读不到素材库（通常是后端未启动）。</Text>;
  }
  const rows: [string, string[]][] = [
    ['定妆照', refLib.character || []],
    ['场景图', refLib.scene || []],
    ['参考视频', refLib.video || []],
    ['已生成片段', (refLib.clips || []).map((c) => c.name)],
  ];
  return (
    <div>
      {rows.map(([label, list]) => (
        <div key={label} style={{ display: 'flex', gap: 8, marginBottom: 8, alignItems: 'flex-start' }}>
          <Text type="tertiary" size="small" style={{ flex: '0 0 auto', minWidth: 76 }}>{label}</Text>
          <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
            {list.length
              ? list.map((n) => <Tag key={n} size="small">{n}</Tag>)
              : <Text type="tertiary" size="small">（无）</Text>}
          </div>
        </div>
      ))}
      <div className="drama-mono" style={{ marginTop: 4 }}>{refLib.dir}</div>
    </div>
  );
}
