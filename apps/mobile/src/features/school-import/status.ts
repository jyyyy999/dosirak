/** 학교 연결 상태·마지막으로 가져온 때(설정·과제 화면 꼬리말). 이 폰 저장소만 읽는다. */
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback } from 'react';

import { formatTime, seoulDateKey } from '@/lib/format';

import { getConnectedSchools, getLastImports } from './connected';

export const schoolStatusKey = ['school-status'] as const;

export type SchoolStatus = { connected: string[]; lastImport: Record<string, string> };

export function useSchoolStatus() {
  return useQuery<SchoolStatus>({
    queryKey: schoolStatusKey,
    queryFn: async () => ({
      connected: await getConnectedSchools(),
      lastImport: await getLastImports(),
    }),
  });
}

export function useRefreshSchoolStatus(): () => void {
  const qc = useQueryClient();
  return useCallback(() => void qc.invalidateQueries({ queryKey: schoolStatusKey }), [qc]);
}

/** "14:05"(오늘) 또는 "12월 5일 14:05". */
export function lastImportText(iso: string, now: Date = new Date()): string {
  const key = seoulDateKey(iso);
  if (key === seoulDateKey(now)) return formatTime(iso);
  const [, m, d] = key.split('-').map(Number);
  return `${m}월 ${d}일 ${formatTime(iso)}`;
}
