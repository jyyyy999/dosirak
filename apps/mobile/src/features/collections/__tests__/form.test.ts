import { WORKOUT_SPEC } from '../fixtures';
import {
  buildRecordData,
  changedKeys,
  formatSeoulDateTime,
  makeDraft,
  parseDateInput,
  parseDraftValue,
  parseDurationDraft,
  parseSeoulDateTime,
  toDraftValue,
} from '../form';
import { describeData } from '../schema';
import type { CollectionField } from '../types';

const field = (
  patch: Partial<CollectionField> & Pick<CollectionField, 'type'>,
): CollectionField => ({
  key: 'f',
  label: '필드',
  required: false,
  hidden: false,
  ...patch,
});

describe('type별 입력값 → 서버 값', () => {
  it.each<[CollectionField, Parameters<typeof parseDraftValue>[1], unknown]>([
    [field({ type: 'text' }), '  스쿼트 ', '스쿼트'],
    [field({ type: 'number' }), '62.5', 62.5],
    [field({ type: 'number' }), '-3', -3],
    [field({ type: 'number' }), '1,200', 1200],
    [field({ type: 'integer', unit: '원' }), '12,000', 12000],
    [field({ type: 'duration_min' }), '1:30', 90],
    [field({ type: 'duration_min' }), ':45', 45],
    [field({ type: 'duration_min' }), '2:', 120],
    [field({ type: 'bool' }), true, true],
    [field({ type: 'bool' }), false, false],
    [field({ type: 'date' }), '2026-12-1', '2026-12-01'],
    [field({ type: 'datetime' }), '2026-12-01 9:05', '2026-12-01T09:05:00+09:00'],
    [field({ type: 'select', options: ['상체', '하체'] }), '하체', '하체'],
    [field({ type: 'tags' }), [' 하체', '하체', '고강도 '], ['하체', '고강도']],
  ])('%#: %j', (f, draft, expected) => {
    expect(parseDraftValue(f, draft)).toEqual({ value: expected });
  });

  it.each<[CollectionField, Parameters<typeof parseDraftValue>[1], string]>([
    [field({ type: 'number' }), 'abc', '숫자로 입력해 주세요'],
    [field({ type: 'integer' }), '3.5', '정수로 입력해 주세요'],
    [field({ type: 'integer' }), '99999999999999999999', '너무 큰 숫자예요'],
    [field({ type: 'duration_min' }), '1:a', '시간과 분을 0 이상의 정수로 입력해 주세요'],
    [field({ type: 'date' }), '2026-02-30', '날짜를 2026-12-01 형식으로 입력해 주세요'],
    [field({ type: 'datetime' }), '2026-12-01 25:00', '2026-12-01 09:30 형식으로 입력해 주세요'],
    [field({ type: 'select', options: ['상체'] }), '전신', '선택지 중에서 골라 주세요'],
    [field({ type: 'tags', options: ['하체'] }), ['하체', '팔'], '선택지에 없는 태그예요: 팔'],
  ])('%#: 잘못된 값 %j → 오류', (f, draft, error) => {
    expect(parseDraftValue(f, draft)).toEqual({ error });
  });

  it('빈 값은 null', () => {
    expect(parseDraftValue(field({ type: 'text' }), '  ')).toEqual({ value: null });
    expect(parseDraftValue(field({ type: 'tags' }), [])).toEqual({ value: null });
    expect(parseDraftValue(field({ type: 'bool' }), null)).toEqual({ value: null });
    expect(parseDraftValue(field({ type: 'duration_min' }), ':')).toEqual({ value: null });
  });
});

describe('저장된 값 → 입력값', () => {
  it('type별로 입력 컴포넌트가 쓰는 형태로 바꾼다', () => {
    expect(toDraftValue(field({ type: 'duration_min' }), 95)).toBe('1:35');
    expect(toDraftValue(field({ type: 'number' }), 62.5)).toBe('62.5');
    expect(toDraftValue(field({ type: 'bool' }), false)).toBe(false);
    expect(toDraftValue(field({ type: 'datetime' }), '2026-12-01T00:30:00+00:00')).toBe(
      '2026-12-01 09:30',
    );
    expect(toDraftValue(field({ type: 'tags' }), undefined)).toEqual([]);
    expect(toDraftValue(field({ type: 'select', options: ['a'] }), undefined)).toBeNull();
  });

  it('makeDraft는 숨긴 필드를 넣지 않는다', () => {
    const draft = makeDraft(WORKOUT_SPEC, { exercise: '스쿼트', memo: '옛 메모', minutes: 30 });
    expect(draft).not.toHaveProperty('memo');
    expect(draft.exercise).toBe('스쿼트');
    expect(draft.minutes).toBe('0:30');
    expect(draft.done).toBeNull();
  });
});

describe('buildRecordData', () => {
  it('create: 빈 값은 빼고, 필수 빈 값은 오류', () => {
    const draft = makeDraft(WORKOUT_SPEC);
    expect(buildRecordData(WORKOUT_SPEC, draft)).toEqual({
      ok: false,
      errors: { exercise: '종목을(를) 입력해 주세요' },
    });
    draft.exercise = '스쿼트';
    draft.weight = '60';
    draft.part = '하체';
    expect(buildRecordData(WORKOUT_SPEC, draft)).toEqual({
      ok: true,
      data: { exercise: '스쿼트', weight: 60, part: '하체' },
    });
  });

  it('update: 비운 값은 null로 보내 지운다', () => {
    const draft = makeDraft(WORKOUT_SPEC, { exercise: '스쿼트', weight: 60 });
    draft.weight = '';
    const result = buildRecordData(WORKOUT_SPEC, draft, 'update');
    expect(result.ok && result.data.weight).toBeNull();
    expect(result.ok && result.data).not.toHaveProperty('memo');
  });

  it('계산 결과는 상세에 표시하고 수정 요청에서는 제외한다', () => {
    const spec = {
      ...WORKOUT_SPEC,
      fields: [
        ...WORKOUT_SPEC.fields,
        field({ key: 'volume', label: '볼륨', type: 'computed', formula: 'weight * reps' }),
      ],
    };
    const data = { exercise: '스쿼트', volume: 120 };
    expect(describeData(spec, data)).toContainEqual({ key: 'volume', label: '볼륨', value: '120' });
    const draft = makeDraft(spec, data);
    expect(draft).not.toHaveProperty('volume');
    const result = buildRecordData(spec, { ...draft, volume: '123' }, 'update');
    expect(result.ok).toBe(true);
    expect(result.ok && result.data).not.toHaveProperty('volume');
  });

  it('필드별 오류를 모은다', () => {
    const draft = makeDraft(WORKOUT_SPEC, { exercise: '스쿼트' });
    draft.weight = 'abc';
    draft.reps = '1.5';
    const result = buildRecordData(WORKOUT_SPEC, draft);
    expect(result).toEqual({
      ok: false,
      errors: { weight: '숫자로 입력해 주세요', reps: '정수로 입력해 주세요' },
    });
  });

  it('changedKeys는 바뀐 입력만', () => {
    const before = makeDraft(WORKOUT_SPEC, { exercise: '스쿼트', tags: ['a'] });
    const after = { ...before, weight: '60', tags: ['a'] };
    expect(changedKeys(before, after)).toEqual(['weight']);
  });
});

describe('날짜·시간 입력', () => {
  it('parseDateInput', () => {
    expect(parseDateInput('2026-1-5')).toBe('2026-01-05');
    expect(parseDateInput('2026/01/05')).toBeNull();
  });

  it('parseSeoulDateTime ↔ formatSeoulDateTime', () => {
    expect(parseSeoulDateTime('2026.12.01 23:59')).toBe('2026-12-01T23:59:00+09:00');
    expect(formatSeoulDateTime('2026-11-30T15:00:00Z')).toBe('2026-12-01 00:00');
    expect(parseSeoulDateTime('오늘')).toBeNull();
  });

  it('parseDurationDraft', () => {
    expect(parseDurationDraft('')).toBeNull();
    expect(parseDurationDraft('0:0')).toBe(0);
    expect(Number.isNaN(parseDurationDraft('-1:0'))).toBe(true);
  });
});
