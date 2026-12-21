/* ══════════════════════════════════════════════════════════════════
   视频创作 — 「我的项目」落地页（创客式双卡）
   - 开始原创 → 「开始原创」弹窗（字幕/项目名/路径）→ 创建后进分镜工作台
   - 反推二创 → 「反推二创」弹窗（mp4/字幕来源/模式）；校验后诚实 stub，无伪造反推后端
   不做剪映 / Discord 等空后端。
   ══════════════════════════════════════════════════════════════════ */
import { useState } from 'react';
import { CreateOriginalModal } from '../components/CreateOriginalModal';
import { ReverseRemixModal } from '../components/ReverseRemixModal';

export function VideoCreatePage() {
  const [origOpen, setOrigOpen] = useState(false);
  const [remixOpen, setRemixOpen] = useState(false);

  return (
    <div className="drama-vcreate">
      <div className="drama-vcreate-tabs" role="tablist" aria-label="项目视图">
        <button type="button" className="drama-vcreate-tab is-active" role="tab" aria-selected="true">
          我的项目
        </button>
      </div>

      <div className="drama-vcreate-cards" aria-label="创作入口">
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
    </div>
  );
}
