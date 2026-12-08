/** '오늘' 화면 TanStack Query 훅. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { syncNotifications } from '@/notifications';

import * as api from './api';

export const todayKeys = {
  all: ['today'] as const,
  day: (date?: string) => ['today', date ?? 'now'] as const,
  settings: ['today', 'settings'] as const,
  briefing: ['today', 'briefing'] as const,
  quiet: ['settings', 'quiet-hours'] as const,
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

/** 아침 브리핑 섹션. 완료·답변(useTodayAction)이 today 전체를 무효화하므로 함께 새로 고쳐진다. */
export const useBriefing = () =>
  useQuery({ queryKey: todayKeys.briefing, queryFn: () => api.getBriefing('morning') });

export const useQuietHours = () =>
  useQuery({ queryKey: todayKeys.quiet, queryFn: api.getQuietHours });

/** 조용한 시간이 바뀌면 폰 알림 시각도 달라지므로 동기화한다. */
export function useSaveQuietHours() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.putQuietHours,
    onSuccess: (data) => {
      qc.setQueryData(todayKeys.quiet, data);
      void syncNotifications().catch(() => undefined);
    },
  });
}
