import { ApiError, apiFetch, ensureDeviceToken } from '../client';
import { deviceAuthKey, queryClient } from '../queryClient';

const mockStore = new Map<string, string>();

jest.mock('expo-secure-store', () => ({
  getItemAsync: jest.fn((key: string) => Promise.resolve(mockStore.get(key) ?? null)),
  setItemAsync: jest.fn((key: string, value: string) => {
    mockStore.set(key, value);
    return Promise.resolve();
  }),
  deleteItemAsync: jest.fn((key: string) => {
    mockStore.delete(key);
    return Promise.resolve();
  }),
}));

function jsonResponse(status: number, body: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
  } as Response;
}

const fetchMock = jest.fn<Promise<Response>, [string, RequestInit?]>();

beforeEach(() => {
  queryClient.clear();
  mockStore.clear();
  fetchMock.mockReset();
  globalThis.fetch = fetchMock as unknown as typeof fetch;
});

function authHeader(call: [string, RequestInit?] | undefined): string | null {
  return new Headers(call?.[1]?.headers).get('Authorization');
}

describe('ensureDeviceToken', () => {
  it('첫 실행이면 /auth/device로 발급받아 저장한다', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(201, { user_id: 1, token: 'tok-1' }));

    await expect(ensureDeviceToken()).resolves.toBe('tok-1');
    expect(fetchMock).toHaveBeenCalledWith(expect.stringMatching(/\/auth\/device$/), {
      method: 'POST',
    });
    expect(mockStore.get('dosirak.deviceToken')).toBe('tok-1');
  });

  it('저장된 토큰이 있으면 발급하지 않는다', async () => {
    mockStore.set('dosirak.deviceToken', 'saved');
    await expect(ensureDeviceToken()).resolves.toBe('saved');
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('초대 코드를 보내고 발급이 성공한 경우에만 토큰을 저장한다', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(403, { detail: '초대 코드를 확인해 주세요.' }))
      .mockResolvedValueOnce(jsonResponse(201, { user_id: 1, token: 'tok-1' }));

    await expect(ensureDeviceToken('wrong')).rejects.toMatchObject({ status: 403 });
    expect(mockStore.size).toBe(0);
    await expect(ensureDeviceToken('invite')).resolves.toBe('tok-1');
    expect(fetchMock).toHaveBeenLastCalledWith(expect.stringMatching(/\/auth\/device$/), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ invite_code: 'invite' }),
    });
    expect([...mockStore.values()]).toEqual(['tok-1']);
  });

  it('동시에 불려도 발급 요청은 한 번만 보낸다', async () => {
    fetchMock.mockResolvedValue(jsonResponse(201, { user_id: 1, token: 'tok-1' }));
    const tokens = await Promise.all([ensureDeviceToken(), ensureDeviceToken()]);
    expect(tokens).toEqual(['tok-1', 'tok-1']);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe('apiFetch', () => {
  it('Bearer 토큰과 JSON 본문을 보낸다', async () => {
    mockStore.set('dosirak.deviceToken', 'saved');
    fetchMock.mockResolvedValueOnce(jsonResponse(200, [{ id: 1 }]));

    const result = await apiFetch<{ id: number }[]>('/agents', {
      method: 'POST',
      json: { template_key: 'ledger' },
    });

    expect(result).toEqual([{ id: 1 }]);
    const call = fetchMock.mock.calls[0];
    expect(authHeader(call)).toBe('Bearer saved');
    expect(call?.[1]?.body).toBe(JSON.stringify({ template_key: 'ledger' }));
  });

  it('401이면 토큰을 새로 받아 한 번 재시도한다', async () => {
    mockStore.set('dosirak.deviceToken', 'stale');
    fetchMock
      .mockResolvedValueOnce(jsonResponse(401, { detail: '유효하지 않은 토큰입니다.' }))
      .mockResolvedValueOnce(jsonResponse(201, { user_id: 2, token: 'fresh' }))
      .mockResolvedValueOnce(jsonResponse(200, { ok: true }));

    await expect(apiFetch('/agents')).resolves.toEqual({ ok: true });
    expect(authHeader(fetchMock.mock.calls[2])).toBe('Bearer fresh');
    expect(mockStore.get('dosirak.deviceToken')).toBe('fresh');
  });

  it('토큰 재발급에 초대 코드가 필요하면 첫 화면으로 돌아간다', async () => {
    mockStore.set('dosirak.deviceToken', 'stale');
    queryClient.setQueryData(deviceAuthKey, 'stale');
    fetchMock
      .mockResolvedValueOnce(jsonResponse(401, null))
      .mockResolvedValueOnce(jsonResponse(403, { detail: '초대 코드를 확인해 주세요.' }));

    await expect(apiFetch('/agents')).rejects.toMatchObject({ status: 403 });
    expect(queryClient.getQueryData(deviceAuthKey)).toBeNull();
  });

  it('실패 응답은 detail을 담은 ApiError를 던진다', async () => {
    mockStore.set('dosirak.deviceToken', 'saved');
    fetchMock.mockResolvedValueOnce(jsonResponse(501, { detail: '아직 구현되지 않았습니다(W1).' }));

    const error = await apiFetch('/agents').catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(501);
    expect((error as ApiError).message).toBe('아직 구현되지 않았습니다(W1).');
  });

  it('204면 undefined를 돌려준다', async () => {
    mockStore.set('dosirak.deviceToken', 'saved');
    fetchMock.mockResolvedValueOnce(jsonResponse(204, null));
    await expect(apiFetch('/agents/1', { method: 'DELETE' })).resolves.toBeUndefined();
  });
});
