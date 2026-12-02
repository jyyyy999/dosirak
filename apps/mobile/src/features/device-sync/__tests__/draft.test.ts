import { draftHash, draftStartMs, parseWhen, recordToDraft, valueText } from '../draft';
import { CAL_MAPPING, REM_MAPPING, record, resolved } from '../testFixtures';

describe('parseWhen', () => {
  it('날짜는 종일, 시각은 UTC ISO로 바꾼다', () => {
    expect(parseWhen('2026-12-24')).toEqual({ allDay: true, value: '2026-12-24' });
    expect(parseWhen('2026-12-24T19:00:00+09:00')).toEqual({
      allDay: false,
      value: '2026-12-24T10:00:00.000Z',
    });
    expect(parseWhen('내일')).toBeNull();
    expect(parseWhen(null)).toBeNull();
    expect(parseWhen(3)).toBeNull();
  });
});

describe('valueText', () => {
  it('값 타입별로 문자열을 만든다', () => {
    expect(valueText(' 장보기 ')).toBe('장보기');
    expect(valueText(3)).toBe('3');
    expect(valueText(true)).toBe('예');
    expect(valueText(['a', 'b'])).toBe('a, b');
    expect(valueText(null)).toBe('');
    expect(valueText({ x: 1 })).toBe('');
  });
});

describe('recordToDraft', () => {
  it('시각 일정: 종료 필드가 있으면 그 시각, 메모·딥링크 포함', () => {
    const draft = recordToDraft(
      record(1, {
        title: '치과',
        due: '2026-12-24T10:00:00Z',
        until: '2026-12-24T11:30:00Z',
        memo: '사랑니',
      }),
      resolved(),
    );
    expect(draft).toEqual({
      target: 'calendar',
      title: '치과',
      start: '2026-12-24T10:00:00.000Z',
      end: '2026-12-24T11:30:00.000Z',
      allDay: false,
      notes: '사랑니',
      url: 'dosirak://collections/7/records/1',
      completed: null,
    });
  });

  it('종료가 없거나 시작보다 앞이면 1시간 일정', () => {
    const r = resolved();
    const noEnd = recordToDraft(record(1, { title: 'a', due: '2026-12-24T10:00:00Z' }), r);
    expect(noEnd?.end).toBe('2026-12-24T11:00:00.000Z');
    const backwards = recordToDraft(
      record(1, { title: 'a', due: '2026-12-24T10:00:00Z', until: '2026-12-24T09:00:00Z' }),
      r,
    );
    expect(backwards?.end).toBe('2026-12-24T11:00:00.000Z');
  });

  it('날짜 필드면 종일 일정이고 끝은 다음 날(종료 날짜 포함)', () => {
    const r = resolved({ ...CAL_MAPPING, start_field: 'day', end_field: 'last_day' });
    expect(recordToDraft(record(1, { title: '여행', day: '2026-12-24' }), r)).toMatchObject({
      allDay: true,
      start: '2026-12-24',
      end: '2026-12-25',
    });
    expect(
      recordToDraft(record(1, { title: '여행', day: '2026-12-24', last_day: '2026-12-26' }), r),
    ).toMatchObject({ start: '2026-12-24', end: '2026-12-27' });
  });

  it('시작 값이 없으면 내보내지 않고, 제목이 비면 컬렉션 이름을 쓴다', () => {
    expect(recordToDraft(record(1, { title: '날짜 없음' }), resolved())).toBeNull();
    expect(recordToDraft(record(1, { due: '2026-12-24T10:00:00Z' }), resolved())?.title).toBe(
      '할 일',
    );
  });

  it('미리알림: 끝이 없고 done_field 값을 completed로', () => {
    const r = resolved(REM_MAPPING);
    expect(
      recordToDraft(record(2, { title: '보고서', due: '2026-12-24T10:00:00Z', done: true }), r),
    ).toMatchObject({ target: 'reminders', end: null, completed: true });
    expect(
      recordToDraft(record(2, { title: '보고서', due: '2026-12-24T10:00:00Z' }), r)?.completed,
    ).toBe(false);
    const noDone = resolved({ ...REM_MAPPING, done_field: null });
    expect(
      recordToDraft(record(2, { title: '보고서', due: '2026-12-24T10:00:00Z' }), noDone)?.completed,
    ).toBeNull();
  });
});

describe('draftHash / draftStartMs', () => {
  it('내용이 같으면 같은 해시, 바뀌면 다른 해시', () => {
    const r = resolved();
    const a = recordToDraft(record(1, { title: 'a', due: '2026-12-24T10:00:00Z' }), r)!;
    const b = recordToDraft(record(1, { title: 'a', due: '2026-12-24T19:00:00+09:00' }), r)!;
    const c = recordToDraft(record(1, { title: 'b', due: '2026-12-24T10:00:00Z' }), r)!;
    expect(draftHash(a)).toBe(draftHash(b));
    expect(draftHash(a)).not.toBe(draftHash(c));
  });

  it('종일 항목 시작은 서울 0시', () => {
    expect(draftStartMs({ start: '2026-12-24', allDay: true })).toBe(
      Date.parse('2026-12-23T15:00:00Z'),
    );
  });
});
