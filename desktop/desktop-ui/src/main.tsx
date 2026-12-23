import React from 'react';
import ReactDOM from 'react-dom/client';
import { App } from './App';
import { applySkin, readStoredSkin } from './theme/skins';
import './theme/skins.css';
/* ⚠️ ckai.css 必须排在 skins.css **之后**：
   它是对「创客式 chrome」那几段追加补丁的统一改写，
   加载顺序反了就会被旧补丁盖回去。 */
import './theme/ckai.css';

/* ⚠️ React 18 —— 本项目**不引入** react19-adapter。
   直接 `import { Button } from '@douyinfe/semi-ui'` 即可。 */

/* 首帧皮肤由 index.html 末尾的内联脚本设置（防白闪）。
   这里再对齐一次，保证 React 挂载后 data-skin / theme-mode 与 localStorage 一致
   —— 首帧脚本只处理了「启动时」，切过皮肤后热更新等场景仍需这里兜底。 */
applySkin(readStoredSkin(), false);

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
