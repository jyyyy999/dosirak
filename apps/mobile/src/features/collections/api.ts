/** 기록 API(G0 `routers/collections.py`) 호출. 화면은 queries.ts의 훅을 쓴다. */
import { ApiError, apiFetch } from '@/api/client';

import type {
  Collection,
  CollectionSummaryOut,
  RecordCreate,
  RecordErrorDetail,
  RecordOut,
  RecordPage,
  RecordUpdate,
  SummaryPeriod,
} from './types';

function query(params: Record<string, string | number | boolean | undefined | null>): string {
  const parts = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null)
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`);
  return parts.length ? `?${parts.join('&')}` : '';
}

export const listCollections = (
  params: { agentId?: number; includeArchived?: boolean } = {},
): Promise<Collection[]> =>
  apiFetch(
    `/collections${query({ agent_id: params.agentId, include_archived: params.includeArchived })}`,
  );

export const getCollection = (id: number): Promise<Collection> => apiFetch(`/collections/${id}`);

export type RecordListParams = { from?: string; to?: string; limit?: number; offset?: number };

export const listRecords = (id: number, params: RecordListParams = {}): Promise<RecordPage> =>
  apiFetch(`/collections/${id}/records${query(params)}`);

export const getView = (id: number, key: string): Promise<RecordPage> =>
  apiFetch(`/collections/${id}/views/${encodeURIComponent(key)}`);

export const getRecord = (id: number, recordId: number): Promise<RecordOut> =>
  apiFetch(`/collections/${id}/records/${recordId}`);

export const createRecord = (id: number, body: RecordCreate): Promise<RecordOut> =>
  apiFetch(`/collections/${id}/records`, { method: 'POST', json: body });

export const updateRecord = (
  id: number,
  recordId: number,
  body: RecordUpdate,
): Promise<RecordOut> =>
  apiFetch(`/collections/${id}/records/${recordId}`, { method: 'PATCH', json: body });

export const deleteRecord = (id: number, recordId: number): Promise<void> =>
  apiFetch(`/collections/${id}/records/${recordId}`, { method: 'DELETE' });

export const getSummary = (
  id: number,
  params: { period?: SummaryPeriod | null; date?: string } = {},
): Promise<CollectionSummaryOut> =>
  apiFetch(`/collections/${id}/summary${query({ period: params.period, date: params.date })}`);

/** 422 기록 검증 실패면 {필드 key: 사유}, 아니면 null. */
export function recordFieldErrors(error: unknown): Record<string, string> | null {
  if (!(error instanceof ApiError) || error.status !== 422) {
    return null;
  }
  const detail = error.detail as Partial<RecordErrorDetail> | null;
  if (detail && typeof detail === 'object' && detail.errors && typeof detail.errors === 'object') {
    return detail.errors;
  }
  return null;
}
