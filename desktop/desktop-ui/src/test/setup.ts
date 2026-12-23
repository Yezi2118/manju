import '@testing-library/jest-dom/vitest';
import { afterEach, vi } from 'vitest';
import { cleanup } from '@testing-library/react';

afterEach(() => {
  cleanup();
  /* ⚠️ 用 clearAllMocks 而不是 restoreAllMocks：
     restoreAllMocks 会连 vi.fn() 的实现一起清掉，导致模块级 mock
     在后续用例里返回 undefined（参考项目实测踩到过）。 */
  vi.clearAllMocks();
});

/* Semi Design 依赖 matchMedia / ResizeObserver，jsdom 都没实现，需补齐。
   ⚠️ AppShell 用 matchMedia 判定窄屏，缺了会直接抛错。 */
if (!window.matchMedia) {
  window.matchMedia = ((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
}

if (!window.ResizeObserver) {
  window.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof window.ResizeObserver;
}

/* Semi 的部分组件（下拉/浮层）会读 IntersectionObserver */
if (!window.IntersectionObserver) {
  window.IntersectionObserver = class {
    root = null;
    rootMargin = '';
    thresholds: number[] = [];
    observe() {}
    unobserve() {}
    disconnect() {}
    takeRecords() { return []; }
  } as unknown as typeof window.IntersectionObserver;
}

/* ⚠️ Semi 间接依赖 lottie-web，它在**模块加载期**就探测 canvas：
     `canvas.getContext('2d').fillStyle = ...`
   jsdom **定义了** getContext 但一调用就抛「Not implemented」并返回 null
   ⇒ 加载即抛 TypeError ⇒ 整个测试文件收集失败。
   ⚠️ 所以必须**无条件覆盖**（不能用 `if (!getContext)` 判断 —— jsdom 有这个方法）。
   给一个最小 2D 上下文桩，只求不炸（测试不校验画布内容）。 */
HTMLCanvasElement.prototype.getContext = (() => ({
  fillStyle: '',
  strokeStyle: '',
  fillRect: () => {},
  clearRect: () => {},
  getImageData: () => ({ data: new Uint8ClampedArray(4) }),
  putImageData: () => {},
  createImageData: () => ({ data: new Uint8ClampedArray(4) }),
  setTransform: () => {},
  drawImage: () => {},
  save: () => {},
  restore: () => {},
  beginPath: () => {},
  moveTo: () => {},
  lineTo: () => {},
  closePath: () => {},
  stroke: () => {},
  translate: () => {},
  scale: () => {},
  rotate: () => {},
  arc: () => {},
  fill: () => {},
  measureText: () => ({ width: 0 }),
  transform: () => {},
  rect: () => {},
  clip: () => {},
})) as unknown as typeof HTMLCanvasElement.prototype.getContext;
