/* ══════════════════════════════════════════════════════════════════
   骨架屏 —— 替代居中转圈（Spin）。
   ⭐ 为什么值得做：转圈会让「加载中」和「加载完」的布局高度完全不同，
      数据一到就整页跳一下。骨架屏按真实布局占位，视觉上几乎无跳动。
   ⚠️ 全部用 Semi 的 `Skeleton`，不自己画灰块 —— 它会自动跟随
      深色/浅色 token（本项目 4 套皮肤），自己写死灰色在深色皮肤下会突兀。
   ══════════════════════════════════════════════════════════════════ */
import { Skeleton } from '@douyinfe/semi-ui';

/** 应用外壳骨架：顶栏 + 左侧菜单 + 内容区（首屏 bootstrap 未回来时用） */
export function ShellSkeleton() {
  return (
    <div className="drama-shell drama-shell--lr" aria-busy="true" aria-label="loading">
      <aside className="drama-sider" style={{ width: 'var(--drama-sider-w)' }}>
        <div style={{ padding: '14px 16px' }}>
          <Skeleton.Title style={{ width: 96, height: 16 }} />
          {Array.from({ length: 7 }, (_, i) => (
            <Skeleton.Paragraph key={i} rows={1} style={{ marginTop: i === 0 ? 18 : 14 }} />
          ))}
        </div>
      </aside>
      <div className="drama-main">
        <div className="drama-topbar">
          <div className="drama-brand">
            <Skeleton.Title style={{ width: 140, height: 20, marginBottom: 0 }} />
          </div>
          <Skeleton.Button style={{ width: 180, height: 26, marginLeft: 12 }} />
          <div style={{ marginLeft: 'auto', display: 'flex', gap: 10, alignItems: 'center' }}>
            <Skeleton.Button style={{ width: 80, height: 26 }} />
            <Skeleton.Button style={{ width: 80, height: 26 }} />
            <Skeleton.Button style={{ width: 64, height: 26 }} />
          </div>
        </div>
        <main className="drama-content">
          <div className="drama-pagehead">
            <div className="drama-ph-title">
              <Skeleton.Title style={{ width: 72, height: 12, marginBottom: 6 }} />
              <Skeleton.Title style={{ width: 160, height: 20, marginBottom: 0 }} />
            </div>
          </div>
          <div className="drama-pagebody">
            <div className="drama-skel-card">
              <Skeleton.Title style={{ width: '40%', marginBottom: 12 }} />
              <Skeleton.Paragraph rows={4} />
            </div>
            <div className="drama-skel-card">
              <Skeleton.Paragraph rows={3} />
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}

/** 页面内容骨架：若干张卡片（本项目的页面基本都是「卡片 + 表单」形态） */
export function PageSkeleton({ cards = 3 }: { cards?: number }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {Array.from({ length: cards }, (_, i) => (
        <div key={i} className="drama-skel-card">
          <Skeleton.Title style={{ width: 120, height: 18 }} />
          <Skeleton.Paragraph
            rows={i === 0 ? 4 : 2}
            style={{ marginTop: 16, width: '100%' }}
          />
        </div>
      ))}
    </div>
  );
}

/** 分镜卡网格骨架（分镜工作台用） */
export function ShotGridSkeleton({ count = 6 }: { count?: number }) {
  return (
    <div className="drama-shotgrid">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="drama-skel-card">
          <Skeleton.Image
            style={{ width: '100%', height: 150, borderRadius: 6 }}
          />
          <Skeleton.Paragraph rows={3} style={{ marginTop: 12 }} />
        </div>
      ))}
    </div>
  );
}
