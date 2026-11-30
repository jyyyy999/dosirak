/**
 * 화면 테스트 도우미. 앱 코드에서 import하지 않는다.
 * - renderScreen: 테스트마다 새 QueryClient(재시도 없음)로 감싸 렌더한다.
 * - mockApi: "METHOD /path" → 응답 표로 fetch를 흉내 낸다(실제 네트워크 없음).
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react-native';
import type { ReactElement } from 'react';

export async function renderScreen(element: ReactElement) {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: Infinity },
      mutations: { retry: false, gcTime: Infinity },
    },
  });
  const result = await render(<QueryClientProvider client={client}>{element}</QueryClientProvider>);
  return { ...result, client };
}

type Reply = unknown | ((init: RequestInit | undefined, url: string) => [number, unknown]);

export type ApiCall = { method: string; path: string; body: unknown };

/** 등록하지 않은 요청은 501(미구현)로 답해 목업 대체를 타게 한다. */
export function mockApi(routes: Record<string, Reply>) {
  const calls: ApiCall[] = [];
  const fetchMock = jest.fn(async (url: string, init?: RequestInit) => {
    const { pathname } = new URL(url);
    const method = (init?.method ?? 'GET').toUpperCase();
    const body = typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : init?.body;
    calls.push({ method, path: pathname, body });
    const reply = routes[`${method} ${pathname}`];
    let status = 200;
    let payload: unknown = reply;
    if (reply === undefined) {
      status = 501;
      payload = { detail: '아직 구현되지 않았습니다.' };
    } else if (typeof reply === 'function') {
      [status, payload] = (reply as (i: RequestInit | undefined, u: string) => [number, unknown])(
        init,
        url,
      );
    }
    return {
      ok: status >= 200 && status < 300,
      status,
      json: () => Promise.resolve(payload),
    } as Response;
  });
  globalThis.fetch = fetchMock as unknown as typeof fetch;
  return { calls, fetchMock };
}
