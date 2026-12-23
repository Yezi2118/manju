import { ConfigProvider } from '@douyinfe/semi-ui';
import zh_CN from '@douyinfe/semi-ui/lib/es/locale/source/zh_CN';
import { AppProvider } from './store/AppContext';
import { AppShell } from './layout/AppShell';

export function App() {
  /* ConfigProvider：
     · locale = 中文（Semi 自带控件文案）
     · 主题由 `body[theme-mode]` 决定（深色走 Semi 官方 dark token），
       皮肤由 `<html data-skin>` + skins.css 里的 token 覆盖实现。 */
  return (
    <ConfigProvider locale={zh_CN}>
      <AppProvider>
        <AppShell />
      </AppProvider>
    </ConfigProvider>
  );
}
