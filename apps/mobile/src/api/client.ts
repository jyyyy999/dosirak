import { API_URL } from './config';
import { ApiError } from './error';
import { deviceAuthKey, deviceLostKey, queryClient } from './queryClient';
import type { components } from './schema';
import { forgetDevice, getStoredToken, hasConnectedBefore, storeToken } from './token';

export { ApiError } from './error';

/** 백엔드 OpenAPI 스키마 타입. `npm run gen:api`로 갱신한다. */
export type Schemas = components['schemas'];

let registering: Promise<string> | null = null;

export type DeviceLostReason = 'missing' | 'rejected';

/**
 * 이 폰이 서버의 기존 사용자와 연결이 끊겼다. 예전에는 이때 조용히 새 사용자를 만들었는데,
 * 그러면 만든 기록이 모두 사라진 것처럼 보이고 서버의 이전 사용자는 계속 알림을 보낸다.
 * 이제는 새로 만들지 않고 복구 화면을 보여준다.
 */
export class DeviceLostError extends Error {
  constructor(public readonly reason: DeviceLostReason) {
    super(
      reason === 'missing'
        ? '이 폰의 연결 정보를 찾지 못했어요.'
        : '서버가 이 폰을 알아보지 못했어요.',
    );
    this.name = 'DeviceLostError';
  }
}

export function markDeviceLost(reason: DeviceLostReason): DeviceLostError {
  queryClient.setQueryData(deviceLostKey, reason);
  return new DeviceLostError(reason);
}

async function readDetail(response: Response): Promise<unknown> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === 'object' && 'detail' in body) {
      return (body as { detail: unknown }).detail;
    }
    return body;
  } catch {
    return null;
  }
}

async function registerDevice(inviteCode?: string): Promise<string> {
  const body: Schemas['DeviceAuthRequest'] | undefined = inviteCode
    ? { invite_code: inviteCode }
    : undefined;
  const response = await fetch(
    `${API_URL}/auth/device`,
    body
      ? {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        }
      : { method: 'POST' },
  );
  if (!response.ok) {
    if (response.status === 403 && queryClient.getQueryData(deviceAuthKey)) {
      // 기존 토큰이 무효가 되어 재발급을 시도한 경우에도 초대 화면으로 돌아간다.
      queryClient.setQueryData(deviceAuthKey, null);
    }
    throw new ApiError(response.status, await readDetail(response));
  }
  const device = (await response.json()) as Schemas['DeviceAuthResponse'];
  await storeToken(device.token);
  return device.token;
}

/**
 * 저장된 기기 토큰을 돌려준다. 없으면(첫 실행) /auth/device로 발급받아 저장한다.
 * 동시에 여러 번 불려도 발급 요청은 한 번만 보낸다.
 */
export async function ensureDeviceToken(inviteCode?: string): Promise<string> {
  const stored = await getStoredToken();
  if (stored) {
    return stored;
  }
  // 예전에 연결된 폰인데 토큰이 없다: 새 사용자를 만들지 않는다(사용자가 "새로 시작"을 고를 때만).
  if (inviteCode === undefined && (await hasConnectedBefore())) {
    throw markDeviceLost('missing');
  }
  registering ??= registerDevice(inviteCode).finally(() => {
    registering = null;
  });
  return registering;
}

export type ApiRequestInit = Omit<RequestInit, 'body'> & { json?: unknown; body?: BodyInit };

async function send(path: string, init: ApiRequestInit, token: string): Promise<Response> {
  const { json, headers, ...rest } = init;
  const merged = new Headers(headers);
  merged.set('Authorization', `Bearer ${token}`);
  let body = init.body;
  if (json !== undefined) {
    merged.set('Content-Type', 'application/json');
    body = JSON.stringify(json);
  }
  return fetch(`${API_URL}${path}`, { ...rest, headers: merged, body });
}

/**
 * "새로 시작": 이 폰의 연결 기록을 지우고 새 사용자로 시작한다. 서버의 이전 기록은 그대로 남는다.
 */
export async function startFresh(inviteCode?: string): Promise<string> {
  await forgetDevice();
  const token = await ensureDeviceToken(inviteCode ?? '');
  queryClient.setQueryData(deviceLostKey, null);
  return token;
}

/**
 * 기기 코드(서버 관리 명령으로 다시 발급한 토큰)로 이전 사용자에 다시 연결한다.
 * 서버가 알아보는지 먼저 확인하고, 맞을 때만 저장한다.
 */
export async function restoreDevice(code: string): Promise<string> {
  const token = code.trim();
  const response = await send('/auth/me', { method: 'GET' }, token);
  if (!response.ok) {
    throw new ApiError(
      response.status,
      response.status === 401 ? '기기 코드를 확인해 주세요.' : await readDetail(response),
    );
  }
  await storeToken(token);
  queryClient.setQueryData(deviceLostKey, null);
  return token;
}

/**
 * 인증된 API 요청. 2xx면 JSON(204면 undefined)을, 아니면 ApiError를 던진다.
 * 401이면 새 사용자를 만들지 않고 복구 화면으로 보낸다(DeviceLostError).
 */
export async function apiFetch<T>(path: string, init: ApiRequestInit = {}): Promise<T> {
  const response = await send(path, init, await ensureDeviceToken());
  if (response.status === 401) {
    throw markDeviceLost('rejected');
  }
  if (!response.ok) {
    throw new ApiError(response.status, await readDetail(response));
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}
