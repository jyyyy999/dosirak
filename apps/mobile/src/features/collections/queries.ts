/** 기록 화면용 TanStack Query 키와 훅. 화면은 이 파일의 훅만 쓴다. */
import {
  useInfiniteQuery,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';
import { useEffect, useRef } from 'react';

import { runAgent } from '@/features/api';
import { keys as agentKeys } from '@/features/queries';
import { addDays, seoulDateKey, seoulToIso } from '@/lib/format';

import { refreshRecordNotifications } from '@/notifications/refreshRecords';

import * as api from './api';
import { chartBuckets } from './chart';
import type { RecordCandidate, RecordData, RecordOut, SummaryPeriod } from './types';

export const collectionKeys = {
  all: ['collections'] as const,
  list: (agentId?: number) => ['collections', 'list', agentId ?? 'all'] as const,
  detail: (id: number) => ['collections', id] as const,
  records: (id: number) => ['collections', id, 'records'] as const,
  record: (id: number, recordId: number) => ['collections', id, 'records', recordId] as const,
  summary: (id: number, period: SummaryPeriod | null, date?: string) =>
    ['collections', id, 'summary', period ?? 'all', date ?? 'today'] as const,
  todayCount: (id: number, date: string) => ['collections', id, 'today-count', date] as const,
};

export const RECORD_PAGE_SIZE = 50;

export const useCollections = (agentId?: number) =>
  useQuery({
    queryKey: collectionKeys.list(agentId),
    queryFn: () => api.listCollections({ agentId }),
  });

export const useCollection = (id: number) =>
  useQuery({
    queryKey: collectionKeys.detail(id),
    queryFn: () => api.getCollection(id),
    enabled: id > 0,
  });

/** 최신순 기록. 50개씩 더 불러온다. */
export function useRecords(id: number) {
  return useInfiniteQuery({
    queryKey: collectionKeys.records(id),
    enabled: id > 0,
    initialPageParam: 0,
    queryFn: ({ pageParam }) => api.listRecords(id, { limit: RECORD_PAGE_SIZE, offset: pageParam }),
    getNextPageParam: (last) =>
      last.offset + last.items.length < last.total ? last.offset + last.items.length : undefined,
  });
}

export const useRecord = (id: number, recordId: number) =>
  useQuery({
    queryKey: collectionKeys.record(id, recordId),
    queryFn: () => api.getRecord(id, recordId),
    enabled: id > 0 && recordId > 0,
  });

/** 기준 날짜(없으면 오늘)가 속한 기간 요약. period가 null이면 모든 요약. */
export const useSummary = (id: number, period: SummaryPeriod | null, enabled = true) =>
  useQuery({
    queryKey: collectionKeys.summary(id, period),
    queryFn: () => api.getSummary(id, { period }),
    enabled: id > 0 && enabled,
  });

/** 차트용: 선택한 기간의 최근 구간별 요약. 결과는 구간 순서(오래된 것 → 최근). */
export function useSummarySeries(id: number, period: SummaryPeriod | null) {
  const buckets = period ? chartBuckets(period) : [];
  const results = useQueries({
    queries: buckets.map((b) => ({
      queryKey: collectionKeys.summary(id, period, b.date),
      queryFn: () => api.getSummary(id, { period, date: b.date }),
      enabled: id > 0 && period !== null,
    })),
  });
  return {
    buckets,
    responses: results.map((r) => r.data),
    isPending: results.some((r) => r.isPending),
    error: results.find((r) => r.isError)?.error ?? null,
  };
}

/** 오늘(Asia/Seoul) 기록 수. 요약이 없는 컬렉션의 한 줄 요약에 쓴다. */
export function useTodayCount(id: number, enabled = true) {
  const today = seoulDateKey(new Date());
  return useQuery({
    queryKey: collectionKeys.todayCount(id, today),
    enabled: id > 0 && enabled,
    queryFn: async () => {
      const page = await api.listRecords(id, {
        from: seoulToIso(today, '00:00'),
        to: seoulToIso(addDays(today, 1), '00:00'),
        limit: 1,
      });
      return page.total;
    },
  });
}

/** 기록이 바뀌면 그 컬렉션의 목록·요약·개수와 컬렉션 목록을 다시 불러온다. */
function useInvalidateCollection() {
  const qc = useQueryClient();
  return (id: number) => {
    refreshRecordNotifications();
    void qc.invalidateQueries({ queryKey: collectionKeys.detail(id) });
  };
}

export function useCreateRecord(id: number) {
  const invalidate = useInvalidateCollection();
  return useMutation({
    mutationFn: (body: { occurred_at?: string | null; data: RecordData }) =>
      api.createRecord(id, body),
    onSuccess: () => invalidate(id),
  });
}

export function useUpdateRecord(id: number) {
  const invalidate = useInvalidateCollection();
  return useMutation({
    mutationFn: ({
      recordId,
      body,
    }: {
      recordId: number;
      body: { occurred_at?: string | null; data?: RecordData | null };
    }) => api.updateRecord(id, recordId, body),
    onSuccess: () => invalidate(id),
  });
}

export function useDeleteRecord(id: number) {
  const invalidate = useInvalidateCollection();
  return useMutation({
    mutationFn: (recordId: number) => api.deleteRecord(id, recordId),
    onSuccess: () => invalidate(id),
  });
}

/** 빠른 입력: 한 줄 텍스트로 에이전트를 실행한다(manual_input, data 키 "text"). */
export function useQuickRun(agentId: number, collectionId: number) {
  const qc = useQueryClient();
  const invalidate = useInvalidateCollection();
  return useMutation({
    mutationFn: (text: string) => runAgent(agentId, { text }),
    onSuccess: () => {
      invalidate(collectionId);
      void qc.invalidateQueries({ queryKey: agentKeys.runs(agentId) });
    },
  });
}

export type ConfirmOutcome =
  { index: number; ok: true; record: RecordOut } | { index: number; ok: false; error: unknown };

/** 확인한 후보들을 직접 입력(manual)으로 저장한다. 한 건이 실패해도 나머지는 저장한다. */
export function useConfirmCandidates(id: number) {
  const invalidate = useInvalidateCollection();
  return useMutation({
    mutationFn: async (
      items: { index: number; candidate: RecordCandidate; data: RecordData }[],
    ): Promise<ConfirmOutcome[]> => {
      const outcomes: ConfirmOutcome[] = [];
      for (const { index, candidate, data } of items) {
        try {
          const record = await api.createRecord(id, {
            occurred_at: candidate.occurred_at ?? null,
            data,
          });
          outcomes.push({ index, ok: true, record });
        } catch (error) {
          outcomes.push({ index, ok: false, error });
        }
      }
      return outcomes;
    },
    onSettled: () => invalidate(id),
  });
}

/**
 * 에이전트 설정 버전이 바뀌면(말로 바꾸기 확정·롤백) 컬렉션 스키마도 바뀌었을 수 있으니
 * 기록 화면 캐시를 모두 다시 불러온다. 처음 마운트 때는 하지 않는다.
 */
export function useRefreshCollectionsOnVersion(versionId: number | null | undefined) {
  const qc = useQueryClient();
  const previous = useRef(versionId);
  useEffect(() => {
    if (previous.current !== undefined && previous.current !== versionId) {
      void qc.invalidateQueries({ queryKey: collectionKeys.all });
    }
    previous.current = versionId;
  }, [qc, versionId]);
}
