import type { Ingredient, Schema } from './catalog';

export type Choice = { value: string | number | boolean; label: string };
export type SlotKind =
  | 'collection'
  | 'field'
  | 'values'
  | 'time'
  | 'times'
  | 'weekdays'
  | 'duration'
  | 'number'
  | 'text_template'
  | 'text';
export type Slot = {
  kind: SlotKind;
  title: string;
  description?: string;
  options?: Choice[];
  unit?: string;
  multiple?: boolean;
  minimum?: number;
  maximum?: number;
  step?: number;
};
export const days = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'].map((value, i) => ({
  value,
  label: '월화수목금토일'[i] + '요일',
}));
const titles: Record<string, string> = {
  collection: '냉장고 기록',
  field: '기록 항목',
  before: '미리 알릴 시점',
  times: '알림 시각',
  time: '알림 시각',
  weekdays: '알림 요일',
  days_ahead: '계획 기간',
  assignment_remind_before_hours: '과제 알림 시점',
  briefing_enabled: '아침 브리핑',
  briefing_time: '아침 브리핑 시각',
  briefing_on_weekends: '주말 브리핑',
  title_template: '알림 제목',
  body_template: '알림 내용',
  monthly_budget: '월 예산',
  thresholds_percent: '알림 기준',
  actions: '알림 버튼',
  schedules: '반복 알림',
  quiet_hours: '조용한 시간',
  start: '시작 시각',
  end: '종료 시각',
  escalation: '다시 알릴 시점',
  rules: '조건',
  match: '조건 조합',
  op: '비교 방식',
  value: '비교할 값',
  period: '집계 기간',
  when_field: '알림 날짜 항목',
  minutes: '시간 조정',
  to: '옮길 시각',
  id: '버튼 동작',
  repeat: '반복 방식',
  escalation_mode: '다시 알리는 방식',
  dedup_fields: '중복을 확인할 항목',
  where: '기록 조건',
  shift_if: '알림을 옮길 조건',
  when: '적용 조건',
  active_from: '시작일',
  active_until: '종료일',
  yearly: '매년 반복',
  summary_type: '요약 방식',
  comparison: '비교 기준',
  enabled: '사용 여부',
  use_llm: '자동 설명',
  last_interval_minutes: '마지막 알림 간격',
  title: '제목',
  body: '내용',
  sum_field: '합산할 항목',
  until_field: '완료 표시 항목',
  date_field: '기준 날짜',
  target: '목표',
  threshold: '알림 기준',
  label: '표시 이름',
  model_tier: '분석 방식',
  min_confidence: '최소 확신도',
};
const terms: Record<string, string> = {
  week: '주간',
  month: '월간',
  day: '일간',
  all: '모두',
  any: '하나 이상',
  calendar: '기기 일정',
  reminders: '미리 알림',
  summary: '요약',
  minutes: '시간(분)',
  chars: '글자 수',
  done: '완료',
  snooze: '미루기',
  once: '한 번',
  yearly: '매년',
  as_scheduled: '정해진 시각',
  goal_remaining: '남은 목표',
  count: '횟수',
  sum: '합계',
  above: '초과',
  below: '미만',
  small: '빠르게',
  smart: '꼼꼼하게',
  true: '켜기',
  false: '끄기',
  next_day: '다음 날',
  exists_in: '기록이 있음',
  not_exists_in: '기록이 없음',
};
export function friendly(text: string | undefined) {
  return text && /[가-힣]/.test(text) && !/[a-zA-Z_{}[\]]|컬렉션|필드 키/.test(text)
    ? text
    : undefined;
}
export function resolve(schema: Schema, meta: Ingredient, value?: unknown): Schema {
  const variants = schema.anyOf?.filter((s) => s.type !== 'null');
  const chosen =
    variants?.find(
      (s) =>
        value != null &&
        (s.type === typeof value || (s.type === 'integer' && typeof value === 'number')),
    ) ??
    variants?.[0] ??
    schema;
  return {
    ...schema,
    ...chosen,
    ...meta.config_schema.$defs?.[chosen.$ref?.split('/').pop() ?? ''],
  };
}
export function makeSlot(
  key: string,
  path: string,
  schema: Schema,
  meta: Ingredient,
  value: unknown,
): Slot {
  const array = schema.type === 'array' || Array.isArray(value);
  const item = array ? resolve(schema.items ?? {}, meta) : schema;
  const choices = item.enum ?? schema.enum;
  const boolean = item.type === 'boolean' || typeof value === 'boolean';
  let kind: SlotKind = 'text';
  if (key === 'collection') kind = 'collection';
  else if (
    key === 'field' ||
    meta.field_refs?.includes(path) ||
    meta.field_refs?.includes(path + '[]') ||
    /_field$/.test(key)
  )
    kind = 'field';
  else if (key === 'weekdays') kind = 'weekdays';
  else if (key === 'times') kind = 'times';
  else if (
    /(^|_)time$/.test(key) ||
    (['start', 'end', 'to'].includes(key) && /^\d\d:\d\d$/.test(String(value)))
  )
    kind = 'time';
  else if (choices || boolean) kind = 'values';
  else if (/minutes$/.test(key) || key === 'before') kind = 'duration';
  else if (item.type === 'integer' || item.type === 'number' || typeof value === 'number')
    kind = 'number';
  else if (meta.text_templates?.includes(path) || key.endsWith('_template')) kind = 'text_template';
  const desc = friendly(schema.description?.split(/[.(。]/)[0]?.trim());
  const title = friendly(schema.title) ?? titles[key] ?? desc ?? '설정 값';
  const unit = key.endsWith('_hours')
    ? '시간 전'
    : key.endsWith('_percent')
      ? '%'
      : key.includes('budget')
        ? '원'
        : key.includes('days')
          ? '일'
          : key.includes('chars')
            ? '자'
            : kind === 'duration'
              ? '분'
              : undefined;
  return {
    kind,
    title,
    description: desc !== title ? desc : undefined,
    unit,
    multiple: array,
    minimum: item.minimum,
    maximum: item.maximum,
    step: item.type === 'number' ? 0.1 : 1,
    options: (boolean ? [true, false] : choices)?.map((v, i) => ({
      value: v as Choice['value'],
      label:
        terms[String(v)] ??
        friendly(String(v)) ??
        (/^[0-9<>=!]+$/.test(String(v)) ? String(v) : '선택 ' + (i + 1)),
    })),
  };
}
export function slotLabel(slot: Slot, value: unknown): string {
  if (Array.isArray(value))
    return value.length
      ? value.map((v) => slotLabel(slot, v)).join(' · ')
      : slot.kind === 'weekdays'
        ? '매일'
        : '선택하기';
  if (value == null || value === '') return slot.kind === 'weekdays' ? '매일' : '선택하기';
  const option = (slot.kind === 'weekdays' ? days : slot.options)?.find((o) => o.value === value);
  if (option) return option.label;
  if (slot.kind === 'field' || slot.kind === 'collection' || typeof value === 'object')
    return '선택하기';
  if (typeof value === 'number') return value.toLocaleString('ko-KR') + (slot.unit ?? '');
  return String(value);
}
