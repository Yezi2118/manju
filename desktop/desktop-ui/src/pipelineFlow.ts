/* ══════════════════════════════════════════════════════════════════
   小云雀对齐流水线文案 / 步骤 SSOT
   剧本 → 摘要确认 → 项目设置(画面风格≠题材, 比例) → 全局角色定妆
   → 全局场景(无人) → 预览分镜提示词 → 分集拆镜台(@资产) → 批量生成/单镜重拍 → 合成导出
   ══════════════════════════════════════════════════════════════════ */

export type PipelineStepId =
  | 'script'
  | 'summary'
  | 'project'
  | 'characters'
  | 'scenes'
  | 'prompt_preview'
  | 'storyboard'
  | 'generate'
  | 'export';

export type PipelineStep = {
  id: PipelineStepId;
  label: string;
  short: string;
};

export const PIPELINE_STEPS: PipelineStep[] = [
  { id: 'script', label: '导入剧本', short: '剧本' },
  { id: 'summary', label: '确认摘要', short: '摘要' },
  { id: 'project', label: '项目设置（画面风格 ≠ 题材 · 比例）', short: '设置' },
  { id: 'characters', label: '全局角色定妆', short: '定妆' },
  { id: 'scenes', label: '全局场景（无人）', short: '场景' },
  { id: 'prompt_preview', label: '预览分镜提示词（可改 · 认可导入）', short: '预览' },
  { id: 'storyboard', label: '分集拆镜台（@资产 · 出图）', short: '分镜' },
  { id: 'generate', label: '批量生成 / 单镜重拍', short: '出图' },
  { id: 'export', label: '合成导出', short: '导出' },
];

export const PIPELINE_BANNER =
  '推荐顺序：导入剧本 → 确认摘要 → 项目设置（画面风格≠题材、成片比例）→ 全局角色定妆 → 全局无人场景图 → 拆镜后预览画面提示词（可改）→ 认可导入分镜台 → 批量出图 → 合成导出。旁路：任意页点流水线「预览/分镜」或「去分镜 / 导入画面提示词」；分镜页「全镜操作 → 导入分镜/导入提示词」可 csv/txt/md 建板直出。';

/** 成片尺寸 → 直连出图常用 aspect（空=不覆盖） */
export function sizeToImgAspect(size: string): string {
  const s = String(size || '');
  if (s.includes('竖屏')) return '9:16';
  if (s.includes('横屏')) return '16:9';
  if (s.includes('方屏')) return '1:1';
  return '';
}

/** 步骤点击导航目标（软门闸不拦跳转；出图门闸仅在批量动作） */
export type PipelineNavTarget =
  | { kind: 'page'; page: 'script' | 'storyboard' | 'output' }
  | { kind: 'prompt_preview' }
  | { kind: 'noop' };

export function pipelineStepNavTarget(id: PipelineStepId): PipelineNavTarget {
  switch (id) {
    case 'script':
    case 'summary':
    case 'project':
    case 'characters':
    case 'scenes':
      return { kind: 'page', page: 'script' };
    case 'prompt_preview':
      return { kind: 'prompt_preview' };
    case 'storyboard':
    case 'generate':
      return { kind: 'page', page: 'storyboard' };
    case 'export':
      return { kind: 'page', page: 'output' };
    default:
      return { kind: 'noop' };
  }
}

export function pipelineStepIndex(id: PipelineStepId): number {
  const i = PIPELINE_STEPS.findIndex((x) => x.id === id);
  return i < 0 ? 0 : i;
}

/** 紧凑步骤条文案，如「剧本 → 摘要 → … → 出图」 */
export function pipelineCompactLabel(upto?: PipelineStepId): string {
  const end = upto ? pipelineStepIndex(upto) : PIPELINE_STEPS.length - 1;
  return PIPELINE_STEPS.slice(0, end + 1).map((s) => s.short).join(' → ');
}
