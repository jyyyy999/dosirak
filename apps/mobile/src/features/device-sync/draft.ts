/**
 * 기록 → 기기 항목 내용(순수 로직). 매핑의 필드를 읽어 일정·미리알림 하나를 만든다.
 *
 * - date 필드면 종일(일정)·날짜만 있는 마감(미리알림), datetime이면 시각이 있는 항목.
 * - 종료가 없으면 시각 일정은 1시간, 종일 일정은 하루.
 * - 날짜·시각은 ISO 문자열로 두어 해시가 기기 시간대와 상관없이 같다.
 */
import { addDays, formatDateTime } from '@/lib/format';

import type { RecordOut } from '@/features/collections/types';

import type { DeviceItemDraft, ResolvedMapping } from './types';

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const HOUR_MS = 60 * 60 * 1000;

/** 날짜 필드 값 → 'YYYY-MM-DD', 시각 필드 값 → UTC ISO. 읽을 수 없으면 null. */
export function parseWhen(value: unknown): { allDay: boolean; value: string } | null {
  if (typeof value !== 'string' || !value.trim()) {
    return null;
  }
  const text = value.trim();
  if (DATE_RE.test(text)) {
    return Number.isNaN(Date.parse(`${text}T00:00:00Z`)) ? null : { allDay: true, value: text };
  }
  const ms = Date.parse(text);
  return Number.isNaN(ms) ? null : { allDay: false, value: new Date(ms).toISOString() };
}

/** 항목 시작 시각(ms). 종일은 서울 0시 기준(동기화 기간 계산용). */
export function draftStartMs(draft: Pick<DeviceItemDraft, 'start' | 'allDay'>): number {
  return draft.allDay ? Date.parse(`${draft.start}T00:00:00+09:00`) : Date.parse(draft.start);
}

/** 필드 값 → 사람이 읽는 문자열. 비었으면 ''. */
export function valueText(value: unknown, type?: string): string {
  if (value === null || value === undefined) {
    return '';
  }
  if (typeof value === 'string') {
    if (type === 'datetime' && parseWhen(value)) {
      return formatDateTime(value);
    }
    return value.trim();
  }
  if (typeof value === 'number') {
    return Number.isFinite(value) ? String(value) : '';
  }
  if (typeof value === 'boolean') {
    return value ? '예' : '아니오';
  }
  if (Array.isArray(value)) {
    return value
      .map((v) => valueText(v))
      .filter(Boolean)
      .join(', ');
  }
  return '';
}

export const recordDeeplink = (collectionId: number, recordId: number): string =>
  `dosirak://collections/${collectionId}/records/${recordId}`;

/** 기록 하나를 기기 항목 내용으로. 시작(마감) 값이 없거나 읽을 수 없으면 null(내보내지 않음). */
export function recordToDraft(
  record: RecordOut,
  resolved: ResolvedMapping,
): DeviceItemDraft | null {
  const { mapping, spec } = resolved;
  const types = new Map(spec.fields.map((f) => [f.key, f.type]));
  const data = record.data ?? {};
  const start = parseWhen(data[mapping.start_field]);
  if (!start) {
    return null;
  }
  const title =
    valueText(data[mapping.title_field], types.get(mapping.title_field)) || resolved.collectionName;
  const notes = mapping.notes_field
    ? valueText(data[mapping.notes_field], types.get(mapping.notes_field)) || null
    : null;
  const base = {
    target: mapping.target,
    title,
    start: start.value,
    allDay: start.allDay,
    notes,
    url: recordDeeplink(resolved.collectionId, record.id),
  };

  if (mapping.target === 'reminders') {
    const doneKey = mapping.done_field;
    return {
      ...base,
      end: null,
      completed: doneKey ? data[doneKey] === true : null,
    };
  }

  const endRaw = mapping.end_field ? parseWhen(data[mapping.end_field]) : null;
  let end: string;
  if (start.allDay) {
    // 기기 API의 종일 일정 끝은 다음 날 0시(미포함)라 종료 날짜에 하루를 더한다.
    const last = endRaw?.allDay && endRaw.value >= start.value ? endRaw.value : start.value;
    end = addDays(last, 1);
  } else {
    const startMs = Date.parse(start.value);
    const endMs = endRaw && !endRaw.allDay ? Date.parse(endRaw.value) : NaN;
    end = new Date(endMs > startMs ? endMs : startMs + HOUR_MS).toISOString();
  }
  return { ...base, end, completed: null };
}

/** FNV-1a 32비트(hex). 내용이 바뀌었는지 알아보는 용도다. */
function fnv1a(text: string): string {
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash.toString(16).padStart(8, '0');
}

/** 기기에 쓴 내용의 해시. 필드 순서를 고정한다. */
export function draftHash(draft: DeviceItemDraft): string {
  return fnv1a(
    JSON.stringify([
      draft.target,
      draft.title,
      draft.start,
      draft.end,
      draft.allDay,
      draft.notes,
      draft.url,
      draft.completed,
    ]),
  );
}
