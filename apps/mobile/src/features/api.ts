import { ApiError, apiFetch, type Schemas } from '@/api/client';

import type {
  AgentCreate,
  AgentDetail,
  AgentListItem,
  AgentOut,
  AgentUpdate,
  AgentVersion,
  Assignment,
  AssignmentCreate,
  AssignmentImportRequest,
  AssignmentImportResult,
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
} from './types';

/** fetch 자체가 실패했는지(오프라인·서버 꺼짐). ApiError는 서버가 응답한 것이라 제외. */
export function isNetworkError(error: unknown): boolean {
  return !(error instanceof ApiError) && error instanceof TypeError;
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

export const listBlocks = (): Promise<Schemas['BlockMetadata'][]> => apiFetch('/blocks');

export const listTemplates = (): Promise<TemplateOut[]> => apiFetch('/templates');

export const listAgents = (): Promise<AgentListItem[]> => apiFetch<AgentListItem[]>('/agents');

export async function createAgent(body: AgentCreate): Promise<AgentDetail> {
  return apiFetch<AgentDetail>('/agents', { method: 'POST', json: body });
}

export const getAgent = (id: number): Promise<AgentDetail> =>
  apiFetch<AgentDetail>(`/agents/${id}`);

export const updateAgent = (id: number, body: AgentUpdate): Promise<AgentOut> =>
  apiFetch<AgentOut>(`/agents/${id}`, { method: 'PATCH', json: body });

export const deleteAgent = (id: number): Promise<void> =>
  apiFetch<void>(`/agents/${id}`, { method: 'DELETE' });

export const listRuns = (agentId: number, limit = 20): Promise<RunOut[]> =>
  apiFetch<RunOut[]>(`/agents/${agentId}/runs${query({ limit })}`);

export const runAgent = (agentId: number, input: Record<string, unknown>): Promise<RunOut> =>
  apiFetch<RunOut>(`/agents/${agentId}/run`, { method: 'POST', json: { input } });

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
  return apiFetch<RunOut>(`/agents/${agentId}/run/upload`, { method: 'POST', body: form });
}

// --- 편집·버전(W2 구현 완료) ----------------------------------------------------

export const proposeEdit = (agentId: number, message: string): Promise<EditProposal> =>
  apiFetch(`/agents/${agentId}/edit/propose`, { method: 'POST', json: { message } });

export async function confirmEdit(agentId: number, proposalId: string): Promise<AgentVersion> {
  return apiFetch<AgentVersion>(`/agents/${agentId}/edit/confirm`, {
    method: 'POST',
    json: { proposal_id: proposalId },
  });
}

export const listVersions = (agentId: number): Promise<AgentVersion[]> =>
  apiFetch(`/agents/${agentId}/versions`);

export async function rollback(agentId: number, version: number): Promise<AgentVersion> {
  return apiFetch<AgentVersion>(`/agents/${agentId}/rollback`, {
    method: 'POST',
    json: { version },
  });
}

// --- 거래 ----------------------------------------------------------------------

export const listTransactions = (params: { from?: string; to?: string; limit?: number } = {}) =>
  apiFetch<Transaction[]>(`/transactions${query({ limit: 500, ...params })}`);

export const createTransaction = (body: TransactionCreate): Promise<Transaction> =>
  apiFetch<Transaction>('/transactions', { method: 'POST', json: body });

export const updateTransaction = (id: number, body: TransactionUpdate): Promise<Transaction> =>
  apiFetch<Transaction>(`/transactions/${id}`, { method: 'PATCH', json: body });

export const deleteTransaction = (id: number): Promise<void> =>
  apiFetch<void>(`/transactions/${id}`, { method: 'DELETE' });

export const confirmTransactions = (
  candidates: TransactionCandidate[],
): Promise<TransactionConfirmResponse> =>
  apiFetch('/transactions/confirm', { method: 'POST', json: { candidates } });

// --- 리포트·사용량(W5·W2 구현 완료) ---------------------------------------------

export const weeklyReport = (weekStart?: string): Promise<WeeklyReport> =>
  apiFetch(`/reports/weekly${query({ week_start: weekStart })}`);

export const monthlyReport = (month?: string): Promise<MonthlyReport> =>
  apiFetch(`/reports/monthly${query({ month })}`);

export const usageSummary = (month?: string): Promise<UsageSummary> =>
  apiFetch(`/usage/summary${query({ month })}`);

// --- 시간표 ---------------------------------------------------------------------

export const listCourses = (): Promise<Course[]> => apiFetch<Course[]>('/courses');

export const createCourse = (body: CourseCreate): Promise<Course> =>
  apiFetch<Course>('/courses', { method: 'POST', json: body });

export const updateCourse = (id: number, body: CourseUpdate): Promise<Course> =>
  apiFetch<Course>(`/courses/${id}`, { method: 'PATCH', json: body });

export const deleteCourse = (id: number): Promise<void> =>
  apiFetch<void>(`/courses/${id}`, { method: 'DELETE' });

export const listAssignments = (): Promise<Assignment[]> => apiFetch<Assignment[]>('/assignments');

export const createAssignment = (body: AssignmentCreate): Promise<Assignment> =>
  apiFetch<Assignment>('/assignments', { method: 'POST', json: body });

export const updateAssignment = (id: number, body: AssignmentUpdate): Promise<Assignment> =>
  apiFetch<Assignment>(`/assignments/${id}`, { method: 'PATCH', json: body });

export const deleteAssignment = (id: number): Promise<void> =>
  apiFetch<void>(`/assignments/${id}`, { method: 'DELETE' });

/** 학교 화면에서 가져와 고른 과제를 한 번에 저장(X1). 이미 있는 (과목, 제목, 마감)은 건너뛴다. */
export const importAssignments = (body: AssignmentImportRequest): Promise<AssignmentImportResult> =>
  apiFetch<AssignmentImportResult>('/assignments/import', { method: 'POST', json: body });
