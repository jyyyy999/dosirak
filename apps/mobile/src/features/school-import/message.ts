/**
 * 웹뷰가 보낸 메시지 검증. 웹 페이지가 보낸 값이므로 믿지 않고 모양을 다시 확인한다.
 */
import type { ImportItem, PageMessage } from './types';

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
  return item;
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
