/** '오늘' 화면 TanStack Query 훅. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { syncNotifications } from '@/notifications';

import * as api from './api';

export const todayKeys = {
  all: ['today'] as const,
  day: (date?: string) => ['today', date ?? 'now'] as const,
  settings: ['today', 'settings'] as const,
};

export const useToday = (date?: string) =>
  useQuery({ queryKey: todayKeys.day(date), queryFn: () => api.getToday(date) });

/** 완료·미루기 등. 기록과 알림 계획이 바뀌므로 오늘·냉장고를 새로 고치고 알림을 동기화한다. */
export function useTodayAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ itemId, action }: { itemId: string; action: string }) =>
      api.postTodayAction(itemId, action),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: todayKeys.all });
      void qc.invalidateQueries({ queryKey: ['collections'] });
      void syncNotifications().catch(() => undefined);
    },
  });
}

export const useTodaySettings = () =>
  useQuery({ queryKey: todayKeys.settings, queryFn: api.getTodaySettings });

/** 브리핑 합치기를 바꾸면 폰이 받을 알림 계획도 달라지므로 동기화한다. */
export function useSaveTodaySettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.putTodaySettings,
    onSuccess: (data) => {
      qc.setQueryData(todayKeys.settings, data);
      void syncNotifications().catch(() => undefined);
    },
  });
}
