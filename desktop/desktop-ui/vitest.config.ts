import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

/**
 * 测试配置**独立**于 vite.config.ts。
 * 为什么分开：vite.config.ts 的 `base: '/ui/'` 是给生产产物用的，
 * 与测试无关；混在一起容易让人误以为改测试要动构建配置。
 * Vitest 会优先读 vitest.config.ts。
 *
 * ⚠️ 只测**纯逻辑与组件行为**，不测真实后端。凡是打网络的模块
 *    （api / useRunner）必须在用例里 mock 掉。
 */
export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.{test,spec}.{ts,tsx}'],
  },
});
