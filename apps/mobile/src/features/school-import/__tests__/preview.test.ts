import { parsePageMessage } from '@/features/school-import/message';
import {
  deadlineOf,
  defaultSelection,
  detailKindLabel,
  formatDue,
  keyFields,
  savedMessage,
  toImportRequest,
  visibleFields,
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

describe('과제 상세', () => {
  const detail = {
    kind: 'report',
    fields: [
      { label: '제목', value: '가상 보고서' },
      { label: '배점', value: '20' },
      { label: '제출방식', value: '파일 제출' },
    ],
    description: '첫 줄\n\n  둘째   줄  ',
    attachments: ['가짜_양식.hwp', '가짜_양식.hwp', '  '],
    submittedAt: '2026-12-05T15:20:00+09:00',
  };

  it('상세 메시지를 검증한다(줄바꿈 유지, 개수·길이 제한)', () => {
    const message = parsePageMessage(JSON.stringify({ type: 'detail', index: 2, detail }));
    expect(message).toEqual({
      type: 'detail',
      index: 2,
      detail: {
        kind: 'report',
        fields: detail.fields,
        description: '첫 줄\n\n둘째 줄',
        attachments: ['가짜_양식.hwp'],
        submittedAt: '2026-12-05T15:20:00+09:00',
      },
    });
    const big = {
      ...detail,
      fields: Array.from({ length: 20 }, () => ({ label: '항목', value: '가'.repeat(300) })),
      description: '나'.repeat(5000),
      attachments: Array.from({ length: 20 }, (_, i) => `파일${i}.pdf`),
      submittedAt: '2026-12-05T15:20:00Z',
    };
    const parsed = parsePageMessage(JSON.stringify({ type: 'detail', index: 0, detail: big }));
    if (parsed?.type !== 'detail' || !parsed.detail) throw new Error('detail');
    expect(parsed.detail.fields).toHaveLength(12);
    expect(parsed.detail.fields[0]!.value).toHaveLength(200);
    expect(parsed.detail.description).toHaveLength(4000);
    expect(parsed.detail.attachments).toHaveLength(10);
    expect(parsed.detail.submittedAt).toBeUndefined(); // 서울 시간대가 아님
  });

  it('이상한 상세는 null, 번호가 없으면 메시지를 버린다', () => {
    const bad = (d: unknown) =>
      parsePageMessage(JSON.stringify({ type: 'detail', index: 1, detail: d }));
    expect(bad(null)).toEqual({ type: 'detail', index: 1, detail: null });
    expect(bad({ ...detail, kind: 'quiz' })).toEqual({ type: 'detail', index: 1, detail: null });
    expect(parsePageMessage(JSON.stringify({ type: 'detail', detail }))).toBeNull();
    expect(parsePageMessage(JSON.stringify({ type: 'detail', index: -1, detail }))).toBeNull();
  });

  it('목록 항목의 달·링크 번호를 남긴다', () => {
    const data = JSON.stringify({
      type: 'result',
      pages: 1,
      skipped: 0,
      items: [
        { ...task(), page: 0, linkIndex: 3 },
        { ...task(), page: 'x', linkIndex: 1.5 },
      ],
    });
    const message = parsePageMessage(data);
    if (message?.type !== 'result') throw new Error('result');
    expect(message.items[0]).toMatchObject({ page: 0, linkIndex: 3 });
    expect(message.items[1]!.page).toBeUndefined();
    expect(message.items[1]!.linkIndex).toBeUndefined();
  });

  it('저장 요청에 상세와 출처를 담는다', () => {
    const parsed = parsePageMessage(JSON.stringify({ type: 'detail', index: 0, detail }));
    if (parsed?.type !== 'detail' || !parsed.detail) throw new Error('detail');
    const request = toImportRequest(
      [task({ status: '제출', detail: parsed.detail }), task({ title: '상세 없음' })],
      'syu-eclass',
    );
    expect(request.items[0]).toEqual({
      title: '가상 보고서',
      course_name: '가상경영론',
      section: '901-01',
      due_at: '2026-12-06T23:59:00+09:00',
      done: true,
      source: 'syu-eclass',
      kind: 'report',
      description: '첫 줄\n\n둘째 줄',
      details_json: { fields: detail.fields, attachments: ['가짜_양식.hwp'] },
      submitted_at: '2026-12-05T15:20:00+09:00',
    });
    expect(request.items[1]).toEqual({
      title: '상세 없음',
      course_name: '가상경영론',
      section: '901-01',
      due_at: '2026-12-06T23:59:00+09:00',
      done: false,
      source: 'syu-eclass',
    });
  });

  it('표시용: 제목 항목은 빼고, 펼치면 배점·제출방식을 먼저 보여 준다', () => {
    expect(visibleFields(detail.fields).map((f) => f.label)).toEqual(['배점', '제출방식']);
    expect(visibleFields(null)).toEqual([]);
    expect(keyFields({ ...detail, kind: 'report' }).map((f) => f.label)).toEqual([
      '배점',
      '제출방식',
    ]);
    expect(detailKindLabel('project')).toBe('팀 프로젝트');
    expect(detailKindLabel(null)).toBeNull();
    expect(savedMessage(0, 2, 1)).toBe(
      '새로 넣은 과제가 없어요. 이미 있는 2개는 건너뛰었어요. 그중 1개는 과제 내용을 채웠어요',
    );
  });
});
