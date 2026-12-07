import type { Assignment } from '@/features/types';

import { groupDeadlines, openAssignmentCount, remainingText } from '../assignments';
import { matchesQuery } from '../search';

const a = (id: number, due_at: string, done = false): Assignment => ({
  id,
  course_id: null,
  title: `과제 ${id}`,
  due_at,
  done,
});

// 2026-12-07 10:00 (서울)
const NOW = new Date('2026-12-07T01:00:00Z');

describe('과제 마감 묶기', () => {
  it('서울 날짜로 오늘 마감과 다가오는 마감을 나누고, 지난 미제출은 따로 둔다', () => {
    const items = [
      a(1, '2026-12-08T14:59:00Z'), // 12/8 23:59
      a(2, '2026-12-07T14:59:00Z'), // 오늘 23:59
      a(3, '2026-12-06T14:59:00Z'), // 어제, 안 냄
      a(4, '2026-12-06T14:59:00Z', true), // 어제, 냄 → 숨김
      a(5, '2026-12-07T15:30:00Z'), // 서울 12/8 00:30 → 다가오는
      a(6, '2026-12-07T05:00:00Z', true), // 오늘, 냄
    ];
    const g = groupDeadlines(items, NOW);
    expect(g.today.map((x) => x.id)).toEqual([6, 2]);
    expect(g.upcoming.map((x) => x.id)).toEqual([5, 1]);
    expect(g.overdue.map((x) => x.id)).toEqual([3]);
  });

  it('남은 과제 수는 안 냈고 마감이 지나지 않은 것만 센다', () => {
    expect(
      openAssignmentCount(
        [
          a(1, '2026-12-08T00:00:00Z'),
          a(2, '2026-12-06T00:00:00Z'),
          a(3, '2026-12-09T00:00:00Z', true),
        ],
        NOW,
      ),
    ).toBe(1);
  });

  it('남은 시간을 일·시간·분으로 짧게 말한다', () => {
    expect(remainingText('2026-12-07T04:00:00Z', NOW)).toBe('3시간 남음');
    expect(remainingText('2026-12-09T06:00:00Z', NOW)).toBe('2일 5시간 남음');
    expect(remainingText('2026-12-09T01:00:00Z', NOW)).toBe('2일 남음');
    expect(remainingText('2026-12-07T01:20:00Z', NOW)).toBe('20분 남음');
    expect(remainingText('2026-12-07T00:00:00Z', NOW)).toBe('마감 지남');
  });
});

describe('목록 검색', () => {
  it('공백·대소문자를 무시하고, 빈 검색어는 모두 통과', () => {
    expect(matchesQuery('수업 시간표', '시간 표')).toBe(true);
    expect(matchesQuery('e-Class 과제', 'ECLASS')).toBe(false);
    expect(matchesQuery('e-Class 과제', 'e-class')).toBe(true);
    expect(matchesQuery('지출', '')).toBe(true);
    expect(matchesQuery('지출', '과제')).toBe(false);
  });
});
