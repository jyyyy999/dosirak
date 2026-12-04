import type { Schemas } from '@/api/client';
import type { Ingredient, Schema } from './catalog';

/** 서버 `GET /agents/{id}/sentence`의 빈칸 계약. 로컬 문장(서버 실패 시)도 같은 모양으로 만든다. */
export type Slot = Schemas['Slot'];
export type SlotKind = Slot['kind'];
export type Choice = Schemas['Choice'];
export const days = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'].map((value, i) => ({
  value,
  label: '월화수목금토일'[i] + '요일',
}));
// 서버 /blocks가 모든 재료 설정에 한국어 title·unit을 준다. 아래는 title이 비었을 때만 쓰는 대체 이름이다.
const titles: Record<string, string> = {
  collection: '냉장고 기록',
  field: '기록 항목',
  times: '알림 시각',
  time: '알림 시각',
  weekdays: '알림 요일',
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
  true: '켜요',
  false: '꺼요',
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
  const unit =
    schema.unit ??
    item.unit ??
    (key.endsWith('_hours')
      ? '시간'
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
                : undefined);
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
/** 시점 목록 칩에 붙일 말. 마감·시작 "전" 목록은 "24시간 전"처럼 보이게 한다. */
export function timingWord(path: readonly (string | number)[] | string): string {
  const key = typeof path === 'string' ? path : path.filter((k) => typeof k === 'string').pop();
  return /before/.test(
    String(key ?? '')
      .split('.')
      .pop() ?? '',
  )
    ? ' 전'
    : '';
}
/** 서버 weekdays_text와 같은 요일 글: 매일·평일·주말·매주 월·수요일. */
export function weekdaysText(value: readonly unknown[]): string {
  const ordered = days.filter((d) => value.includes(d.value));
  if (!ordered.length || ordered.length === days.length) return '매일';
  const keys = ordered.map((d) => d.value).join();
  if (keys === 'mon,tue,wed,thu,fri') return '평일';
  if (keys === 'sat,sun') return '주말';
  return '매주 ' + ordered.map((d) => d.label.slice(0, 1)).join('·') + '요일';
}
export function slotLabel(slot: Slot, value: unknown): string {
  if (slot.kind === 'weekdays' && Array.isArray(value)) return weekdaysText(value);
  if (Array.isArray(value))
    return value.length
      ? value.map((v) => slotLabel(slot, v)).join('·')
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
