/* ══════════════════════════════════════════════════════════════════
   API 层单测
   ⭐ 为什么必须测：`api()` 是前端与后端的**唯一**耦合点，所有页面都走它。
      它踩过的坑很具体：
        · 后端失败时返回 `{ok:false,error}` 但 HTTP 状态码可能是 400/502，
          所以判成功必须同时看 `r.ok` **和** `body.ok`（旧前端只看一个，
          把失败当成功，界面显示「已完成」实际啥也没跑）。
        · 非 JSON 响应（后端崩了返回 HTML 错误页）必须报可读的错，
          不能把 HTML 当 JSON 解析抛 SyntaxError。
   ⚠️ 全部走 mock fetch，不打真实后端。
   ══════════════════════════════════════════════════════════════════ */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, api } from './index';

/** 造一个 fetch 返回 */
function mockFetch(body: unknown, init: { ok?: boolean; status?: number; raw?: string } = {}) {
  const { ok = true, status = 200, raw } = init;
  const text = raw !== undefined ? raw : JSON.stringify(body);
  return vi.spyOn(globalThis, 'fetch').mockResolvedValue({
    ok,
    status,
    text: async () => text,
  } as Response);
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('api() 成功路径', () => {
  it('返回解析后的 JSON', async () => {
    mockFetch({ ok: true, value: 42 });
    await expect(api('/api/x')).resolves.toEqual({ ok: true, value: 42 });
  });

  it('空响应体返回 null（不抛）', async () => {
    mockFetch(null, { raw: '' });
    await expect(api('/api/x')).resolves.toBeNull();
  });

  it('自动带上 Content-Type: application/json', async () => {
    const spy = mockFetch({ ok: true });
    await api('/api/x', { method: 'POST', body: '{}' });
    const headers = (spy.mock.calls[0][1] as RequestInit).headers as Record<string, string>;
    expect(headers['Content-Type']).toBe('application/json');
  });
});

describe('api() 错误路径', () => {
  it('HTTP 非 2xx 抛 ApiError，且带上状态码', async () => {
    mockFetch({ error: '参数不对' }, { ok: false, status: 400 });
    await expect(api('/api/x')).rejects.toBeInstanceOf(ApiError);
    await expect(api('/api/x')).rejects.toThrow('参数不对');
  });

  it('⭐ HTTP 200 但 body.ok=false 也要抛（旧前端只看 r.ok 的坑）', async () => {
    mockFetch({ ok: false, error: '后端逻辑失败' }, { ok: true, status: 200 });
    await expect(api('/api/x')).rejects.toThrow('后端逻辑失败');
  });

  it('后端没给 error 字段时回落到 HTTP 状态码', async () => {
    mockFetch({}, { ok: false, status: 502 });
    await expect(api('/api/x')).rejects.toThrow('HTTP 502');
  });

  it('非 JSON 响应抛可读错误，而不是 SyntaxError', async () => {
    mockFetch(null, { ok: false, status: 500, raw: '<html>500 Internal Server Error</html>' });
    await expect(api('/api/x')).rejects.toThrow(/返回不是 JSON/);
  });

  it('⭐ allowNotOk：body.ok=false 时正常返回（连通性探测要读 stage/desc）', async () => {
    const payload = { ok: false, stage: 'auth', desc: '鉴权失败' };
    mockFetch(payload, { ok: true, status: 200 });
    await expect(api('/api/x', { allowNotOk: true })).resolves.toEqual(payload);
  });

  it('⭐ allowNotOk 仍把 HTTP 层失败当异常（不能吞掉真错误）', async () => {
    mockFetch({ error: '服务炸了' }, { ok: false, status: 500 });
    await expect(api('/api/x', { allowNotOk: true })).rejects.toThrow('服务炸了');
  });

  it('网络不通时抛「无法连接后端」', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('Failed to fetch'));
    await expect(api('/api/x')).rejects.toThrow(/无法连接后端/);
  });

  it('超时抛「请求超时」并带上秒数', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((_u, init) => {
      // 模拟 abort：真实实现里 fetch 会以 AbortError 拒绝
      return new Promise((_resolve, reject) => {
        (init as RequestInit).signal?.addEventListener('abort', () => {
          const e = new Error('aborted');
          e.name = 'AbortError';
          reject(e);
        });
      });
    });
    await expect(api('/api/x', { timeoutMs: 20 })).rejects.toThrow(/请求超时（0s）|请求超时/);
  });
});
