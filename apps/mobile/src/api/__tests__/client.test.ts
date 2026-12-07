import AsyncStorage from '@react-native-async-storage/async-storage';

import {
  ApiError,
  apiFetch,
  DeviceLostError,
  ensureDeviceToken,
  restoreDevice,
  startFresh,
} from '../client';
import { deviceLostKey, queryClient } from '../queryClient';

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

beforeEach(async () => {
  await AsyncStorage.clear();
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

describe('연결이 끊긴 폰', () => {
  it('예전에 연결된 폰인데 토큰이 없으면 새로 만들지 않는다', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(201, { user_id: 1, token: 'tok-1' }));
    await ensureDeviceToken();
    mockStore.clear(); // 폰 저장소에서 토큰만 사라진 상황

    const error = await ensureDeviceToken().catch((e: unknown) => e);
    expect(error).toBeInstanceOf(DeviceLostError);
    expect((error as DeviceLostError).reason).toBe('missing');
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('기기 코드는 서버가 알아볼 때만 저장한다', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(401, null))
      .mockResolvedValueOnce(jsonResponse(200, { user_id: 7 }));

    await expect(restoreDevice(' wrong ')).rejects.toMatchObject({
      status: 401,
      message: '기기 코드를 확인해 주세요.',
    });
    expect(mockStore.size).toBe(0);

    queryClient.setQueryData(deviceLostKey, 'missing');
    await expect(restoreDevice(' code-7 ')).resolves.toBe('code-7');
    expect(fetchMock.mock.calls[1]?.[0]).toMatch(/\/auth\/me$/);
    expect(authHeader(fetchMock.mock.calls[1])).toBe('Bearer code-7');
    expect(mockStore.get('dosirak.deviceToken')).toBe('code-7');
    expect(queryClient.getQueryData(deviceLostKey)).toBeNull();
  });

  it('새로 시작은 연결 기록을 지우고 새 사용자를 만든다', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(201, { user_id: 1, token: 'tok-1' }))
      .mockResolvedValueOnce(jsonResponse(201, { user_id: 2, token: 'tok-2' }));
    await ensureDeviceToken();
    mockStore.clear();

    await expect(startFresh()).resolves.toBe('tok-2');
    expect(mockStore.get('dosirak.deviceToken')).toBe('tok-2');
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

  it('401이면 새 사용자를 만들지 않고 연결 끊김으로 알린다', async () => {
    mockStore.set('dosirak.deviceToken', 'stale');
    fetchMock.mockResolvedValueOnce(jsonResponse(401, { detail: '유효하지 않은 토큰입니다.' }));

    const error = await apiFetch('/agents').catch((e: unknown) => e);
    expect(error).toBeInstanceOf(DeviceLostError);
    expect((error as DeviceLostError).reason).toBe('rejected');
    expect(fetchMock).toHaveBeenCalledTimes(1); // /auth/device를 부르지 않는다
    expect(mockStore.get('dosirak.deviceToken')).toBe('stale'); // 토큰을 지우지 않는다
    expect(queryClient.getQueryData(deviceLostKey)).toBe('rejected');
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
