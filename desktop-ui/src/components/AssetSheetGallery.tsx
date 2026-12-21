/* 定妆照 / 无人场景图缩略图 + 灯箱预览（剧本与设定资产库） */
import { useEffect, useMemo, useState, type CSSProperties } from 'react';
import { Modal, Typography } from '@douyinfe/semi-ui';
import * as api from '../api';
import { useApp } from '../store/AppContext';

const { Text } = Typography;

export type AssetSheetKind = 'character' | 'scene';

function stemName(file: string): string {
  const base = file.split(/[\\/]/).pop() || file;
  return base.replace(/\.(png|jpe?g|webp|gif)$/i, '');
}

function withCacheBust(url: string, v?: number): string {
  if (!url || !v) return url;
  return url.includes('?') ? `${url}&v=${v}` : `${url}?v=${v}`;
}

/** 把剧集绝对路径与文件名收成 /api/artifact URL；优先用后端给的 url。 */
export function buildSheetPreviewUrl(opts: {
  episodeDir?: string | null;
  kind: AssetSheetKind;
  file: string;
  mtime?: number;
  serverUrl?: string | null;
}): string {
  const file = String(opts.file || '').trim();
  if (!file) return '';
  if (opts.serverUrl) return withCacheBust(opts.serverUrl, opts.mtime);
  const dir = String(opts.episodeDir || '').replace(/\\/g, '/').replace(/\/+$/, '');
  if (!dir) return '';
  const base = api.artifactUrl(api.joinPath(dir, 'refs', opts.kind, file));
  return withCacheBust(base, opts.mtime);
}

function ThumbImg({ src, alt, className, style }: {
  src: string; alt: string; className?: string; style?: CSSProperties;
}) {
  const [cur, setCur] = useState(src);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setCur(src);
    setFailed(false);
  }, [src]);

  if (failed || !cur) {
    return <span className="drama-asset-thumb-missing">无法加载</span>;
  }

  return (
    <img
      src={cur}
      alt={alt}
      className={className}
      style={style}
      onError={() => {
        try {
          const u = new URL(cur, window.location.origin);
          const p = u.searchParams.get('path') || '';
          const norm = p.replace(/\\/g, '/');
          if (p && norm !== p) {
            u.searchParams.set('path', norm);
            setCur(u.pathname + u.search);
            return;
          }
        } catch { /* */ }
        setFailed(true);
      }}
    />
  );
}

export function AssetSheetGallery({
  kind,
  files,
  emptyHint,
}: {
  kind: AssetSheetKind;
  files: string[];
  emptyHint?: string;
}) {
  const { episodeDir, refLib } = useApp();
  const [preview, setPreview] = useState<{ src: string; title: string } | null>(null);

  const dir = String(refLib?.episode_dir || episodeDir || '').replace(/\\/g, '/');
  const mtimes = useMemo(() => {
    if (!refLib) return null;
    return kind === 'character'
      ? (refLib.character_mtimes || null)
      : (refLib.scene_mtimes || null);
  }, [refLib, kind]);
  const serverUrls = useMemo(() => {
    if (!refLib) return null;
    return kind === 'character'
      ? (refLib.character_urls || null)
      : (refLib.scene_urls || null);
  }, [refLib, kind]);

  const items = useMemo(
    () => (files || []).filter(Boolean).map((f) => ({
      file: f,
      title: stemName(f),
      src: buildSheetPreviewUrl({
        episodeDir: dir,
        kind,
        file: f,
        mtime: mtimes ? mtimes[f] : undefined,
        serverUrl: serverUrls ? serverUrls[f] : undefined,
      }),
    })).filter((x) => x.src),
    [files, dir, kind, mtimes, serverUrls],
  );

  if (!items.length) {
    return (
      <div className="drama-asset-gallery-empty" role="status">
        {emptyHint || (kind === 'character'
          ? '还没有定妆照。提取角色后点「生成定妆照」，或等一键资产跑完。'
          : '还没有无人场景图。提取场景后点「生成场景图」，或等一键资产跑完。')}
      </div>
    );
  }

  return (
    <>
      <div className="drama-asset-gallery" role="list" aria-label={kind === 'character' ? '定妆照预览' : '场景图预览'}>
        {items.map((it) => (
          <button
            key={it.file}
            type="button"
            className="drama-asset-thumb"
            role="listitem"
            title={`预览 ${it.title}`}
            onClick={() => setPreview({ src: it.src, title: it.title })}
          >
            <ThumbImg src={it.src} alt={it.title} />
            <span>{it.title}</span>
          </button>
        ))}
      </div>
      <Modal
        title={preview ? `预览 · ${preview.title}` : '预览'}
        visible={!!preview}
        onCancel={() => setPreview(null)}
        footer={null}
        width={720}
        centered
        zIndex={1200}
        getPopupContainer={() => document.body}
        className="drama-asset-lightbox"
      >
        {preview ? (
          <div style={{ textAlign: 'center' }}>
            <ThumbImg
              src={preview.src}
              alt={preview.title}
              className="drama-asset-lightbox-img"
              style={{ maxWidth: '100%', maxHeight: '70vh', objectFit: 'contain' }}
            />
            <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 8 }}>
              {preview.title}
            </Text>
          </div>
        ) : null}
      </Modal>
    </>
  );
}
