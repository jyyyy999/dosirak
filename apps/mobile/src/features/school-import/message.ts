/**
 * 웹뷰가 보낸 메시지 검증. 웹 페이지가 보낸 값이므로 믿지 않고 모양을 다시 확인한다.
 */
import type { DetailField, ImportDetail, ImportItem, PageMessage } from './types';

export const MAX_ITEMS = 200;
const ISO_SEOUL = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+09:00$/;

function text(value: unknown, max: number): string | undefined {
  if (typeof value !== 'string') return undefined;
  const trimmed = value.replace(/\s+/g, ' ').trim();
  return trimmed ? trimmed.slice(0, max) : undefined;
}

function toItem(raw: unknown): ImportItem | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const r = raw as Record<string, unknown>;
  const title = text(r.title, 200);
  const dueAt = typeof r.dueAt === 'string' && ISO_SEOUL.test(r.dueAt) ? r.dueAt : undefined;
  if (!title || !dueAt || Number.isNaN(Date.parse(dueAt))) return null;
  if (r.kind !== 'assignment' && r.kind !== 'academic') return null;
  const item: ImportItem = { title, dueAt, allDay: r.allDay === true, kind: r.kind };
  const courseName = text(r.courseName, 100);
  const section = text(r.section, 30);
  if (courseName) item.courseName = courseName;
  if (section) item.section = section;
  if (r.status === '제출' || r.status === '미제출') item.status = r.status;
  const page = count(r.page);
  const linkIndex = count(r.linkIndex);
  if (page !== undefined) item.page = page;
  if (linkIndex !== undefined) item.linkIndex = linkIndex;
  return item;
}

/** 0 이상 정수(작은 값만) */
function count(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 && value < 1000
    ? value
    : undefined;
}

export const MAX_DETAIL_FIELDS = 12;
export const MAX_DETAIL_VALUE = 200;
export const MAX_DETAIL_LABEL = 200;
export const MAX_DESCRIPTION = 4000;
export const MAX_ATTACHMENTS = 10;

/** 설명: 줄바꿈은 살리고 줄 안 공백만 줄인다. */
function multiline(value: unknown, max: number): string {
  if (typeof value !== 'string') return '';
  return value
    .split('\n')
    .map((line) => line.replace(/\s+/g, ' ').trim())
    .join('\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
    .slice(0, max);
}

function toDetail(raw: unknown): ImportDetail | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const r = raw as Record<string, unknown>;
  if (r.kind !== 'report' && r.kind !== 'project' && r.kind !== 'exam') return null;
  const fields: DetailField[] = [];
  for (const f of Array.isArray(r.fields) ? r.fields : []) {
    if (fields.length >= MAX_DETAIL_FIELDS) break;
    if (typeof f !== 'object' || f === null) continue;
    const label = text((f as Record<string, unknown>).label, MAX_DETAIL_LABEL);
    const value = text((f as Record<string, unknown>).value, MAX_DETAIL_VALUE);
    if (label && value) fields.push({ label, value });
  }
  const attachments: string[] = [];
  for (const a of Array.isArray(r.attachments) ? r.attachments : []) {
    if (attachments.length >= MAX_ATTACHMENTS) break;
    const name = text(a, MAX_DETAIL_VALUE);
    if (name && !attachments.includes(name)) attachments.push(name);
  }
  const detail: ImportDetail = {
    kind: r.kind,
    fields,
    description: multiline(r.description, MAX_DESCRIPTION),
    attachments,
  };
  if (
    typeof r.submittedAt === 'string' &&
    ISO_SEOUL.test(r.submittedAt) &&
    !Number.isNaN(Date.parse(r.submittedAt))
  ) {
    detail.submittedAt = r.submittedAt;
  }
  return detail;
}

export function parsePageMessage(data: string): PageMessage | null {
  let raw: unknown;
  try {
    raw = JSON.parse(data);
  } catch {
    return null;
  }
  if (typeof raw !== 'object' || raw === null) return null;
  const r = raw as Record<string, unknown>;
  if (r.type === 'not-ready') return { type: 'not-ready' };
  if (r.type === 'error') return { type: 'error', reason: text(r.reason, 50) ?? 'unknown' };
  if (r.type === 'detail') {
    const index = count(r.index);
    if (index === undefined) return null;
    return { type: 'detail', index, detail: toDetail(r.detail) };
  }
  if (r.type !== 'result' || !Array.isArray(r.items)) return null;
  const items: ImportItem[] = [];
  let skipped = typeof r.skipped === 'number' && r.skipped >= 0 ? Math.floor(r.skipped) : 0;
  for (const rawItem of r.items.slice(0, MAX_ITEMS)) {
    const item = toItem(rawItem);
    if (item) items.push(item);
    else skipped += 1;
  }
  const pages = typeof r.pages === 'number' ? Math.floor(r.pages) : 0;
  const debug = text(r.debug, 200);
  return debug
    ? { type: 'result', items, skipped, pages, debug }
    : { type: 'result', items, skipped, pages };
}
