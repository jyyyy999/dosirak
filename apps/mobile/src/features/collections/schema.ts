/**
 * 컬렉션 스키마 → 화면 변환(순수 로직). 앱별 전용 화면 없이 스키마만 보고 목록·요약·폼을 그린다.
 *
 * - 숨긴(hidden) 필드는 화면·새 입력에서 뺀다(데이터는 서버에 남아 있다).
 * - 값 표시는 필드 type·unit으로 정한다. 금액(단위 '원')은 원 단위 정수.
 * - 시간은 서버가 UTC로 주고 화면은 Asia/Seoul로 보여준다.
 */
import {
  formatDateHeader,
  formatDateKey,
  formatDateTime,
  formatTime,
  formatWon,
  seoulDateKey,
} from '@/lib/format';

import type {
  CollectionField,
  CollectionSpec,
  FieldType,
  RecordData,
  RecordOut,
  SummaryAgg,
  SummaryItemOut,
  SummaryPeriod,
} from './types';

export const FIELD_TYPE_LABEL: Record<FieldType, string> = {
  computed: '계산',
  text: '텍스트',
  number: '숫자',
  integer: '정수',
  bool: '예/아니오',
  date: '날짜',
  datetime: '날짜·시간',
  select: '선택',
  tags: '태그',
  duration_min: '시간(분)',
};

export const PERIOD_LABEL: Record<SummaryPeriod, string> = {
  day: '오늘',
  week: '이번 주',
  month: '이번 달',
};

export const PERIOD_TAB_LABEL: Record<SummaryPeriod, string> = {
  day: '일간',
  week: '주간',
  month: '월간',
};

const PERIOD_ORDER: SummaryPeriod[] = ['day', 'week', 'month'];
const NUMERIC_TYPES: ReadonlySet<FieldType> = new Set(['number', 'integer', 'duration_min']);
const MONEY_UNITS = new Set(['원', 'krw', '₩']);

export const isNumericType = (type: FieldType): boolean => NUMERIC_TYPES.has(type);

export const isMoneyField = (field: Pick<CollectionField, 'unit'>): boolean =>
  field.unit != null && MONEY_UNITS.has(field.unit.trim().toLowerCase());

/** 화면에 보일 필드(숨김 제외, 스키마 순서 유지). */
export function visibleFields(spec: CollectionSpec): CollectionField[] {
  return spec.fields.filter((f) => !f.hidden);
}

export function inputFields(spec: CollectionSpec): CollectionField[] {
  return visibleFields(spec).filter((field) => field.type !== 'computed');
}

/**
 * 목록에서 제목처럼 보일 필드. display.primary_field가 숨겨졌거나 없으면
 * 보이는 필드 중 텍스트·선택 → 아무 필드 순으로 고른다.
 */
export function primaryField(spec: CollectionSpec): CollectionField | null {
  const fields = visibleFields(spec);
  const key = spec.display?.primary_field;
  const named = key ? fields.find((f) => f.key === key) : undefined;
  return named ?? fields.find((f) => f.type === 'text' || f.type === 'select') ?? fields[0] ?? null;
}

/** 90 → "1시간 30분", 45 → "45분", 120 → "2시간" */
export function formatDuration(minutes: number): string {
  const total = Math.round(minutes);
  const sign = total < 0 ? '-' : '';
  const abs = Math.abs(total);
  const h = Math.floor(abs / 60);
  const m = abs % 60;
  if (h === 0) return `${sign}${m}분`;
  return m === 0 ? `${sign}${h}시간` : `${sign}${h}시간 ${m}분`;
}

/** 1234.5 → "1,234.5" (소수점 둘째 자리까지) */
export function formatNumber(value: number): string {
  return value.toLocaleString('en-US', { maximumFractionDigits: 2 });
}

function withUnit(text: string, unit: string | null | undefined): string {
  return unit ? `${text}${unit}` : text;
}

/** 숫자 값을 필드 type·unit에 맞게. 금액은 "12,000원", 분은 "1시간 30분". */
export function formatNumeric(
  value: number,
  field: Pick<CollectionField, 'type' | 'unit'>,
): string {
  if (field.type === 'duration_min') return formatDuration(value);
  if (isMoneyField(field)) return formatWon(value);
  return withUnit(formatNumber(value), field.unit);
}

/** 기록 값 하나를 사람이 읽는 문자열로. 값이 없으면 null. */
export function formatFieldValue(field: CollectionField, value: unknown): string | null {
  if (value === null || value === undefined || value === '') return null;
  switch (field.type) {
    case 'computed':
    case 'number':
    case 'integer':
    case 'duration_min':
      return typeof value === 'number' ? formatNumeric(value, field) : String(value);
    case 'bool':
      return value === true ? '예' : value === false ? '아니오' : String(value);
    case 'date':
      return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)
        ? formatDateKey(value)
        : String(value);
    case 'datetime':
      return typeof value === 'string' && !Number.isNaN(Date.parse(value))
        ? formatDateTime(value)
        : String(value);
    case 'tags':
      return Array.isArray(value) && value.length > 0
        ? value.map((t) => `#${String(t)}`).join(' ')
        : null;
    default:
      return String(value);
  }
}

export type FieldValueRow = { key: string; label: string; value: string | null };

/** 보이는 필드별 [라벨, 표시값]. 미리보기·상세에서 쓴다. */
export function describeData(spec: CollectionSpec, data: RecordData): FieldValueRow[] {
  return visibleFields(spec).map((f) => ({
    key: f.key,
    label: f.label,
    value: formatFieldValue(f, data[f.key]),
  }));
}

export type RecordView = {
  id: number;
  title: string;
  subtitle: string | null;
  time: string;
};

const MAX_SUBTITLE_PARTS = 3;

/** 기록 한 줄: 제목=primary_field 값, 부제=나머지 보이는 필드 값 몇 개. */
export function recordView(spec: CollectionSpec, record: RecordOut): RecordView {
  const primary = primaryField(spec);
  const title = (primary && formatFieldValue(primary, record.data[primary.key])) ?? '(내용 없음)';
  const parts = visibleFields(spec)
    .filter((f) => f.key !== primary?.key)
    .map((f) => formatFieldValue(f, record.data[f.key]))
    .filter((v): v is string => v !== null)
    .slice(0, MAX_SUBTITLE_PARTS);
  return {
    id: record.id,
    title,
    subtitle: parts.length ? parts.join(' · ') : null,
    time: formatTime(record.occurred_at),
  };
}

export type RecordSection = { key: string; title: string; items: RecordView[] };

/** occurred_at(Asia/Seoul 날짜)로 묶는다. 서버가 최신순으로 주므로 순서를 유지한다. */
export function groupRecordsByDate(
  spec: CollectionSpec,
  records: RecordOut[],
  now: Date = new Date(),
): RecordSection[] {
  const sections: RecordSection[] = [];
  const byKey = new Map<string, RecordSection>();
  const sorted = [...records].sort((a, b) =>
    a.occurred_at === b.occurred_at ? b.id - a.id : a.occurred_at < b.occurred_at ? 1 : -1,
  );
  for (const record of sorted) {
    const key = seoulDateKey(record.occurred_at);
    let section = byKey.get(key);
    if (!section) {
      section = { key, title: formatDateHeader(key, now), items: [] };
      byKey.set(key, section);
      sections.push(section);
    }
    section.items.push(recordView(spec, record));
  }
  return sections;
}

/** 요약에 쓰인 기간들(일→주→월 순). 기간 전환 탭에 쓴다. */
export function summaryPeriods(spec: CollectionSpec): SummaryPeriod[] {
  const used = new Set((spec.display?.summaries ?? []).map((s) => s.period));
  return PERIOD_ORDER.filter((p) => used.has(p));
}

/** 처음 보여줄 기간: 주간이 있으면 주간, 아니면 첫 기간. */
export function defaultPeriod(spec: CollectionSpec): SummaryPeriod | null {
  const periods = summaryPeriods(spec);
  return periods.includes('week') ? 'week' : (periods[0] ?? null);
}

/** 요약 값 표시. 필드가 숫자형이면 그 type·unit으로, count는 "N개". 값이 없으면 "-". */
export function formatSummaryValue(
  item: Pick<SummaryItemOut, 'agg' | 'field' | 'value' | 'unit'>,
  spec: CollectionSpec,
): string {
  if (item.value === null || item.value === undefined) return '-';
  if (item.agg === 'count') return `${formatNumber(item.value)}개`;
  const field = item.field ? spec.fields.find((f) => f.key === item.field) : undefined;
  if (field && isNumericType(field.type)) {
    return formatNumeric(item.value, { type: field.type, unit: item.unit ?? field.unit });
  }
  return withUnit(formatNumber(item.value), item.unit);
}

/** 축 라벨처럼 좁은 곳에 쓰는 짧은 값. 분은 시간 단위로, 1만 이상은 "만". */
export function formatShortValue(value: number, agg: SummaryAgg, field?: CollectionField): string {
  if (agg !== 'count' && field?.type === 'duration_min') {
    return value >= 60 ? `${formatNumber(Math.round((value / 60) * 10) / 10)}h` : `${value}m`;
  }
  if (Math.abs(value) >= 10000) return `${formatNumber(Math.round(value / 1000) / 10)}만`;
  return formatNumber(value);
}

/** 컬렉션 설정 카드에 보일 필드 한 줄 설명. "숫자 · kg · 필수" */
export function describeField(field: CollectionField): string {
  const parts = [FIELD_TYPE_LABEL[field.type]];
  if (field.unit) parts.push(field.unit);
  if (field.options?.length) parts.push(field.options.join('/'));
  if (field.required) parts.push('필수');
  return parts.join(' · ');
}

/**
 * 홈 "내 기록" 한 줄: 오늘·이번 주 요약을 "라벨 값" 으로 이어 붙인다(오늘 1개, 이번 주 1개까지).
 * 오늘·이번 주 요약이 없으면 null(호출 쪽에서 오늘 기록 수로 대신한다).
 */
export function briefSummaryLine(
  spec: CollectionSpec,
  items: Pick<SummaryItemOut, 'label' | 'agg' | 'field' | 'value' | 'unit' | 'period'>[],
): string | null {
  const picked = (['day', 'week'] as const)
    .map((period) => items.find((item) => item.period === period))
    .filter((item): item is NonNullable<typeof item> => item !== undefined);
  if (picked.length === 0) return null;
  return picked.map((item) => `${item.label} ${formatSummaryValue(item, spec)}`).join(' · ');
}

/** 오늘·이번 주 요약이 하나라도 있는지(홈 한 줄을 요약 API로 만들 수 있는지). */
export function hasBriefSummary(spec: CollectionSpec): boolean {
  return (spec.display?.summaries ?? []).some((s) => s.period === 'day' || s.period === 'week');
}
