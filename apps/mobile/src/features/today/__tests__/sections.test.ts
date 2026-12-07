import type { TodayItem } from '../api';
import {
  classSubtitle,
  isUnsubmitted,
  laterClassCount,
  nextClass,
  spentOn,
  todoItems,
  todoSubtitle,
  untilLabel,
} from '../sections';

const item = (over: Partial<TodayItem>): TodayItem => ({
  id: 'x',
  time: null,
  kind: 'follow_up',
  title: '항목',
  subtitle: '',
  source: {},
  actions: [],
  done: false,
  past: false,
  now: false,
  overdue: false,
  ...over,
});

// 2026-12-07 월요일 Asia/Seoul. 10:00 KST = 01:00Z
const now = new Date('2026-12-07T01:00:00Z');
const morning = item({
  id: 'class:1',
  kind: 'class',
  title: '자료구조',
  time: '2026-12-07T00:00:00Z',
  past: true,
});
const noon = item({
  id: 'class:2',
  kind: 'class',
  title: '운영체제',
  time: '2026-12-07T03:00:00Z',
  end_time: '2026-12-07T04:15:00Z',
  subtitle: '공학관 301',
});
const evening = item({ id: 'class:3', kind: 'class', title: '영어', time: '2026-12-07T09:00:00Z' });
const todo = item({ id: 'record:1', title: '과제 제출', time: '2026-12-07T02:00:00Z' });
const late = item({ id: 'record:2', title: '어제 숙제', overdue: true, subtitle: '기한 지남' });

describe('다음 수업', () => {
  it('지난 수업은 건너뛰고 아직 시작 안 한 첫 수업을 고른다', () => {
    const day = { timeline: [morning, todo, noon, evening], anytime: [] };
    expect(nextClass(day, now)?.id).toBe('class:2');
    expect(laterClassCount(day, noon)).toBe(1);
  });

  it('진행 중인 수업이 있으면 그걸 고른다', () => {
    const running = { ...morning, past: false, now: true };
    expect(nextClass({ timeline: [running, noon], anytime: [] }, now)?.id).toBe('class:1');
  });

  it('남은 수업이 없으면 null', () => {
    expect(nextClass({ timeline: [morning, todo], anytime: [] }, now)).toBeNull();
    expect(laterClassCount({ timeline: [], anytime: [] }, null)).toBe(0);
  });

  it('보조 줄은 강의실과 끝나는 시각', () => {
    expect(classSubtitle(noon)).toBe('공학관 301 · 13:15까지');
    expect(classSubtitle({ ...noon, subtitle: '', end_time: null })).toBe('');
  });

  it('남은 시간을 분·시간으로 말한다', () => {
    expect(untilLabel('2026-12-07T01:25:00Z', now)).toBe('25분 뒤');
    expect(untilLabel('2026-12-07T02:20:00Z', now)).toBe('1시간 20분 뒤');
    expect(untilLabel('2026-12-07T03:00:00Z', now)).toBe('2시간 뒤');
    expect(untilLabel('2026-12-07T00:59:00Z', now)).toBe('곧');
  });
});

describe('오늘 할 일', () => {
  it('수업을 빼고 시간순 다음에 오늘 중 항목을 둔다', () => {
    const list = todoItems({ timeline: [morning, todo, noon], anytime: [late] });
    expect(list.map((i) => i.id)).toEqual(['record:1', 'record:2']);
  });

  it('보조 줄: 설명이나 출처 · 시각 · 알림, 과제는 마감', () => {
    const sourced = {
      ...todo,
      source: { lunchbox: { id: 1, name: '학교' }, agent: { id: 2, name: '할 일' } },
      reminders: [{ id: 'r', time: '2026-12-07T01:30:00Z' }],
    };
    expect(todoSubtitle(sourced, '2026-12-07')).toBe('학교 · 할 일 · 11:00 · 알림 10:30');
    const homework = item({
      kind: 'assignment',
      title: '레포트',
      subtitle: '자료구조',
      time: '2026-12-07T14:59:00Z',
    });
    expect(todoSubtitle(homework, '2026-12-07')).toBe('자료구조 · 23:59 마감');
    expect(todoSubtitle(late, '2026-12-07')).toBe('기한 지남');
  });

  it('안 낸 과제만 미제출', () => {
    expect(isUnsubmitted(item({ kind: 'assignment' }))).toBe(true);
    expect(isUnsubmitted(item({ kind: 'assignment', done: true }))).toBe(false);
    expect(isUnsubmitted(todo)).toBe(false);
  });
});

describe('오늘 쓴 돈', () => {
  it('서울 날짜로 오늘 거래만 더하고 취소는 뺀다', () => {
    const rows = [
      { occurred_at: '2026-12-06T15:30:00Z', amount: 4500 }, // 12월 7일 00:30
      { occurred_at: '2026-12-07T03:00:00Z', amount: 12000 },
      { occurred_at: '2026-12-07T05:00:00Z', amount: -2000 },
      { occurred_at: '2026-12-06T14:59:00Z', amount: 9900 }, // 12월 6일 23:59
    ];
    expect(spentOn(rows, '2026-12-07')).toBe(14500);
  });
});
