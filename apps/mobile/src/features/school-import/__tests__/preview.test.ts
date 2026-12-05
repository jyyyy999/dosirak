import { parsePageMessage } from '@/features/school-import/message';
import {
  deadlineOf,
  defaultSelection,
  formatDue,
  savedMessage,
  toImportRequest,
} from '@/features/school-import/preview';
import type { ImportItem } from '@/features/school-import/types';

const NOW = new Date('2026-12-05T03:00:00Z'); // 서울 12:00

const task = (over: Partial<ImportItem> = {}): ImportItem => ({
  title: '가상 보고서',
  courseName: '가상경영론',
  section: '901-01',
  dueAt: '2026-12-06T23:59:00+09:00',
  allDay: false,
  status: '미제출',
  kind: 'assignment',
  ...over,
});

describe('parsePageMessage', () => {
  it('결과를 검증하고 이상한 항목은 건너뛴 개수에 더한다', () => {
    const data = JSON.stringify({
      type: 'result',
      pages: 2,
      skipped: 1,
      items: [
        task(),
        { ...task(), title: '  ' },
        { ...task(), dueAt: '2026-12-06T23:59:00Z' }, // 서울 시간대가 아님
        { ...task(), kind: 'quiz' },
        { ...task(), status: '알 수 없음', courseName: 7 },
        'garbage',
      ],
    });
    const message = parsePageMessage(data);
    expect(message).toEqual({
      type: 'result',
      pages: 2,
      skipped: 5,
      items: [
        task(),
        {
          title: '가상 보고서',
          section: '901-01',
          dueAt: '2026-12-06T23:59:00+09:00',
          allDay: false,
          kind: 'assignment',
        },
      ],
    });
  });

  it('not-ready·error·깨진 메시지', () => {
    expect(parsePageMessage('{"type":"not-ready"}')).toEqual({ type: 'not-ready' });
    expect(parsePageMessage('{"type":"error","reason":"list-not-found"}')).toEqual({
      type: 'error',
      reason: 'list-not-found',
    });
    expect(parsePageMessage('{"type":"error"}')).toEqual({ type: 'error', reason: 'unknown' });
    expect(parsePageMessage('not json')).toBeNull();
    expect(parsePageMessage('{"type":"result"}')).toBeNull();
    expect(parsePageMessage('null')).toBeNull();
  });

  it('항목은 최대 200개까지만 받는다', () => {
    const items = Array.from({ length: 250 }, (_, i) => task({ title: `과제 ${i}` }));
    const message = parsePageMessage(JSON.stringify({ type: 'result', items, skipped: 0 }));
    expect(message?.type === 'result' && message.items.length).toBe(200);
  });
});

describe('미리보기', () => {
  it('아직 안 낸, 마감 전 과제만 처음에 체크한다', () => {
    const items = [
      task(),
      task({ status: '제출' }),
      task({ dueAt: '2026-12-05T11:00:00+09:00' }), // 이미 지남
      task({ kind: 'academic', status: undefined }),
      task({ status: undefined }),
      task({ dueAt: '2026-12-05T00:00:00+09:00', allDay: true }), // 오늘 하루 종일 → 23:59 마감
    ];
    expect([...defaultSelection(items, NOW)]).toEqual([0, 4, 5]);
  });

  it('날짜만 있으면 그날 23:59 마감으로 저장하고, 제출한 과제는 완료로', () => {
    const allDay = task({ dueAt: '2026-12-11T00:00:00+09:00', allDay: true, status: '제출' });
    expect(deadlineOf(allDay)).toBe('2026-12-11T23:59:00+09:00');
    expect(
      toImportRequest([task(), allDay, task({ courseName: undefined, section: undefined })]),
    ).toEqual({
      items: [
        {
          title: '가상 보고서',
          course_name: '가상경영론',
          section: '901-01',
          due_at: '2026-12-06T23:59:00+09:00',
          done: false,
        },
        {
          title: '가상 보고서',
          course_name: '가상경영론',
          section: '901-01',
          due_at: '2026-12-11T23:59:00+09:00',
          done: true,
        },
        {
          title: '가상 보고서',
          course_name: null,
          section: null,
          due_at: '2026-12-06T23:59:00+09:00',
          done: false,
        },
      ],
    });
  });

  it('마감 표시와 저장 결과 문구', () => {
    expect(formatDue(task())).toBe('12월 6일 (일) 23:59');
    expect(formatDue(task({ dueAt: '2026-12-11T00:00:00+09:00', allDay: true }))).toBe(
      '12월 11일 (금)',
    );
    expect(savedMessage(3, 0)).toBe('3개를 넣었어요');
    expect(savedMessage(1, 2)).toBe('1개를 넣었어요. 이미 있는 2개는 건너뛰었어요');
    expect(savedMessage(0, 2)).toBe('새로 넣은 과제가 없어요. 이미 있는 2개는 건너뛰었어요');
  });
});
