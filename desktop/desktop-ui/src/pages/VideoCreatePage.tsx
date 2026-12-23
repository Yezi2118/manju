/* ══════════════════════════════════════════════════════════════════
   视频创作 — 「我的项目」落地页（创客式多卡）
   - 继续创作 → 当前项目直接进分镜工作台（不重导剧本、不重跑步骤）
   - 开始原创 → 「开始原创」弹窗（字幕/项目名/路径）→ 创建后进分镜工作台
   - 反推二创 → 「反推二创」弹窗（mp4/字幕来源/模式）；校验后诚实 stub，无伪造反推后端
   不做剪映 / Discord 等空后端。
   ══════════════════════════════════════════════════════════════════ */
import { useState } from 'react';
import { Button } from '@douyinfe/semi-ui';
import { CreateOriginalModal } from '../components/CreateOriginalModal';
import { ReverseRemixModal } from '../components/ReverseRemixModal';
import { RefRollbackModal } from '../components/RefRollbackModal';
import { useApp } from '../store/AppContext';
import { requestPage } from '../layout/pages';

export function VideoCreatePage() {
  const [origOpen, setOrigOpen] = useState(false);
  const [remixOpen, setRemixOpen] = useState(false);
  const [rollbackOpen, setRollbackOpen] = useState(false);
  const { settings, shots, refLib } = useApp();

  const dramaName = String(settings?.drama_name ?? '').trim();
  const shotCount = (shots || []).length;
  // 数「资产数」而不是文件数：refs/character 里 _v1.._v5 是同一角色的历史草稿
  const uniqAssets = (files: string[] | undefined) => {
    const set = new Set<string>();
    (files || []).forEach((f) => {
      const stem = String(f)
        .replace(/\.(png|jpe?g|webp|bmp)$/i, '')
        .replace(/_v\d+$/i, '');
      if (stem) set.add(stem);
    });
    return set.size;
  };
  const charCount = uniqAssets(refLib?.character);
  const sceneCount = uniqAssets(refLib?.scene);
  const hasProject = !!dramaName && (shotCount > 0 || charCount > 0 || sceneCount > 0);
  // 主卡缩略图：只取当前定稿（无 _vN 后缀的文件），角色在前、场景在后
  const finalsOf = (files: string[] | undefined, urls: Record<string, string> | undefined) =>
    (files || [])
      .filter((f) => !/_v\d+$/i.test(String(f).replace(/\.(png|jpe?g|webp|bmp)$/i, '')))
      .map((f) => ({ file: String(f), url: urls?.[String(f)] || '' }))
      .filter((t) => t.url);
  const thumbs = [
    ...finalsOf(refLib?.character, refLib?.character_urls).slice(0, 5),
    ...finalsOf(refLib?.scene, refLib?.scene_urls).slice(0, 3),
  ];

  return (
    <div className="drama-vcreate">
      <div className="drama-vcreate-tabs" role="tablist" aria-label="项目视图">
        <button type="button" className="drama-vcreate-tab is-active" role="tab" aria-selected="true">
          我的项目
        </button>
      </div>

      <div className="drama-vcreate-cards" aria-label="创作入口">
        {hasProject && (
          <button
            type="button"
            className="drama-vcreate-card drama-vcreate-card--resume drama-vcreate-card--featured"
            onClick={() => requestPage('storyboard')}
            title="直接进入当前项目的分镜工作台"
          >
            <div className="drama-vcreate-card-art drama-vcreate-card-art--row" aria-hidden="true">
              {thumbs.length > 0 ? (
                <div className="drama-vcreate-thumbs">
                  {thumbs.map((t) => (
                    <img key={t.file} className="drama-vcreate-thumb" src={t.url} alt={t.file} />
                  ))}
                </div>
              ) : (
                <svg className="drama-vcreate-svg" viewBox="0 0 120 120" fill="none" xmlns="http://www.w3.org/2000/svg">
                  <rect x="20" y="30" width="52" height="60" rx="6" fill="rgba(255,255,255,0.35)" stroke="rgba(255,255,255,0.8)" strokeWidth="3" />
                  <rect x="46" y="22" width="52" height="60" rx="6" fill="rgba(240,255,250,0.9)" stroke="rgba(255,255,255,0.95)" strokeWidth="3" />
                  <path d="M62 42 L80 52 L62 62 Z" fill="#0f766e" />
                </svg>
              )}
              <span className="drama-vcreate-card-art-label">继续创作</span>
              <span className="drama-vcreate-card-art-badge" aria-hidden="true">▶</span>
            </div>
            <div className="drama-vcreate-card-body drama-vcreate-card-body--row">
              <div>
                <div className="drama-vcreate-card-title">{dramaName}</div>
                <div className="drama-vcreate-card-sub">
                  分镜 {shotCount} 镜 · 定妆 {charCount} · 场景 {sceneCount} —— 点此继续，无需重跑前序步骤
                </div>
              </div>
              <div className="drama-vcreate-card-actions">
                <Button
                  size="small"
                  onClick={(e) => {
                    e.stopPropagation();
                    setRollbackOpen(true);
                  }}
                >
                  版本回退（定妆 / 场景图）
                </Button>
              </div>
            </div>
          </button>
        )}
        <button type="button" className="drama-vcreate-card drama-vcreate-card--original" onClick={() => setOrigOpen(true)}>
          <div className="drama-vcreate-card-art" aria-hidden="true">
            <svg className="drama-vcreate-svg" viewBox="0 0 120 120" fill="none" xmlns="http://www.w3.org/2000/svg">
              <path d="M38 78 L58 28 L68 28 L48 78 Z" fill="rgba(255,255,255,0.92)" />
              <path d="M52 78 L72 28 L82 28 L62 78 Z" fill="rgba(180,220,255,0.55)" />
              <rect x="28" y="82" width="64" height="8" rx="2" fill="rgba(255,255,255,0.85)" />
              <rect x="34" y="72" width="10" height="18" rx="2" transform="rotate(-35 34 72)" fill="rgba(255,255,255,0.9)" />
              <path d="M70 55 L95 45 L98 52 L73 62 Z" fill="rgba(200,235,255,0.9)" />
              <circle cx="88" cy="48" r="3" fill="rgba(255,255,255,0.95)" />
            </svg>
            <span className="drama-vcreate-card-art-label">开始原创</span>
          </div>
          <div className="drama-vcreate-card-body">
            <div className="drama-vcreate-card-title">开始原创</div>
            <div className="drama-vcreate-card-sub">「释放创意，无限精彩」</div>
          </div>
        </button>

        <button type="button" className="drama-vcreate-card drama-vcreate-card--remix" onClick={() => setRemixOpen(true)}>
          <div className="drama-vcreate-card-art" aria-hidden="true">
            <svg className="drama-vcreate-svg" viewBox="0 0 120 120" fill="none" xmlns="http://www.w3.org/2000/svg">
              <rect x="22" y="34" width="58" height="44" rx="6" fill="rgba(255,255,255,0.35)" stroke="rgba(255,255,255,0.7)" strokeWidth="3" />
              <rect x="40" y="48" width="58" height="44" rx="6" fill="rgba(200,230,255,0.55)" stroke="rgba(255,255,255,0.85)" strokeWidth="3" />
              <circle cx="69" cy="70" r="14" fill="rgba(255,255,255,0.92)" />
              <path d="M65 62 L80 70 L65 78 Z" fill="#3b82f6" />
            </svg>
            <span className="drama-vcreate-card-art-label">反推二创</span>
          </div>
          <div className="drama-vcreate-card-body">
            <div className="drama-vcreate-card-title">反推二创</div>
            <div className="drama-vcreate-card-sub">「抓住热点，紧追爆款」</div>
          </div>
        </button>
      </div>

      <CreateOriginalModal visible={origOpen} onClose={() => setOrigOpen(false)} />
      <ReverseRemixModal visible={remixOpen} onClose={() => setRemixOpen(false)} />
      <RefRollbackModal visible={rollbackOpen} onClose={() => setRollbackOpen(false)} />
    </div>
  );
}
