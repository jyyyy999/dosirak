/**
 * 필드 type별 입력값(draft) ↔ 기록 data 변환과 검증(순수 로직).
 *
 * 입력 컴포넌트는 문자열·불리언·문자열 목록만 다루고, 서버로 보낼 값은 여기서 만든다.
 * 서버 validate_record와 같은 규칙으로 미리 거르되, 최종 판정은 서버 422(detail.errors)를 따른다.
 */
import { seoulDateKey, seoulParts } from '@/lib/format';

import { inputFields } from './schema';
import type { CollectionField, CollectionSpec, RecordData } from './types';

/** 입력 컴포넌트 상태. text·number·integer·date·datetime은 문자열, duration_min은 "시:분". */
export type DraftValue = string | boolean | string[] | null;
export type Draft = Record<string, DraftValue>;
export type FieldErrors = Record<string, string>;

/** 기록 시각 입력칸의 오류 key(필드 key와 겹치지 않는 예약어). */
export const OCCURRED_AT_KEY = 'occurred_at';

const DATE_RE = /^(\d{4})-(\d{1,2})-(\d{1,2})$/;
const DATETIME_RE = /^(\d{4})[-./](\d{1,2})[-./](\d{1,2})[ T]+(\d{1,2}):(\d{2})$/;
const INT64_LIMIT = 2 ** 63;
const pad = (n: number): string => String(n).padStart(2, '0');

function validDate(y: number, m: number, d: number): boolean {
  const t = new Date(Date.UTC(y, m - 1, d));
  return t.getUTCFullYear() === y && t.getUTCMonth() === m - 1 && t.getUTCDate() === d;
}

/** "2026-12-1" → "2026-12-01". 없는 날짜·형식 오류면 null. */
export function parseDateInput(text: string): string | null {
  const m = DATE_RE.exec(text.trim());
  if (!m) return null;
  const [y, mo, d] = m.slice(1).map(Number) as [number, number, number];
  return validDate(y, mo, d) ? `${y}-${pad(mo)}-${pad(d)}` : null;
}

/** 한국 시간 "2026-12-01 09:30" → "2026-12-01T09:30:00+09:00". 형식 오류면 null. */
export function parseSeoulDateTime(text: string): string | null {
  const m = DATETIME_RE.exec(text.trim());
  if (!m) return null;
  const [y, mo, d, h, mi] = m.slice(1).map(Number) as [number, number, number, number, number];
  if (!validDate(y, mo, d) || h > 23 || mi > 59) return null;
  return `${y}-${pad(mo)}-${pad(d)}T${pad(h)}:${pad(mi)}:00+09:00`;
}

/** ISO 시각 → 입력칸에 보일 한국 시간 "2026-12-01 09:30" */
export function formatSeoulDateTime(input: string | Date): string {
  const p = seoulParts(input);
  return `${seoulDateKey(input)} ${pad(p.hour)}:${pad(p.minute)}`;
}

/** "1:30" → 90. 시·분 중 하나만 있어도 된다. 비었으면 null, 틀리면 NaN. */
export function parseDurationDraft(text: string): number | null {
  const [rawH = '', rawM = ''] = text.split(':');
  const h = rawH.trim();
  const m = rawM.trim();
  if (!h && !m) return null;
  if ((h && !/^\d+$/.test(h)) || (m && !/^\d+$/.test(m))) return Number.NaN;
  return Number(h || 0) * 60 + Number(m || 0);
}

/** 90 → "1:30" */
export function durationToDraft(minutes: number): string {
  return `${Math.floor(minutes / 60)}:${minutes % 60}`;
}

/** 필드 type별 빈 입력값. */
export function emptyValue(field: CollectionField): DraftValue {
  switch (field.type) {
    case 'bool':
    case 'select':
      return null;
    case 'tags':
      return [];
    default:
      return '';
  }
}

/** 저장된 값 → 입력값. */
export function toDraftValue(field: CollectionField, value: unknown): DraftValue {
  if (value === null || value === undefined) return emptyValue(field);
  switch (field.type) {
    case 'bool':
      return typeof value === 'boolean' ? value : null;
    case 'select':
      return typeof value === 'string' ? value : null;
    case 'tags':
      return Array.isArray(value) ? value.map(String) : [];
    case 'duration_min':
      return typeof value === 'number' ? durationToDraft(value) : '';
    case 'datetime':
      return typeof value === 'string' && !Number.isNaN(Date.parse(value))
        ? formatSeoulDateTime(value)
        : '';
    case 'number':
    case 'integer':
      return typeof value === 'number' ? String(value) : '';
    default:
      return String(value);
  }
}

/** 보이는 필드의 입력값. data가 있으면(수정·후보 미리보기) 그 값으로 채운다. */
export function makeDraft(spec: CollectionSpec, data: RecordData = {}): Draft {
  const draft: Draft = {};
  for (const field of inputFields(spec)) {
    draft[field.key] = toDraftValue(field, data[field.key]);
  }
  return draft;
}

type Parsed = { value: unknown } | { error: string };

function isEmpty(value: DraftValue | undefined): boolean {
  if (value === null || value === undefined) return true;
  if (typeof value === 'string') return value.trim() === '';
  if (Array.isArray(value)) return value.length === 0;
  return false;
}

/** 입력값 하나 → 서버 값. 비었으면 { value: null }. */
export function parseDraftValue(field: CollectionField, draft: DraftValue | undefined): Parsed {
  if (isEmpty(draft)) return { value: null };
  switch (field.type) {
    case 'computed':
      return { error: '계산 필드는 직접 입력할 수 없어요' };
    case 'text':
      return { value: String(draft).trim() };
    case 'number': {
      const text = String(draft).replace(/,/g, '').trim();
      const value = Number(text);
      if (!/^-?(\d+\.?\d*|\.\d+)$/.test(text) || !Number.isFinite(value)) {
        return { error: '숫자로 입력해 주세요' };
      }
      return { value };
    }
    case 'integer': {
      const text = String(draft).replace(/,/g, '').trim();
      if (!/^-?\d+$/.test(text)) return { error: '정수로 입력해 주세요' };
      const value = Number(text);
      if (Math.abs(value) >= INT64_LIMIT || !Number.isSafeInteger(value)) {
        return { error: '너무 큰 숫자예요' };
      }
      return { value };
    }
    case 'duration_min': {
      const value = parseDurationDraft(String(draft));
      if (value === null) return { value: null };
      if (Number.isNaN(value)) return { error: '시간과 분을 0 이상의 정수로 입력해 주세요' };
      return { value };
    }
    case 'bool':
      return { value: draft === true };
    case 'date': {
      const value = parseDateInput(String(draft));
      return value ? { value } : { error: '날짜를 2026-12-01 형식으로 입력해 주세요' };
    }
    case 'datetime': {
      const value = parseSeoulDateTime(String(draft));
      return value ? { value } : { error: '2026-12-01 09:30 형식으로 입력해 주세요' };
    }
    case 'select': {
      const value = String(draft);
      return field.options?.includes(value) ? { value } : { error: '선택지 중에서 골라 주세요' };
    }
    case 'tags': {
      const tags: string[] = [];
      for (const raw of draft as string[]) {
        const tag = raw.trim();
        if (tag && !tags.includes(tag)) tags.push(tag);
      }
      const unknown = field.options ? tags.filter((t) => !field.options?.includes(t)) : [];
      if (unknown.length) return { error: `선택지에 없는 태그예요: ${unknown.join(', ')}` };
      return { value: tags.length ? tags : null };
    }
  }
}

export type BuildResult = { ok: true; data: RecordData } | { ok: false; errors: FieldErrors };

/**
 * 입력값 → 기록 data.
 * - create: 빈 값은 뺀다(POST).
 * - update: 빈 값은 null로 보내 지운다(PATCH, 서버가 null 키를 지운다).
 * 숨긴 필드는 보내지 않는다(서버가 새 값을 거부한다).
 */
export function buildRecordData(
  spec: CollectionSpec,
  draft: Draft,
  mode: 'create' | 'update' = 'create',
): BuildResult {
  const errors: FieldErrors = {};
  const data: RecordData = {};
  for (const field of inputFields(spec)) {
    const parsed = parseDraftValue(field, draft[field.key]);
    if ('error' in parsed) {
      errors[field.key] = parsed.error;
      continue;
    }
    if (parsed.value === null) {
      if (field.required) {
        errors[field.key] = `${field.label}을(를) 입력해 주세요`;
      } else if (mode === 'update') {
        data[field.key] = null;
      }
      continue;
    }
    data[field.key] = parsed.value;
  }
  return Object.keys(errors).length ? { ok: false, errors } : { ok: true, data };
}

/**
 * 처음 입력값과 달라진 필드 key. 수정(PATCH) 때 바뀐 필드만 보내서, 스키마가 바뀌어
 * 지금은 통과하지 못하는 옛 값(예: 빠진 선택지)이 다른 필드 수정을 막지 않게 한다.
 */
export function changedKeys(before: Draft, after: Draft): string[] {
  return Object.keys(after).filter((k) => JSON.stringify(before[k]) !== JSON.stringify(after[k]));
}
