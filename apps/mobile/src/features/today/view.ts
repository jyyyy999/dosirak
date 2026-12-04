/** '오늘' 화면 표시 규칙(순수 함수). */
import { WEEKDAY_KO, formatDateTime, formatTime, seoulDateKey } from '@/lib/format';

import type { TodayAction, TodayItem, TodaySource } from './api';

const pad = (n: number): string => String(n).padStart(2, '0');

/** "2026-12-07" → "12월 7일 월요일" */
export function dateTitle(key: string): string {
  const [year, month, day] = key.split('-').map(Number) as [number, number, number];
  const weekday = (new Date(Date.UTC(year, month - 1, day)).getUTCDay() + 6) % 7;
  return `${month}월 ${day}일 ${WEEKDAY_KO[weekday]}요일`;
}

export const clockOf = formatTime;

export function reminderClock(iso: string, day: string): string {
  return seoulDateKey(iso) === day ? formatTime(iso) : formatDateTime(iso);
}

/** 출처 작은 표시. 예: "건강 · 물 알림" */
export function sourceLabel(source: TodaySource): string {
  return [source.lunchbox?.name, source.agent?.name].filter(Boolean).join(' · ');
}

export const KIND_LABEL: Record<TodayItem['kind'], string> = {
  record: '기록',
  follow_up: '할 일',
  class: '수업',
  assignment: '마감',
  reminder: '알림',
  result: '소식',
};

/** 체크 버튼으로 쓸 동작: 완료(또는 기록 버튼) / 완료 취소. 없으면 null. */
export function checkAction(item: TodayItem): TodayAction | null {
  const actions = item.actions ?? [];
  if (item.done) return actions.find((a) => a.id === 'undo') ?? null;
  return actions.find((a) => a.id !== 'snooze' && a.id !== 'undo') ?? null;
}

export function snoozeAction(item: TodayItem): TodayAction | null {
  if (item.done) return null;
  return (item.actions ?? []).find((a) => a.id === 'snooze') ?? null;
}

export function isEmptyDay(today: { timeline: unknown[]; anytime: unknown[] }): boolean {
  return today.timeline.length === 0 && today.anytime.length === 0;
}

/** "8:5", "0805" 같은 입력을 "08:05"로. 비우면 null(끔). 잘못되면 undefined. */
export function parseClock(text: string): string | null | undefined {
  const value = text.trim();
  if (!value) return null;
  const match = /^(\d{1,2}):?(\d{2})$/.exec(value);
  if (!match) return undefined;
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  if (hour > 23 || minute > 59) return undefined;
  return `${pad(hour)}:${pad(minute)}`;
}
