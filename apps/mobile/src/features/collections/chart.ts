/**
 * 요약(display.summaries) → 기간 시계열 차트(순수 로직).
 *
 * 선택한 기간(일·주·월)의 최근 몇 구간을 요약 API(`date` 파라미터)로 받아 점으로 만든다.
 * 차트 종류는 자동으로 고른다: 합계·개수는 구간별 양이라 막대, 평균·최대·최소는 수준의 흐름이라 라인.
 * 점이 많으면(MAX_BAR_POINTS 초과) 막대가 빽빽해지므로 라인.
 */
import { addDays, addMonths, seoulDateKey, weekStartKey } from '@/lib/format';

import type {
  CollectionSpec,
  CollectionSummaryOut,
  SummaryAgg,
  SummaryItemOut,
  SummaryPeriod,
} from './types';

export type ChartKind = 'bar' | 'line';
export type ChartBucket = { date: string; label: string };
export type ChartPoint = { label: string; value: number; empty: boolean };
export type ChartSeries = {
  key: string;
  label: string;
  agg: SummaryAgg;
  field: string | null;
  kind: ChartKind;
  points: ChartPoint[];
};

/** 기간별 구간 수: 최근 7일, 8주, 6개월 */
export const BUCKET_COUNT: Record<SummaryPeriod, number> = { day: 7, week: 8, month: 6 };
export const MAX_BAR_POINTS = 12;

export function chartKind(agg: SummaryAgg, points: number): ChartKind {
  if (points > MAX_BAR_POINTS) return 'line';
  return agg === 'sum' || agg === 'count' ? 'bar' : 'line';
}

const shortDate = (key: string): string => {
  const [, m, d] = key.split('-').map(Number) as [number, number, number];
  return `${m}/${d}`;
};

/**
 * 오래된 것 → 최근 순 구간. date는 요약 API 기준 날짜(그 구간 첫날, Asia/Seoul).
 * day: 최근 7일, week: 최근 8주(월요일), month: 최근 6개월(1일).
 */
export function chartBuckets(
  period: SummaryPeriod,
  now: Date = new Date(),
  count: number = BUCKET_COUNT[period],
): ChartBucket[] {
  const buckets: ChartBucket[] = [];
  for (let i = count - 1; i >= 0; i -= 1) {
    if (period === 'day') {
      const date = addDays(seoulDateKey(now), -i);
      buckets.push({ date, label: shortDate(date) });
    } else if (period === 'week') {
      const date = addDays(weekStartKey(now), -7 * i);
      buckets.push({ date, label: shortDate(date) });
    } else {
      const month = addMonths(seoulDateKey(now).slice(0, 7), -i);
      buckets.push({ date: `${month}-01`, label: `${Number(month.slice(5))}월` });
    }
  }
  return buckets;
}

const itemKey = (item: Pick<SummaryItemOut, 'label' | 'field' | 'agg'>, index: number): string =>
  `${index}:${item.agg}:${item.field ?? ''}:${item.label}`;

/**
 * 구간별 요약 응답(buckets 순서와 같은 순서) → 요약 항목별 시계열.
 * 응답이 아직 없는 구간은 빈 점(empty)으로 채운다.
 */
export function buildChartSeries(
  spec: CollectionSpec,
  period: SummaryPeriod,
  buckets: ChartBucket[],
  responses: (CollectionSummaryOut | undefined)[],
): ChartSeries[] {
  const summaries = (spec.display?.summaries ?? []).filter((s) => s.period === period);
  return summaries.map((summary, index) => {
    const points = buckets.map((bucket, i) => {
      const item = responses[i]?.items.filter((it) => it.period === period)[index];
      const value = item?.value;
      return {
        label: bucket.label,
        value: typeof value === 'number' ? value : 0,
        empty: typeof value !== 'number' || (item?.count ?? 0) === 0,
      };
    });
    return {
      key: itemKey({ label: summary.label, field: summary.field ?? null, agg: summary.agg }, index),
      label: summary.label,
      agg: summary.agg,
      field: summary.field ?? null,
      kind: chartKind(summary.agg, points.length),
      points,
    };
  });
}
