import { buildChartSeries, chartBuckets, chartKind, MAX_BAR_POINTS } from '../chart';
import { WORKOUT_SPEC } from '../fixtures';
import type { CollectionSummaryOut } from '../types';

const NOW = new Date('2026-12-02T03:00:00Z'); // 12월 2일 수요일 12시(KST)

describe('차트 종류 자동 선택', () => {
  it('합계·개수는 막대, 평균·최대·최소는 라인', () => {
    expect(chartKind('sum', 7)).toBe('bar');
    expect(chartKind('count', 8)).toBe('bar');
    expect(chartKind('avg', 7)).toBe('line');
    expect(chartKind('max', 6)).toBe('line');
    expect(chartKind('min', 6)).toBe('line');
  });

  it('점이 많으면 막대 대신 라인', () => {
    expect(chartKind('sum', MAX_BAR_POINTS + 1)).toBe('line');
  });
});

describe('구간', () => {
  it('일간: 최근 7일(오늘 포함)', () => {
    const b = chartBuckets('day', NOW);
    expect(b).toHaveLength(7);
    expect(b[0]).toEqual({ date: '2026-11-26', label: '11/26' });
    expect(b[6]).toEqual({ date: '2026-12-02', label: '12/2' });
  });

  it('주간: 최근 8주의 월요일', () => {
    const b = chartBuckets('week', NOW);
    expect(b).toHaveLength(8);
    expect(b[7]?.date).toBe('2026-11-30');
    expect(b[6]?.date).toBe('2026-11-23');
  });

  it('월간: 최근 6개월 1일, 해가 바뀌어도', () => {
    const b = chartBuckets('month', new Date('2026-02-10T00:00:00Z'));
    expect(b.map((x) => x.date)).toEqual([
      '2025-09-01',
      '2025-10-01',
      '2025-11-01',
      '2025-12-01',
      '2026-01-01',
      '2026-02-01',
    ]);
    expect(b[5]?.label).toBe('2월');
  });
});

describe('buildChartSeries', () => {
  const summary = (date: string, minutes: number, maxWeight: number | null, count: number) =>
    ({
      collection_id: 7,
      date,
      period: 'week',
      items: [
        {
          label: '이번 주 운동',
          field: 'minutes',
          agg: 'sum',
          period: 'week',
          start: '',
          end: '',
          value: minutes,
          count,
          unit: null,
        },
        {
          label: '최고 무게',
          field: 'weight',
          agg: 'max',
          period: 'week',
          start: '',
          end: '',
          value: maxWeight,
          count: maxWeight === null ? 0 : 1,
          unit: 'kg',
        },
      ],
    }) as CollectionSummaryOut;

  it('선택한 기간의 요약마다 시계열을 만들고 차트 종류를 고른다', () => {
    const buckets = chartBuckets('week', NOW, 3);
    const series = buildChartSeries(WORKOUT_SPEC, 'week', buckets, [
      summary(buckets[0]!.date, 0, null, 0),
      undefined, // 아직 응답이 없는 구간
      summary(buckets[2]!.date, 90, 80, 2),
    ]);
    expect(series.map((s) => [s.label, s.kind])).toEqual([
      ['이번 주 운동', 'bar'],
      ['최고 무게', 'line'],
    ]);
    expect(series[0]?.points.map((p) => p.value)).toEqual([0, 0, 90]);
    expect(series[1]?.points.map((p) => p.empty)).toEqual([true, true, false]);
  });

  it('그 기간 요약이 없으면 빈 목록', () => {
    expect(buildChartSeries(WORKOUT_SPEC, 'month', chartBuckets('month', NOW), [])).toEqual([]);
  });
});
