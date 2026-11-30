/**
 * 화면에서 쓰는 API 함수. 타입은 src/api/schema.d.ts(`npm run gen:api`)에서 온다.
 *
 * 아직 구현되지 않은 엔드포인트(501, 또는 라우트가 없어 404 "Not Found")는 mocks.ts로 대체한다.
 * TODO(w8): W1·F2·W6 구현이 끝나면 mockable()과 mocks.ts를 지운다.
 */
import { ApiError, apiFetch } from '@/api/client';

import * as mock from './mocks';
import type {
  AgentCreate,
  AgentDetail,
  AgentOut,
  AgentUpdate,
  AgentVersion,
  Assignment,
  AssignmentCreate,
  AssignmentUpdate,
  Course,
  CourseCreate,
  CourseUpdate,
  EditProposal,
  MonthlyReport,
  RunOut,
  TemplateOut,
  Transaction,
  TransactionCandidate,
  TransactionConfirmResponse,
  TransactionCreate,
  TransactionUpdate,
  UsageSummary,
  WeeklyReport,
  WithComment,
} from './types';

/** 서버에 아직 없는 기능인지(501 또는 FastAPI 기본 404). 리소스 404와 구분한다. */
export function isNotImplemented(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    (error.status === 501 || (error.status === 404 && error.detail === 'Not Found'))
  );
}

/** fetch 자체가 실패했는지(오프라인·서버 꺼짐). ApiError는 서버가 응답한 것이라 제외. */
export function isNetworkError(error: unknown): boolean {
  return !(error instanceof ApiError) && error instanceof TypeError;
}

async function mockable<T>(real: () => Promise<T>, fallback: () => T): Promise<T> {
  try {
    return await real();
  } catch (error) {
    if (isNotImplemented(error)) {
      return fallback();
    }
    throw error;
  }
}

/** 사용자에게 보여줄 오류 문구 */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (typeof error.detail === 'string') {
      return error.detail;
    }
    if (error.status === 422) {
      return '입력값을 확인해 주세요.';
    }
    if (error.status >= 500) {
      return '서버에 문제가 생겼어요. 잠시 후 다시 시도해 주세요.';
    }
    return `요청을 처리하지 못했어요 (${error.status})`;
  }
  if (isNetworkError(error)) {
    return '인터넷 연결을 확인해 주세요.';
  }
  return '알 수 없는 오류가 났어요.';
}

function query(params: Record<string, string | number | boolean | undefined | null>): string {
  const parts = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null)
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`);
  return parts.length ? `?${parts.join('&')}` : '';
}

// --- 템플릿·에이전트 -----------------------------------------------------------

export const listTemplates = (): Promise<TemplateOut[]> => apiFetch('/templates');

export const listAgents = (): Promise<AgentOut[]> =>
  mockable(() => apiFetch<AgentOut[]>('/agents'), mock.listAgents);

export async function createAgent(body: AgentCreate): Promise<AgentDetail> {
  const created = await apiFetch<AgentDetail>('/agents', { method: 'POST', json: body });
  mock.rememberAgent(created);
  return created;
}

export const getAgent = (id: number): Promise<AgentDetail> =>
  mockable(
    () => apiFetch<AgentDetail>(`/agents/${id}`),
    () => mock.getAgent(id),
  );

export const updateAgent = (id: number, body: AgentUpdate): Promise<AgentOut> =>
  mockable(
    () => apiFetch<AgentOut>(`/agents/${id}`, { method: 'PATCH', json: body }),
    () => mock.updateAgent(id, body),
  );

export const deleteAgent = (id: number): Promise<void> =>
  mockable(
    () => apiFetch<void>(`/agents/${id}`, { method: 'DELETE' }),
    () => mock.deleteAgent(id),
  );

export const listRuns = (agentId: number, limit = 20): Promise<RunOut[]> =>
  mockable(
    () => apiFetch<RunOut[]>(`/agents/${agentId}/runs${query({ limit })}`),
    () => mock.listRuns(agentId).slice(0, limit),
  );

export const runAgent = (agentId: number, input: Record<string, unknown>): Promise<RunOut> =>
  mockable(
    () => apiFetch<RunOut>(`/agents/${agentId}/run`, { method: 'POST', json: { input } }),
    () => mock.runAgent(agentId, input),
  );

export type UploadKind = 'statement_file' | 'receipt_image';
export type LocalFile = { uri: string; name: string; mimeType: string };

export function runAgentUpload(
  agentId: number,
  kind: UploadKind,
  file: LocalFile,
): Promise<RunOut> {
  const form = new FormData();
  form.append('kind', kind);
  // React Native FormData는 { uri, name, type } 객체로 파일을 보낸다.
  form.append('file', { uri: file.uri, name: file.name, type: file.mimeType } as unknown as Blob);
  return mockable(
    () => apiFetch<RunOut>(`/agents/${agentId}/run/upload`, { method: 'POST', body: form }),
    () => mock.runAgent(agentId, { [kind]: file.name }),
  );
}

// --- 편집·버전(W2 구현 완료) ----------------------------------------------------

export const proposeEdit = (agentId: number, message: string): Promise<EditProposal> =>
  apiFetch(`/agents/${agentId}/edit/propose`, { method: 'POST', json: { message } });

export async function confirmEdit(agentId: number, proposalId: string): Promise<AgentVersion> {
  const version = await apiFetch<AgentVersion>(`/agents/${agentId}/edit/confirm`, {
    method: 'POST',
    json: { proposal_id: proposalId },
  });
  mock.applyVersion(agentId, version);
  return version;
}

export const listVersions = (agentId: number): Promise<AgentVersion[]> =>
  apiFetch(`/agents/${agentId}/versions`);

export async function rollback(agentId: number, version: number): Promise<AgentVersion> {
  const created = await apiFetch<AgentVersion>(`/agents/${agentId}/rollback`, {
    method: 'POST',
    json: { version },
  });
  mock.applyVersion(agentId, created);
  return created;
}

// --- 거래 ----------------------------------------------------------------------

export const listTransactions = (params: { from?: string; to?: string; limit?: number } = {}) =>
  mockable(
    () => apiFetch<Transaction[]>(`/transactions${query({ limit: 500, ...params })}`),
    () => mock.listTransactions(params.from, params.to),
  );

export const createTransaction = (body: TransactionCreate): Promise<Transaction> =>
  mockable(
    () => apiFetch<Transaction>('/transactions', { method: 'POST', json: body }),
    () => mock.createTransaction(body),
  );

export const updateTransaction = (id: number, body: TransactionUpdate): Promise<Transaction> =>
  mockable(
    () => apiFetch<Transaction>(`/transactions/${id}`, { method: 'PATCH', json: body }),
    () => mock.updateTransaction(id, body),
  );

export const deleteTransaction = (id: number): Promise<void> =>
  mockable(
    () => apiFetch<void>(`/transactions/${id}`, { method: 'DELETE' }),
    () => mock.deleteTransaction(id),
  );

export const confirmTransactions = (
  candidates: TransactionCandidate[],
): Promise<TransactionConfirmResponse> =>
  mockable(
    () => apiFetch('/transactions/confirm', { method: 'POST', json: { candidates } }),
    () => mock.confirmTransactions(candidates),
  );

// --- 리포트·사용량(W5·W2 구현 완료) ---------------------------------------------

export const weeklyReport = (weekStart?: string): Promise<WithComment<WeeklyReport>> =>
  apiFetch(`/reports/weekly${query({ week_start: weekStart })}`);

export const monthlyReport = (month?: string): Promise<WithComment<MonthlyReport>> =>
  apiFetch(`/reports/monthly${query({ month })}`);

export const usageSummary = (month?: string): Promise<UsageSummary> =>
  apiFetch(`/usage/summary${query({ month })}`);

// --- 시간표 ---------------------------------------------------------------------

export const listCourses = (): Promise<Course[]> =>
  mockable(() => apiFetch<Course[]>('/courses'), mock.listCourses);

export const createCourse = (body: CourseCreate): Promise<Course> =>
  mockable(
    () => apiFetch<Course>('/courses', { method: 'POST', json: body }),
    () => mock.createCourse(body),
  );

export const updateCourse = (id: number, body: CourseUpdate): Promise<Course> =>
  mockable(
    () => apiFetch<Course>(`/courses/${id}`, { method: 'PATCH', json: body }),
    () => mock.updateCourse(id, body),
  );

export const deleteCourse = (id: number): Promise<void> =>
  mockable(
    () => apiFetch<void>(`/courses/${id}`, { method: 'DELETE' }),
    () => mock.deleteCourse(id),
  );

export const listAssignments = (): Promise<Assignment[]> =>
  mockable(() => apiFetch<Assignment[]>('/assignments'), mock.listAssignments);

export const createAssignment = (body: AssignmentCreate): Promise<Assignment> =>
  mockable(
    () => apiFetch<Assignment>('/assignments', { method: 'POST', json: body }),
    () => mock.createAssignment(body),
  );

export const updateAssignment = (id: number, body: AssignmentUpdate): Promise<Assignment> =>
  mockable(
    () => apiFetch<Assignment>(`/assignments/${id}`, { method: 'PATCH', json: body }),
    () => mock.updateAssignment(id, body),
  );

export const deleteAssignment = (id: number): Promise<void> =>
  mockable(
    () => apiFetch<void>(`/assignments/${id}`, { method: 'DELETE' }),
    () => mock.deleteAssignment(id),
  );
