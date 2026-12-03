/** '오늘' API. 모든 도시락의 오늘 항목과 통합 브리핑 설정. */
import { apiFetch, type Schemas } from '@/api/client';

export type TodayOut = Schemas['TodayOut'];
export type TodayItem = Schemas['TodayItem'];
export type TodayAction = Schemas['TodayAction'];
export type TodaySource = Schemas['TodaySource'];
export type TodayActionOut = Schemas['TodayActionOut'];
export type TodaySettings = Schemas['TodaySettingsOut'];

export const getToday = (date?: string) =>
  apiFetch<TodayOut>(date ? `/today?date=${encodeURIComponent(date)}` : '/today');

export const postTodayAction = (itemId: string, action: string) =>
  apiFetch<TodayActionOut>('/today/actions', {
    method: 'POST',
    json: { item_id: itemId, action },
  });

export const getTodaySettings = () => apiFetch<TodaySettings>('/today/settings');

export const putTodaySettings = (body: TodaySettings) =>
  apiFetch<TodaySettings>('/today/settings', { method: 'PUT', json: body });
