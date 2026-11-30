/** 주간 시간표 그리드 계산. 요일 0=월 ... 6=일, 시각은 Asia/Seoul 벽시계 "HH:MM:SS". */
import type { Assignment, Course } from '@/features/types';

import { daysUntil } from './format';

export function minutesOf(time: string): number {
  const [h, m] = time.split(':').map(Number) as [number, number];
  return h * 60 + m;
}

export type GridRange = { startHour: number; endHour: number; days: number[] };

/** 표시할 시간대와 요일. 기본 9~18시 월~금, 수업이 그 밖에 있으면 넓힌다. */
export function gridRange(courses: Course[]): GridRange {
  let start = 9;
  let end = 18;
  for (const c of courses) {
    start = Math.min(start, Math.floor(minutesOf(c.start_time) / 60));
    end = Math.max(end, Math.ceil(minutesOf(c.end_time) / 60));
  }
  const hasSat = courses.some((c) => c.weekday === 5);
  const hasSun = courses.some((c) => c.weekday === 6);
  const days = [0, 1, 2, 3, 4];
  if (hasSat || hasSun) days.push(5);
  if (hasSun) days.push(6);
  return { startHour: start, endHour: end, days };
}

export function blockPosition(
  course: Course,
  startHour: number,
  hourHeight: number,
): { top: number; height: number } {
  const top = ((minutesOf(course.start_time) - startHour * 60) / 60) * hourHeight;
  const height = ((minutesOf(course.end_time) - minutesOf(course.start_time)) / 60) * hourHeight;
  return { top, height: Math.max(height, 18) };
}

const COURSE_COLORS = [
  { bg: '#E8F3FF', fg: '#1B64DA' },
  { bg: '#E5F8F1', fg: '#029359' },
  { bg: '#FFF4E0', fg: '#C77700' },
  { bg: '#FFEBEE', fg: '#D22030' },
  { bg: '#F3EDFF', fg: '#6B3FD4' },
  { bg: '#E5F7FA', fg: '#0A8A9F' },
] as const;

/** 같은 과목 이름은 같은 색 */
export function courseColor(name: string): { bg: string; fg: string } {
  let hash = 0;
  for (const ch of name) {
    hash = (hash * 31 + (ch.codePointAt(0) ?? 0)) >>> 0;
  }
  return COURSE_COLORS[hash % COURSE_COLORS.length] ?? COURSE_COLORS[0];
}

/** 과제 목록 정렬: 안 한 것 먼저(마감 가까운 순), 한 것은 뒤로. 지난 지 7일 넘은 완료 과제는 숨긴다. */
export function sortAssignments(items: Assignment[], now: Date = new Date()): Assignment[] {
  return items
    .filter((a) => !(a.done && daysUntil(a.due_at, now) < -7))
    .sort((a, b) => {
      if (a.done !== b.done) {
        return a.done ? 1 : -1;
      }
      return a.due_at < b.due_at ? -1 : 1;
    });
}
