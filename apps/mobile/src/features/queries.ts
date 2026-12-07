/** TanStack Query 키와 훅. 화면은 이 파일의 훅만 쓴다. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { monthRange, seoulMonthKey } from '@/lib/format';
import { syncNotifications } from '@/notifications';

import * as api from './api';
import type {
  AgentUpdate,
  AssignmentCreate,
  AssignmentUpdate,
  CourseCreate,
  CourseUpdate,
  TransactionUpdate,
} from './types';

export const keys = {
  templates: ['templates'] as const,
  agents: ['agents'] as const,
  agent: (id: number) => ['agents', id] as const,
  runs: (id: number) => ['agents', id, 'runs'] as const,
  allRuns: ['runs'] as const,
  versions: (id: number) => ['agents', id, 'versions'] as const,
  transactions: (month: string) => ['transactions', month] as const,
  allTransactions: ['transactions'] as const,
  weekly: (weekStart?: string) => ['reports', 'weekly', weekStart ?? 'current'] as const,
  monthly: (month?: string) => ['reports', 'monthly', month ?? 'current'] as const,
  reports: ['reports'] as const,
  usage: (month?: string) => ['usage', month ?? 'current'] as const,
  courses: ['courses'] as const,
  assignments: ['assignments'] as const,
};

export const currentMonth = (): string => seoulMonthKey(new Date());

export const useBlocks = () =>
  useQuery({ queryKey: ['blocks'], queryFn: api.listBlocks, staleTime: Infinity });

export const useTemplates = () =>
  useQuery({ queryKey: keys.templates, queryFn: api.listTemplates });

export const useAgents = () => useQuery({ queryKey: keys.agents, queryFn: api.listAgents });

export const useAgent = (id: number) =>
  useQuery({ queryKey: keys.agent(id), queryFn: () => api.getAgent(id), enabled: id > 0 });

export const useRuns = (id: number, limit = 20) =>
  useQuery({ queryKey: keys.runs(id), queryFn: () => api.listRuns(id, limit), enabled: id > 0 });

export const useVersions = (id: number) =>
  useQuery({ queryKey: keys.versions(id), queryFn: () => api.listVersions(id), enabled: id > 0 });

/** 모든 에이전트의 최근 실행을 모아 최신순으로(홈 화면용). */
export function useRecentRuns(limit = 3) {
  const agents = useAgents();
  const ids = (agents.data ?? []).map((a) => a.id);
  return useQuery({
    queryKey: [...keys.allRuns, ids],
    enabled: agents.isSuccess,
    queryFn: async () => {
      const lists = await Promise.all(ids.map((id) => api.listRuns(id, limit)));
      return lists
        .flat()
        .sort((a, b) => (a.started_at < b.started_at ? 1 : -1))
        .slice(0, limit);
    },
  });
}

export function useCreateAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (templateKey: string) => api.createAgent({ template_key: templateKey }),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.agents }),
  });
}

export function useUpdateAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: AgentUpdate }) => api.updateAgent(id, body),
    onSuccess: (_data, { id }) => {
      void qc.invalidateQueries({ queryKey: keys.agents });
      void qc.invalidateQueries({ queryKey: keys.agent(id) });
    },
  });
}

export function useDeleteAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api.deleteAgent(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.agents }),
  });
}

/** 새 버전이 생기면(편집 확정·롤백) 설정 카드·버전 목록을 갱신한다. */
function useInvalidateAgentConfig() {
  const qc = useQueryClient();
  return (id: number) => {
    void qc.invalidateQueries({ queryKey: keys.agent(id) });
    void qc.invalidateQueries({ queryKey: keys.versions(id) });
  };
}

export function useProposeEdit(agentId: number) {
  return useMutation({ mutationFn: (message: string) => api.proposeEdit(agentId, message) });
}

export function useConfirmEdit(agentId: number) {
  const invalidate = useInvalidateAgentConfig();
  return useMutation({
    mutationFn: (proposalId: string) => api.confirmEdit(agentId, proposalId),
    onSuccess: () => invalidate(agentId),
  });
}

export function useRollback(agentId: number) {
  const invalidate = useInvalidateAgentConfig();
  return useMutation({
    mutationFn: (version: number) => api.rollback(agentId, version),
    onSuccess: () => invalidate(agentId),
  });
}

// --- 거래 ----------------------------------------------------------------------

export const useTransactions = (month: string = currentMonth()) =>
  useQuery({
    queryKey: keys.transactions(month),
    queryFn: () => api.listTransactions(monthRange(month)),
  });

/** 기간 [from, to) 거래. 지출 화면의 지난달·올해·지난 기간 대비에 쓴다. */
export const useTransactionsRange = (range: { from: string; to: string }) =>
  useQuery({
    queryKey: [...keys.allTransactions, 'range', range.from, range.to] as const,
    queryFn: () => api.listTransactions(range),
  });

/** 거래가 바뀌면 목록·리포트를 다시 불러온다. */
export function useInvalidateLedger() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: keys.allTransactions });
    void qc.invalidateQueries({ queryKey: keys.reports });
  };
}

export function useUpdateTransaction() {
  const invalidate = useInvalidateLedger();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: TransactionUpdate }) =>
      api.updateTransaction(id, body),
    onSuccess: invalidate,
  });
}

export function useDeleteTransaction() {
  const invalidate = useInvalidateLedger();
  return useMutation({
    mutationFn: (id: number) => api.deleteTransaction(id),
    onSuccess: invalidate,
  });
}

export function useConfirmTransactions() {
  const invalidate = useInvalidateLedger();
  return useMutation({ mutationFn: api.confirmTransactions, onSuccess: invalidate });
}

// --- 리포트·사용량 --------------------------------------------------------------

export const useWeeklyReport = (weekStart?: string) =>
  useQuery({ queryKey: keys.weekly(weekStart), queryFn: () => api.weeklyReport(weekStart) });

export const useMonthlyReport = (month?: string) =>
  useQuery({ queryKey: keys.monthly(month), queryFn: () => api.monthlyReport(month) });

export const useUsageSummary = (month?: string) =>
  useQuery({ queryKey: keys.usage(month), queryFn: () => api.usageSummary(month) });

// --- 시간표 ---------------------------------------------------------------------

export const useCourses = () => useQuery({ queryKey: keys.courses, queryFn: api.listCourses });

export const useAssignments = () =>
  useQuery({ queryKey: keys.assignments, queryFn: api.listAssignments });

/** 시간표가 바뀌면 목록을 갱신하고 폰 로컬 알림을 서버 계획과 맞춘다(W6 모듈). */
function useScheduleChanged() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: keys.courses });
    void qc.invalidateQueries({ queryKey: keys.assignments });
    void syncNotifications().catch(() => undefined);
  };
}

export function useSaveCourse() {
  const changed = useScheduleChanged();
  return useMutation({
    mutationFn: ({ id, body }: { id?: number; body: CourseCreate | CourseUpdate }) =>
      id ? api.updateCourse(id, body) : api.createCourse(body as CourseCreate),
    onSuccess: changed,
  });
}

export function useDeleteCourse() {
  const changed = useScheduleChanged();
  return useMutation({ mutationFn: (id: number) => api.deleteCourse(id), onSuccess: changed });
}

export function useSaveAssignment() {
  const changed = useScheduleChanged();
  return useMutation({
    mutationFn: ({ id, body }: { id?: number; body: AssignmentCreate | AssignmentUpdate }) =>
      id ? api.updateAssignment(id, body) : api.createAssignment(body as AssignmentCreate),
    onSuccess: changed,
  });
}

export function useImportAssignments() {
  const changed = useScheduleChanged();
  return useMutation({ mutationFn: api.importAssignments, onSuccess: changed });
}

export function useDeleteAssignment() {
  const changed = useScheduleChanged();
  return useMutation({ mutationFn: (id: number) => api.deleteAssignment(id), onSuccess: changed });
}

/** 템플릿으로 만든 에이전트 중 켜져 있는 첫 번째(가계부·수업 알림 화면에서 실행 대상으로 쓴다). */
export function useAgentByTemplate(templateKey: string) {
  const agents = useAgents();
  const list = (agents.data ?? []).filter((a) => a.template_key === templateKey);
  return { ...agents, agent: list.find((a) => a.enabled) ?? list[0] };
}
