/** 과제 목록 화면 묶기(순수 로직). 날짜 경계는 Asia/Seoul. */
import type { Assignment } from '@/features/types';

import { seoulDateKey } from './format';

/** 아직 내지 않았고 마감이 지나지 않은 과제 수(기록 탭 "과제" 오른쪽 값). */
export function openAssignmentCount(items: Assignment[], now: Date = new Date()): number {
  return items.filter((a) => !a.done && new Date(a.due_at).getTime() >= now.getTime()).length;
}

export type DeadlineGroups = {
  /** 마감이 지났는데 아직 안 낸 과제 */
  overdue: Assignment[];
  /** 오늘(서울 날짜) 마감 */
  today: Assignment[];
  /** 내일부터 */
  upcoming: Assignment[];
};

/**
 * 오늘 마감 / 다가오는 마감으로 나눈다. 각 묶음은 마감 순.
 * 낸 과제는 오늘·다가오는 묶음에만 남기고(보조색으로 보여줌), 마감이 지난 낸 과제는 숨긴다.
 */
export function groupDeadlines(items: Assignment[], now: Date = new Date()): DeadlineGroups {
  const todayKey = seoulDateKey(now);
  const sorted = [...items].sort((a, b) => (a.due_at < b.due_at ? -1 : 1));
  const groups: DeadlineGroups = { overdue: [], today: [], upcoming: [] };
  for (const a of sorted) {
    const key = seoulDateKey(a.due_at);
    if (key === todayKey) groups.today.push(a);
    else if (key > todayKey) groups.upcoming.push(a);
    else if (!a.done) groups.overdue.push(a);
  }
  return groups;
}

/** 마감까지 남은 시간 한 줄: "3시간 남음", "2일 5시간 남음", 지났으면 "마감 지남". */
export function remainingText(dueAt: string, now: Date = new Date()): string {
  const ms = new Date(dueAt).getTime() - now.getTime();
  if (ms <= 0) return '마감 지남';
  const minutes = Math.floor(ms / 60_000);
  const days = Math.floor(minutes / (60 * 24));
  const hours = Math.floor((minutes % (60 * 24)) / 60);
  const mins = minutes % 60;
  if (days > 0) return hours > 0 ? `${days}일 ${hours}시간 남음` : `${days}일 남음`;
  if (hours > 0) return `${hours}시간 남음`;
  return `${Math.max(1, mins)}분 남음`;
}
