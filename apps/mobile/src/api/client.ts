import { API_URL } from './config';
import type { components } from './schema';
import { clearStoredToken, getStoredToken, storeToken } from './token';

/** 백엔드 OpenAPI 스키마 타입. `npm run gen:api`로 갱신한다. */
export type Schemas = components['schemas'];

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, detail: unknown) {
    super(typeof detail === 'string' ? detail : `API 오류 (${status})`);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

let registering: Promise<string> | null = null;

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

async function registerDevice(): Promise<string> {
  const response = await fetch(`${API_URL}/auth/device`, { method: 'POST' });
  if (!response.ok) {
    throw new ApiError(response.status, await readDetail(response));
  }
  const body = (await response.json()) as Schemas['DeviceAuthResponse'];
  await storeToken(body.token);
  return body.token;
}

/**
 * 저장된 기기 토큰을 돌려준다. 없으면(첫 실행) /auth/device로 발급받아 저장한다.
 * 동시에 여러 번 불려도 발급 요청은 한 번만 보낸다.
 */
export async function ensureDeviceToken(): Promise<string> {
  const stored = await getStoredToken();
  if (stored) {
    return stored;
  }
  registering ??= registerDevice().finally(() => {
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
 * 인증된 API 요청. 2xx면 JSON(204면 undefined)을, 아니면 ApiError를 던진다.
 * 401이면 토큰을 버리고 새로 발급받아 한 번 재시도한다(개발 중 DB 초기화 대응).
 */
export async function apiFetch<T>(path: string, init: ApiRequestInit = {}): Promise<T> {
  let response = await send(path, init, await ensureDeviceToken());
  if (response.status === 401) {
    await clearStoredToken();
    response = await send(path, init, await ensureDeviceToken());
  }
  if (!response.ok) {
    throw new ApiError(response.status, await readDetail(response));
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}
