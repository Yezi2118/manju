/* ══════════════════════════════════════════════════════════════════
   镜间连贯提示（轻量，不做 3D/预演）
   给每镜「首帧承接 / 尾帧留给下镜」短注，仅 UI 提示，不改 CSV。
   ══════════════════════════════════════════════════════════════════ */

export type ContinuityShotIn = {
  prompt?: string;
  dialogue?: string;
  camera?: string;
  shot_no?: string;
};

export type ContinuityHint = {
  index: number; // 0-based
  shotNo: string;
  /** 本镜首帧应承接什么 */
  firstFrame: string;
  /** 本镜尾帧留给下一镜什么 */
  lastFrame: string;
};

function snip(s: string, n = 28): string {
  const t = String(s || '').replace(/\s+/g, ' ').trim();
  if (!t) return '';
  return t.length > n ? t.slice(0, n) + '…' : t;
}

export function buildContinuityHints(shots: ContinuityShotIn[]): ContinuityHint[] {
  const out: ContinuityHint[] = [];
  for (let i = 0; i < shots.length; i += 1) {
    const cur = shots[i];
    const prev = i > 0 ? shots[i - 1] : null;
    const next = i + 1 < shots.length ? shots[i + 1] : null;
    const cam = String(cur.camera || '').trim();
    const promptSnip = snip(String(cur.prompt || ''));
    const dlg = snip(String(cur.dialogue || ''), 20);

    let firstFrame: string;
    if (!prev) {
      firstFrame = `开场首帧：${promptSnip || '建立人物与场景'}${cam ? ` · 运镜 ${cam}` : ''}`;
    } else {
      const prevTail = snip(String(prev.prompt || '')) || snip(String(prev.dialogue || ''), 20);
      firstFrame = `承接上镜尾态：${prevTail || '动作/视线/站位连续'}`;
    }

    let lastFrame: string;
    if (!next) {
      lastFrame = `收束尾帧：${dlg || promptSnip || '情绪落点清晰'}`;
    } else {
      const nextHead = snip(String(next.prompt || '')) || snip(String(next.dialogue || ''), 20);
      lastFrame = `留给下镜：${nextHead || '可衔接的姿态/视线/走位'}`;
    }

    out.push({
      index: i,
      shotNo: String(cur.shot_no || i + 1),
      firstFrame,
      lastFrame,
    });
  }
  return out;
}
