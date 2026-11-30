import type { Assignment, Course } from '@/features/types';

import { blockPosition, gridRange, sortAssignments } from '../timetable';

const course = (weekday: number, start: string, end: string): Course => ({
  id: weekday,
  name: '수업',
  weekday,
  start_time: start,
  end_time: end,
  room: null,
  notify_before_min: 10,
});

describe('gridRange', () => {
  it('기본 9~18시 월~금, 범위 밖 수업이 있으면 넓힌다', () => {
    expect(gridRange([])).toEqual({ startHour: 9, endHour: 18, days: [0, 1, 2, 3, 4] });
    expect(gridRange([course(5, '08:30:00', '19:10:00')])).toEqual({
      startHour: 8,
      endHour: 20,
      days: [0, 1, 2, 3, 4, 5],
    });
  });

  it('블록 위치는 시작 시각 기준', () => {
    expect(blockPosition(course(0, '10:30:00', '12:00:00'), 9, 48)).toEqual({
      top: 72,
      height: 72,
    });
  });
});

describe('sortAssignments', () => {
  it('안 한 과제를 마감순으로 먼저, 오래된 완료 과제는 숨긴다', () => {
    const now = new Date('2026-11-30T03:00:00Z');
    const a = (id: number, due_at: string, done: boolean): Assignment => ({
      id,
      course_id: null,
      title: String(id),
      due_at,
      done,
    });
    const sorted = sortAssignments(
      [
        a(1, '2026-12-05T00:00:00Z', false),
        a(2, '2026-12-01T00:00:00Z', true),
        a(3, '2026-12-02T00:00:00Z', false),
        a(4, '2026-11-01T00:00:00Z', true),
      ],
      now,
    );
    expect(sorted.map((x) => x.id)).toEqual([3, 1, 2]);
  });
});
