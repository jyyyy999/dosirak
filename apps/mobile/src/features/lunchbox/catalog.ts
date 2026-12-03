import type { Schemas } from '@/api/client';
import type { StepSpec } from '../types';

export interface Schema {
  type?: string;
  title?: string;
  properties?: Record<string, Schema>;
  default?: unknown;
  items?: Schema;
  enum?: unknown[];
  anyOf?: Schema[];
  $ref?: string;
  $defs?: Record<string, Schema>;
}
export type Ingredient = Pick<
  Schemas['BlockMetadata'],
  'name' | 'icon' | 'display_name' | 'category' | 'description' | 'field_refs' | 'text_templates'
> & { config_schema: Schema };
export type Box = Schemas['BoxDetail'];
export type Recipe = Schemas['Recipe'];
export function insert<T>(items: T[], index: number, item: T) {
  return [...items.slice(0, index), item, ...items.slice(index)];
}
export function move<T>(items: T[], from: number, to: number) {
  if (from < 0 || to < 0 || from >= items.length || to >= items.length) return items;
  return insert(
    items.filter((_, i) => i !== from),
    to,
    items[from]!,
  );
}
export function chip(text: string, field: string, start = text.length, end = start) {
  return text.slice(0, start) + '{' + field + '}' + text.slice(end);
}
export function form(schema: Schema) {
  return Object.entries(schema.properties ?? {});
}
export type CollectionLabels = {
  key: string;
  name: string;
  fields: { key: string; label: string }[];
}[];
/** 재료 카드 한 줄 요약. 서버 `backend/app/compose/cards.py`의 card_summary와 같은 문장을 만든다. */
export function summary(step: StepSpec, meta?: Ingredient, collections: CollectionLabels = []) {
  const values = (step.config ?? {}) as Record<string, unknown>;
  const source = collections.find((c) => c.key === values.collection);
  if (meta?.category === '언제' && source) return source.name + '의 시간이 되면';
  for (const key of meta?.text_templates ?? [])
    if (typeof values[key] === 'string' && values[key]) return String(values[key]);
  if (Array.isArray(values.schedules)) {
    const items = values.schedules.filter(
      (s): s is Record<string, unknown> => typeof s === 'object' && s !== null && !Array.isArray(s),
    );
    const times = items.map((s) => s.time).filter((t): t is string => typeof t === 'string' && !!t);
    const title = items[0]?.title;
    if (times.length && typeof title === 'string' && title) return times.join(', ') + '에 ' + title;
  }
  if (meta?.category === '언제' && values.collection)
    return String(values.collection) + '의 시간이 되면';
  if (meta?.category === '조건' && Array.isArray(values.rules)) {
    const rule = values.rules[0] as Record<string, unknown> | undefined;
    if (rule?.op === '=') {
      const field = (source?.fields ?? collections.flatMap((c) => c.fields)).find(
        (f) => f.key === rule.field,
      );
      const name = String(field?.label ?? rule.field);
      const last = name.charCodeAt(name.length - 1);
      const particle = last >= 0xac00 && last <= 0xd7a3 && (last - 0xac00) % 28 === 0 ? '가' : '이';
      return name + particle + ' ' + String(rule.value) + '일 때';
    }
    if (rule?.op === 'exists_in' || rule?.op === 'not_exists_in') {
      const other = collections.find((c) => c.key === rule.collection);
      const name = other?.name ?? String(rule.collection);
      return name + ' 기록이 ' + (rule.op === 'exists_in' ? '있으면' : '없으면');
    }
  }
  if (typeof values.title === 'string' && values.title) return values.title;
  return meta?.description || meta?.display_name || '알 수 없는 재료';
}
const icons: Record<string, string> = {
  'device-mobile': '📱',
  'calendar-week': '📆',
  checklist: '☑️',
  cut: '✂️',
  'file-spreadsheet': '📑',
  'external-link': '↗️',
  search: '🔍',
  list: '📋',
  'list-details': '📋',
  basket: '🍱',
  bell: '🔔',
  calendar: '📅',
  filter: '🔎',
  database: '🗃️',
  receipt: '🧾',
  microphone: '🎙️',
  message: '💬',
  report: '📊',
  repeat: '🔁',
  wallet: '👛',
  notes: '📝',
  tags: '🏷️',
  pencil: '✏️',
};
export const icon = (key: string) => icons[key] ?? (/^[a-z-]+$/.test(key) ? '🥣' : key);

/** 이전 버전에서 저장한 서버 설명도 현재 화면 용어로 표시한다. */
export function displayCopy(text: string) {
  return text
    .replace(/에이전트가/g, '반찬이')
    .replace(/에이전트를/g, '반찬을')
    .replace(/에이전트/g, '반찬')
    .replace(/템플릿으로/g, '레시피로')
    .replace(/템플릿을/g, '레시피를')
    .replace(/템플릿/g, '레시피')
    .replace(/블록이/g, '재료가')
    .replace(/블록을/g, '재료를')
    .replace(/블록/g, '재료');
}
