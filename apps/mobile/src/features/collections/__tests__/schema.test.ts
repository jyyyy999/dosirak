import { record, WORKOUT_SPEC } from '../fixtures';
import {
  briefSummaryLine,
  defaultPeriod,
  describeData,
  describeField,
  formatDuration,
  formatFieldValue,
  formatShortValue,
  formatSummaryValue,
  groupRecordsByDate,
  hasBriefSummary,
  primaryField,
  recordView,
  summaryPeriods,
  visibleFields,
} from '../schema';
import type { CollectionField, CollectionSpec } from '../types';

const field = (
  patch: Partial<CollectionField> & Pick<CollectionField, 'type'>,
): CollectionField => ({
  key: 'f',
  label: '필드',
  required: false,
  hidden: false,
  ...patch,
});

describe('스키마 → 화면 필드', () => {
  it('숨긴 필드는 화면에서 뺀다', () => {
    const keys = visibleFields(WORKOUT_SPEC).map((f) => f.key);
    expect(keys).not.toContain('memo');
    expect(keys).toEqual(['exercise', 'weight', 'reps', 'minutes', 'done', 'part', 'tags']);
  });

  it('primary_field를 제목 필드로 쓰고, 숨겨졌으면 보이는 텍스트·선택 필드로 대신한다', () => {
    expect(primaryField(WORKOUT_SPEC)?.key).toBe('exercise');
    const hiddenPrimary: CollectionSpec = {
      ...WORKOUT_SPEC,
      fields: WORKOUT_SPEC.fields.map((f) => (f.key === 'exercise' ? { ...f, hidden: true } : f)),
    };
    expect(primaryField(hiddenPrimary)?.key).toBe('part');
    const numbersOnly: CollectionSpec = {
      key: 'w',
      name: '체중',
      fields: [field({ key: 'kg', type: 'number' })],
      display: { primary_field: null, summaries: [] },
    };
    expect(primaryField(numbersOnly)?.key).toBe('kg');
  });
});

describe('값 표시', () => {
  it.each([
    [field({ type: 'text' }), '스쿼트', '스쿼트'],
    [field({ type: 'number', unit: 'kg' }), 62.5, '62.5kg'],
    [field({ type: 'number' }), 1234.567, '1,234.57'],
    [field({ type: 'integer', unit: '원' }), 12000, '12,000원'],
    [field({ type: 'integer', unit: '회' }), 12, '12회'],
    [field({ type: 'duration_min' }), 90, '1시간 30분'],
    [field({ type: 'duration_min' }), 45, '45분'],
    [field({ type: 'bool' }), true, '예'],
    [field({ type: 'bool' }), false, '아니오'],
    [field({ type: 'date' }), '2026-12-01', '12월 1일 (화)'],
    [field({ type: 'datetime' }), '2026-12-01T00:30:00+00:00', '12월 1일 (화) 09:30'],
    [field({ type: 'select', options: ['상체'] }), '상체', '상체'],
    [field({ type: 'tags' }), ['하체', '고강도'], '#하체 #고강도'],
  ])('%#: %j의 값 %j → %s', (f, value, expected) => {
    expect(formatFieldValue(f, value)).toBe(expected);
  });

  it('빈 값은 null', () => {
    expect(formatFieldValue(field({ type: 'text' }), undefined)).toBeNull();
    expect(formatFieldValue(field({ type: 'text' }), '')).toBeNull();
    expect(formatFieldValue(field({ type: 'tags' }), [])).toBeNull();
  });

  it('formatDuration: 시간만 있으면 분을 생략한다', () => {
    expect(formatDuration(120)).toBe('2시간');
    expect(formatDuration(0)).toBe('0분');
  });

  it('describeData는 보이는 필드만 라벨과 함께', () => {
    const rows = describeData(WORKOUT_SPEC, { exercise: '런지', memo: '옛 메모', minutes: 30 });
    expect(rows.map((r) => r.key)).not.toContain('memo');
    expect(rows.find((r) => r.key === 'minutes')).toEqual({
      key: 'minutes',
      label: '운동 시간',
      value: '30분',
    });
    expect(rows.find((r) => r.key === 'weight')?.value).toBeNull();
  });
});

describe('기록 리스트', () => {
  it('제목은 primary_field, 부제는 나머지 값 3개까지, 숨긴 필드는 빼고 시간은 한국 시간', () => {
    const view = recordView(
      WORKOUT_SPEC,
      record(1, '2026-12-01T00:05:00Z', {
        exercise: '스쿼트',
        weight: 60,
        reps: 5,
        minutes: 30,
        done: true,
        memo: '안 보임',
      }),
    );
    expect(view).toEqual({ id: 1, title: '스쿼트', subtitle: '60kg · 5회 · 30분', time: '09:05' });
  });

  it('제목 값이 없으면 (내용 없음)', () => {
    expect(recordView(WORKOUT_SPEC, record(2, '2026-12-01T00:00:00Z', {})).title).toBe(
      '(내용 없음)',
    );
  });

  it('Asia/Seoul 날짜로 묶고 최신순으로 정렬한다', () => {
    const now = new Date('2026-12-01T03:00:00Z'); // 12월 1일 12시(KST)
    const sections = groupRecordsByDate(
      WORKOUT_SPEC,
      [
        record(1, '2026-11-29T10:00:00Z', { exercise: 'A' }), // 11/29 19시
        record(2, '2026-11-30T16:00:00Z', { exercise: 'B' }), // 12/1 01시
        record(3, '2026-11-30T14:00:00Z', { exercise: 'C' }), // 11/30 23시
        record(4, '2026-12-01T01:00:00Z', { exercise: 'D' }), // 12/1 10시
      ],
      now,
    );
    expect(sections.map((s) => s.key)).toEqual(['2026-12-01', '2026-11-30', '2026-11-29']);
    expect(sections[0]?.title).toBe('오늘 · 12월 1일 (화)');
    expect(sections[1]?.title).toBe('어제 · 11월 30일 (월)');
    expect(sections[0]?.items.map((i) => i.title)).toEqual(['D', 'B']);
  });
});

describe('요약', () => {
  it('요약 기간은 일→주→월 순, 기본은 주간', () => {
    expect(summaryPeriods(WORKOUT_SPEC)).toEqual(['day', 'week']);
    expect(defaultPeriod(WORKOUT_SPEC)).toBe('week');
    const monthOnly = {
      ...WORKOUT_SPEC,
      display: { summaries: [{ agg: 'count' as const, period: 'month' as const, label: '월' }] },
    };
    expect(defaultPeriod(monthOnly)).toBe('month');
    expect(defaultPeriod({ ...WORKOUT_SPEC, display: { summaries: [] } })).toBeNull();
  });

  it('요약 값은 필드 type·unit으로 표시한다', () => {
    const base = { unit: null };
    expect(
      formatSummaryValue({ ...base, agg: 'sum', field: 'minutes', value: 150 }, WORKOUT_SPEC),
    ).toBe('2시간 30분');
    expect(
      formatSummaryValue({ agg: 'max', field: 'weight', value: 80, unit: 'kg' }, WORKOUT_SPEC),
    ).toBe('80kg');
    expect(formatSummaryValue({ ...base, agg: 'count', field: null, value: 3 }, WORKOUT_SPEC)).toBe(
      '3개',
    );
    expect(
      formatSummaryValue({ ...base, agg: 'avg', field: 'weight', value: null }, WORKOUT_SPEC),
    ).toBe('-');
  });

  it('축 라벨은 짧게', () => {
    const minutes = WORKOUT_SPEC.fields[3];
    expect(formatShortValue(90, 'sum', minutes)).toBe('1.5h');
    expect(formatShortValue(30, 'sum', minutes)).toBe('30m');
    expect(formatShortValue(3, 'count', minutes)).toBe('3');
    expect(formatShortValue(25000, 'sum')).toBe('2.5만');
  });

  it('홈 한 줄은 오늘·이번 주 요약을 하나씩', () => {
    const items = [
      {
        label: '이번 주 운동',
        agg: 'sum' as const,
        field: 'minutes',
        value: 95,
        unit: null,
        period: 'week' as const,
      },
      {
        label: '오늘 기록',
        agg: 'count' as const,
        field: null,
        value: 2,
        unit: null,
        period: 'day' as const,
      },
      {
        label: '최고 무게',
        agg: 'max' as const,
        field: 'weight',
        value: 80,
        unit: 'kg',
        period: 'week' as const,
      },
    ];
    expect(briefSummaryLine(WORKOUT_SPEC, items)).toBe('오늘 기록 2개 · 이번 주 운동 1시간 35분');
    expect(briefSummaryLine(WORKOUT_SPEC, [])).toBeNull();
    expect(hasBriefSummary(WORKOUT_SPEC)).toBe(true);
    expect(hasBriefSummary({ ...WORKOUT_SPEC, display: { summaries: [] } })).toBe(false);
  });

  it('설정 카드의 필드 설명', () => {
    expect(describeField(WORKOUT_SPEC.fields[0]!)).toBe('텍스트 · 필수');
    expect(describeField(WORKOUT_SPEC.fields[1]!)).toBe('숫자 · kg');
    expect(describeField(WORKOUT_SPEC.fields[5]!)).toBe('선택 · 상체/하체/유산소');
  });
});
