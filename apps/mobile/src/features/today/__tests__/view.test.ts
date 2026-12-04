import type { TodayItem } from '../api';
import {
  checkAction,
  clockOf,
  dateTitle,
  isEmptyDay,
  parseClock,
  snoozeAction,
  sourceLabel,
} from '../view';

const item = (over: Partial<TodayItem> = {}): TodayItem => ({
  id: 'record:1:2',
  time: '2026-12-07T09:00:00Z',
  kind: 'follow_up',
  title: '보고서',
  subtitle: '',
  source: {
    lunchbox: { id: 1, name: '학교' },
    agent: { id: 2, name: '할 일' },
    collection: { id: 1, name: '할 일' },
  },
  actions: [
    { id: 'done', label: '완료' },
    { id: 'snooze', label: '미루기' },
  ],
  done: false,
  past: false,
  now: false,
  overdue: false,
  ...over,
});

describe('오늘 표시 규칙', () => {
  it('날짜 제목과 서울 시각', () => {
    expect(dateTitle('2026-12-07')).toBe('12월 7일 월요일');
    expect(dateTitle('2026-12-13')).toBe('12월 13일 일요일');
    expect(clockOf('2026-12-07T09:00:00Z')).toBe('18:00');
    expect(clockOf('2026-12-06T15:05:00Z')).toBe('00:05');
  });

  it('출처는 도시락 · 반찬', () => {
    expect(sourceLabel(item().source)).toBe('학교 · 할 일');
    expect(sourceLabel({ lunchbox: null, agent: { id: 1, name: '수업 알림' } })).toBe('수업 알림');
    expect(sourceLabel({})).toBe('');
  });

  it('체크 버튼: 완료·기록 버튼, 완료한 항목은 완료 취소', () => {
    expect(checkAction(item())?.id).toBe('done');
    expect(snoozeAction(item())?.id).toBe('snooze');
    const done = item({ done: true, actions: [{ id: 'undo', label: '완료 취소' }] });
    expect(checkAction(done)?.id).toBe('undo');
    expect(snoozeAction(done)).toBeNull();
    expect(checkAction(item({ actions: [{ id: 'drank', label: '마셨어요' }] }))?.id).toBe('drank');
    expect(checkAction(item({ actions: [{ id: 'snooze', label: '미루기' }] }))).toBeNull();
    expect(checkAction(item({ actions: [] }))).toBeNull();
  });

  it('빈 날', () => {
    expect(isEmptyDay({ timeline: [], anytime: [] })).toBe(true);
    expect(isEmptyDay({ timeline: [], anytime: [1] })).toBe(false);
  });

  it('브리핑 시각 입력', () => {
    expect(parseClock('8:05')).toBe('08:05');
    expect(parseClock('2130')).toBe('21:30');
    expect(parseClock('  ')).toBeNull();
    expect(parseClock('24:00')).toBeUndefined();
    expect(parseClock('아침')).toBeUndefined();
  });
});
