import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// 后端（Python 编排层）默认地址。将来换成 Go/Wails 只需改这一个环境变量。
const BACKEND = process.env.DRAMA_API_TARGET || 'http://127.0.0.1:8760';

export default defineConfig({
  plugins: [react()],
  /* ⭐ base 必须是 `/ui/`，不能是默认的 `/` 或相对路径 `./`：
     Python 后端（drama_desktop/app.py 的 Handler）只把 `/` 和 `/ui/*` 映射到
     静态文件目录，**没有** `/assets/*` 路由。用 `/ui/` 前缀后，产物引用变成
     `/ui/assets/index-xxx.js`，正好落在既有的 `/ui/` 分支里 —— 后端零改动。 */
  base: '/ui/',
  server: {
    port: 5273,
    strictPort: false,
    // ⚠️ Python 后端没有 CORS 头，所以开发期必须走代理，
    //    前端只认同源的 /api/*，永远不直接打 8760。
    proxy: {
      '/api': {
        target: BACKEND,
        changeOrigin: true,
        // 后端把产物（图/视频/音频）也放在 /api/artifact，流式回传即可
        configure: (proxy) => {
          proxy.on('error', (err) => {
            console.warn('[proxy] 后端不可达：', err.message);
          });
        },
      },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
    chunkSizeWarningLimit: 2000,
    /* ⭐ 分包：只把 **react 运行时**单独拆出来。
       为什么只拆 react：
         · react/react-dom/scheduler 体积稳定、几乎永不改动 ⇒ 独立 chunk 能长期命中缓存；
         · 它们**不含任何 CSS**，不会影响样式收集。
       ⚠️⚠️ 实测教训：**不要**把 `@douyinfe`（Semi）整组塞进 manualChunks。
          那样会把 Semi 全部组件的样式副作用导入一起拉进来、破坏按需 tree-shaking：
          实测 CSS 从 240 KB 暴涨到 **659 KB**（`.semi-navigation` 重复 724 次）。
          页面懒加载本身已经把 Semi 按页拆开了，无需再手工分组。 */
    rollupOptions: {
      output: {
        manualChunks(id: string): string | undefined {
          if (!id.includes('node_modules')) return undefined;
          const norm = id.replace(/\\/g, '/');
          if (/\/node_modules\/(react|react-dom|scheduler|react-is|prop-types)\//.test(norm)) {
            return 'lib-react';
          }
          return undefined;
        },
      },
    },
  },
});
