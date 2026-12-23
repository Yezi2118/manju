/* ══════════════════════════════════════════════════════════════════
   统一错误边界 —— 捕获子树**渲染期**异常，避免整屏白屏。
   ⚠️ 只兜渲染期异常：异步 / 事件回调里的错误必须自己 try-catch
      （React 的错误边界不接管那些）。本项目里 api 调用都已被
      AppContext / useRunner 的 try-catch 包住，所以这里主要防的是
      「某个页面渲染时炸了」——以前那种情况会让整个界面白屏。
   ⭐ 逐页包裹（见 AppShell）：单页炸了，左侧导航 + 顶栏仍然可用，
      用户能切到别的页继续干活，而不是面对一片白。
   ══════════════════════════════════════════════════════════════════ */
import { Component, type ErrorInfo, type ReactNode } from 'react';
import { Button, Typography } from '@douyinfe/semi-ui';
import { IconAlertTriangle } from '@douyinfe/semi-icons';

const { Paragraph, Text } = Typography;

interface Props {
  children: ReactNode;
  /** 出错区域的名字（显示在标题里，方便用户/开发者定位是哪个页面炸了） */
  scope?: string;
  /** 自定义降级 UI；不传则用默认 Result */
  fallback?: (error: Error, reset: () => void) => ReactNode;
  /** 出错时上报（预留，可对接日志服务） */
  onError?: (error: Error, info: ErrorInfo) => void;
}

interface State {
  error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    this.props.onError?.(error, info);
    if (import.meta.env.DEV) {
      console.error('[ErrorBoundary]', this.props.scope || '', error, info.componentStack);
    }
  }

  reset = () => {
    this.setState({ error: null });
  };

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;

    if (this.props.fallback) return this.props.fallback(error, this.reset);

    const scope = this.props.scope ? `「${this.props.scope}」` : '这部分界面';

    /* ⚠️ Semi **没有** Arco 那种 `Result` 组件，所以这里手搭一个等价降级 UI。
       只用 Semi 的 Button / Typography / 图标 + token 色，4 套皮肤自动跟随。 */
    return (
      <div style={{
        padding: '48px 24px',
        display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 14,
        textAlign: 'center',
      }}>
        <IconAlertTriangle
          size="extra-large"
          style={{ color: 'var(--semi-color-danger)' }}
        />
        <div style={{ fontSize: 17, fontWeight: 600, color: 'var(--semi-color-text-0)' }}>
          {scope}出错了
        </div>
        <Paragraph style={{ maxWidth: 620, margin: 0 }}>
          <Text type="tertiary" size="small">
            渲染时发生异常。可以先重试；重试无效就切到别的页面，
            或用「刷新页面」重新读一次后端数据。
          </Text>
        </Paragraph>

        <div style={{ display: 'flex', gap: 10, marginTop: 2 }}>
          <Button theme="solid" type="primary" onClick={this.reset}>重试</Button>
          {/* 刷新而不是改 location.pathname：本项目是单页，
              reload 会重新走 bootstrap，是真正的「重新读一遍」。 */}
          <Button onClick={() => window.location.reload()}>刷新页面</Button>
        </div>

        <Paragraph style={{ maxWidth: 620, margin: 0 }}>
          <Text type="tertiary" size="small">把下面这行发给开发者能快速定位：</Text>
          <br />
          <Text code style={{ fontSize: 12, wordBreak: 'break-all' }}>
            {error.message}
          </Text>
        </Paragraph>
      </div>
    );
  }
}
