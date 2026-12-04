import type { Schemas } from '@/api/client';
export { summary, inputSummary, groupIngredients, type CollectionLabels } from './cardSummary';

export interface Schema {
  type?: string;
  title?: string;
  description?: string;
  minimum?: number;
  maximum?: number;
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
