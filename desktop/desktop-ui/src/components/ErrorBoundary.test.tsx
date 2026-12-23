/* ══════════════════════════════════════════════════════════════════
   错误边界单测
   ⭐ 为什么必须测：这是「防整屏白屏」的最后一道防线。如果它自己失效
      （比如没实现 getDerivedStateFromError），一旦某页渲染抛错，
      用户看到的就是一片白 —— 正是它要解决的问题。
   ⚠️ React 会把被捕获的错误再抛给 window，jsdom 里会刷 console.error，
      所以下面临时把 console.error 静音，避免测试输出被噪声淹没。
   ══════════════════════════════════════════════════════════════════ */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ErrorBoundary } from './ErrorBoundary';

/** 一个必定抛错的组件 */
function Boom({ msg = '炸了' }: { msg?: string }): JSX.Element {
  throw new Error(msg);
}

let errSpy: ReturnType<typeof vi.spyOn>;

beforeEach(() => {
  errSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
});
afterEach(() => {
  errSpy.mockRestore();
});

describe('ErrorBoundary', () => {
  it('正常时原样渲染子节点', () => {
    render(
      <ErrorBoundary>
        <div>一切正常</div>
      </ErrorBoundary>,
    );
    expect(screen.getByText('一切正常')).toBeInTheDocument();
  });

  it('子节点抛错时展示降级 UI，而不是把异常抛给上层', () => {
    render(
      <ErrorBoundary scope="分镜工作台">
        <Boom />
      </ErrorBoundary>,
    );
    // 标题带上出错区域名，方便用户/开发者定位
    expect(screen.getByText('「分镜工作台」出错了')).toBeInTheDocument();
    expect(screen.getByText('重试')).toBeInTheDocument();
    expect(screen.getByText('刷新页面')).toBeInTheDocument();
  });

  it('把错误信息显示出来（便于定位）', () => {
    render(
      <ErrorBoundary>
        <Boom msg="Cannot read properties of undefined" />
      </ErrorBoundary>,
    );
    expect(screen.getByText('Cannot read properties of undefined')).toBeInTheDocument();
  });

  it('不传 scope 时用兜底文案', () => {
    render(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>,
    );
    expect(screen.getByText('这部分界面出错了')).toBeInTheDocument();
  });

  it('点「重试」后清空错误状态并重新渲染子树', async () => {
    const user = userEvent.setup();
    let shouldThrow = true;
    function Flaky() {
      if (shouldThrow) throw new Error('第一次失败');
      return <div>恢复了</div>;
    }

    render(
      <ErrorBoundary>
        <Flaky />
      </ErrorBoundary>,
    );
    expect(screen.getByText('重试')).toBeInTheDocument();

    // 让下一次渲染成功，再点重试
    shouldThrow = false;
    await user.click(screen.getByText('重试'));

    expect(screen.getByText('恢复了')).toBeInTheDocument();
    expect(screen.queryByText('重试')).not.toBeInTheDocument();
  });

  it('触发 onError 回调（可对接日志上报）', () => {
    const onError = vi.fn();
    render(
      <ErrorBoundary onError={onError}>
        <Boom msg="上报我" />
      </ErrorBoundary>,
    );
    expect(onError).toHaveBeenCalledTimes(1);
    expect(onError.mock.calls[0][0]).toBeInstanceOf(Error);
    expect((onError.mock.calls[0][0] as Error).message).toBe('上报我');
  });

  it('支持自定义 fallback', () => {
    render(
      <ErrorBoundary
        fallback={(err, reset) => (
          <button type="button" onClick={reset}>自定义：{err.message}</button>
        )}
      >
        <Boom msg="自定义降级" />
      </ErrorBoundary>,
    );
    expect(screen.getByText('自定义：自定义降级')).toBeInTheDocument();
  });
});
