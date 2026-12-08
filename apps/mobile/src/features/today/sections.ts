/**
 * '오늘' 화면 섹션 나누기(순수 함수): 다음 수업 · 오늘 할 일 · 오늘 쓴 돈.
 * 서버 응답(timeline·anytime)은 그대로 두고 화면에 놓을 자리만 정한다.
 */
import { seoulDateKey } from '@/lib/format';

import type { TodayItem } from './api';
import { clockOf, reminderClock, sourceLabel } from './view';

type Day = { timeline: TodayItem[]; anytime: TodayItem[] };

const isClass = (item: TodayItem) => item.kind === 'class';

/** 진행 중인 수업, 없으면 아직 시작하지 않은 첫 수업. 남은 수업이 없으면 null. */
export function nextClass(today: Day, now: Date): TodayItem | null {
  const classes = today.timeline.filter(isClass);
  return (
    classes.find((c) => c.now) ??
    classes.find((c) => !c.past && c.time !== null && Date.parse(c.time) > now.getTime()) ??
    null
  );
}

/** 다음 수업 뒤로 오늘 더 남은 수업 수. */
export function laterClassCount(today: Day, next: TodayItem | null): number {
  if (!next?.time) return 0;
  const start = Date.parse(next.time);
  return today.timeline.filter((c) => isClass(c) && c.time && Date.parse(c.time) > start).length;
}

/** 과제·할 일·루틴·소식: 시각 있는 것 시간순, 그다음 '오늘 중'(시각 없음·기한 지남). 수업은 뺀다. */
export function todoItems(today: Day): TodayItem[] {
  return [...today.timeline, ...today.anytime].filter((item) => !isClass(item));
}

/** "N분 뒤" · "1시간 20분 뒤" · 이미 지났으면 "곧" */
export function untilLabel(iso: string, now: Date): string {
  const minutes = Math.ceil((Date.parse(iso) - now.getTime()) / 60_000);
  if (minutes <= 0) return '곧';
  if (minutes < 60) return `${minutes}분 뒤`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours}시간 ${rest}분 뒤` : `${hours}시간 뒤`;
}

/** 다음 수업 보조 줄: "강의실 · 16:30까지" */
export function classSubtitle(item: { subtitle?: string; end_time?: string | null }): string {
  return [item.subtitle, item.end_time ? `${clockOf(item.end_time)}까지` : null]
    .filter(Boolean)
    .join(' · ');
}

/** 항목에 걸린 알림 시각들. 오늘이면 "14:00", 다른 날이면 날짜까지. */
export function reminderLabels(item: TodayItem, day: string): string[] {
  return (item.reminders ?? []).map((r) => `알림 ${reminderClock(r.time, day)}`);
}

/**
 * 할 일 보조 줄: (설명 또는 출처) · 시각(과제는 "23:59 마감") · 알림.
 * 예: "학교 · 할 일 · 11:00", "자료구조 · 23:59 마감"
 */
export function todoSubtitle(item: TodayItem, day: string): string {
  const time = item.time
    ? item.kind === 'assignment'
      ? `${clockOf(item.time)} 마감`
      : clockOf(item.time)
    : null;
  return [item.subtitle || sourceLabel(item.source), time, ...reminderLabels(item, day)]
    .filter(Boolean)
    .join(' · ');
}

/** 아직 내지 않은 과제(오른쪽 빨강 "미제출"). */
export function isUnsubmitted(item: TodayItem): boolean {
  return item.kind === 'assignment' && !item.done;
}

/** 그날(Asia/Seoul) 거래 금액 합. 취소(음수)는 빼진다. */
export function spentOn(
  transactions: readonly { occurred_at: string; amount: number }[],
  day: string,
): number {
  return transactions
    .filter((t) => seoulDateKey(t.occurred_at) === day)
    .reduce((sum, t) => sum + t.amount, 0);
}
