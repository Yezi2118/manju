/* ══════════════════════════════════════════════════════════════════
   输出设定
   · 输出根目录 / 成片尺寸
   · 「全流程时复用已有分镜表」开关
   · 配音后端 / 音色 / TTS 云端接口已拆到「配音制作」页
   ══════════════════════════════════════════════════════════════════ */
import { useMemo, useState } from 'react';
import { Button, Input, Select, Switch, Tag, Typography } from '@douyinfe/semi-ui';
import { IconFolderOpen, IconFile } from '@douyinfe/semi-icons';
import * as api from '../api';
import { useApp } from '../store/AppContext';
import { SIZE_OPTIONS } from '../store/fields';
import { Field, FieldGrid, KV, SectionCard } from '../components/Field';
import { requestPage } from '../layout/pages';
import { dispatchOpenSettings } from '../hotkeys';

const { Text } = Typography;

export function OutputPage() {
  const { boot, settings, setSetting, say, episodeDir } = useApp();
  const P = boot?.presets;
  const [pickingRoot, setPickingRoot] = useState(false);
  const [exporting, setExporting] = useState(false);

  /** 根目录变更后立刻预览剧集目录，不等 bootstrap 刷新。 */
  const liveEpisodeDir = useMemo(() => {
    const root = String(settings.root ?? '').replace(/\\/g, '/').replace(/\/+$/, '');
    const name = String(settings.drama_name ?? '').trim();
    if (root && name) return `${root}/${name}`;
    return episodeDir;
  }, [settings.root, settings.drama_name, episodeDir]);

  const sizeOptions = useMemo(() => {
    const fromBoot = (P?.sizes || []).filter(Boolean);
    const merged = [...fromBoot];
    const seen = new Set(fromBoot);
    for (const s of SIZE_OPTIONS) {
      if (!seen.has(s)) { merged.push(s); seen.add(s); }
    }
    const cur = String(settings.size ?? '').trim();
    if (cur && !seen.has(cur)) merged.unshift(cur);
    return merged.map((g) => ({ label: g, value: g }));
  }, [P?.sizes, settings.size]);

  const openDir = async () => {
    try { await api.openPath(liveEpisodeDir); }
    catch (e) { say('打开失败：' + (e as Error).message, 'err'); }
  };
  const openCsv = async () => {
    try { await api.openPath(`${liveEpisodeDir}/分镜表.csv`); }
    catch (e) { say('打开失败：' + (e as Error).message, 'err'); }
  };
  const browseRoot = async () => {
    setPickingRoot(true);
    try {
      const r = await api.pickDir(String(settings.root ?? ''));
      const path = String(r.path || '').trim();
      if (path) setSetting('root', path);
    } catch (e) {
      say('选择目录失败：' + (e as Error).message, 'err');
    } finally {
      setPickingRoot(false);
    }
  };

  const exportPack = async () => {
    setExporting(true);
    try {
      const r = await api.exportEpisodePack({});
      say(`已导出素材包：${r.name || r.path}（图 ${r.images || 0} / 视频 ${r.videos || 0}）`, 'ok', 8000);
      try { await api.openPath(String(r.path || '').replace(/[/\\][^/\\]+$/, '') || liveEpisodeDir); } catch { /* */ }
    } catch (e) {
      say('导出失败：' + (e as Error).message, 'err');
    } finally {
      setExporting(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <SectionCard
        title="输出"
        hint="产物落在 <根目录>/<剧名>/ 下"
        actions={(
          <div style={{ display: 'flex', gap: 8 }}>
            <Button size="small" icon={<IconFolderOpen />} onClick={() => void openDir()}
              disabled={!liveEpisodeDir}>打开剧集目录</Button>
            <Button size="small" icon={<IconFile />} onClick={() => void openCsv()}
              disabled={!liveEpisodeDir}>打开分镜表</Button>
            <Button size="small" loading={exporting} disabled={!liveEpisodeDir}
              onClick={() => void exportPack()}
              title="对标剪映衔接：按 S001 镜号打包图片/视频/提示词/资产">导出成片素材包</Button>
          </div>
        )}
      >
        <FieldGrid>
          <Field
            label="输出根目录"
            tip={<>产物落在 <code className="drama-mono">{liveEpisodeDir || '—'}</code> 下</>}
          >
            <div style={{ display: 'flex', gap: 8 }}>
              <Input
                value={String(settings.root ?? '')}
                onChange={(v) => setSetting('root', v)}
                placeholder="E:/ComfyUI-aki/ComfyUI-aki-v3.2/ComfyUI/output/漫剧"
                style={{ flex: 1 }}
              />
              <Button
                icon={<IconFolderOpen />}
                onClick={() => void browseRoot()}
                loading={pickingRoot}
                style={{ flex: '0 0 auto' }}
              >
                浏览
              </Button>
            </div>
          </Field>
          <Field label="成片尺寸" tip="写入合成节点；竖屏漫剧通常 1080x1920">
            <Select
              value={String(settings.size ?? '') || undefined}
              onChange={(v) => setSetting('size', v)}
              style={{ width: '100%' }}
              placeholder="选择尺寸"
              optionList={sizeOptions}
              filter
            />
          </Field>
        </FieldGrid>

        <div style={{ marginTop: 14 }}>
          <div style={{
            display: 'flex', alignItems: 'center', gap: 10, padding: '8px 0',
          }}>
            <Switch
              checked={!!settings.reuse_csv}
              onChange={(v) => setSetting('reuse_csv', v)}
            />
            <div style={{ lineHeight: 1.6 }}>
              <div style={{ fontWeight: 600, fontSize: 12.5 }}>全流程时复用已有分镜表</div>
              <Text type="tertiary" size="small">
                已有 分镜表.csv 就跳过「区一」，省一次文本模型调用
                {settings.reuse_csv ? '' : '　⚠ 关闭后全流程会重跑区一，**会覆盖手改的分镜表**（旧表会自动备份）'}
              </Text>
            </div>
          </div>
        </div>

        <div style={{ marginTop: 12 }}>
          <KV k="剧集目录"><code className="drama-mono">{liveEpisodeDir || '—'}</code></KV>
          <KV k="分镜表"><code className="drama-mono">{liveEpisodeDir ? `${liveEpisodeDir}/分镜表.csv` : '—'}</code></KV>
          <KV k="已有镜头">
            {boot?.episode?.shots
              ? <Tag color="green" size="small">{boot.episode.shots} 镜</Tag>
              : <Text type="tertiary" size="small">还没有分镜表</Text>}
          </KV>
        </div>
      </SectionCard>

      <SectionCard title="相关入口" hint="配音已独立成页">
        <Text type="tertiary" size="small" style={{ lineHeight: 1.9, display: 'block' }}>
          · 配音后端、音色、云端 TTS（tts_api_*）请到「配音制作」页设置。<br />
          · 成片每镜时长 = 该镜配音音频长度；想压总时长请压台词字数。<br />
          · 生成与合成彻底解耦 —— 点「合成成片」只拼接现有产物，不会重新生成任何画面。
        </Text>
        <div style={{ marginTop: 10, display: 'flex', gap: 8 }}>
          <Button size="small" onClick={() => requestPage('voice')}>去配音制作</Button>
          <Button size="small" type="tertiary" onClick={() => dispatchOpenSettings({ tab: 'episode' })}>去当前剧集</Button>
        </div>
      </SectionCard>
    </div>
  );
}
