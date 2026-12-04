import type { AgentConfig, OutputSpec } from '../types';
import { describeTrigger } from '@/lib/configView';
import { type Ingredient, type Schema } from './catalog';
import { makeSlot, resolve, type Slot } from './slots';
// TODO(u1a): 서버 병합 후 생성된 OpenAPI 타입으로 교체한다. path는 설정 루트 기준이다.
export type SentencePart =
  { text: string } | { slot: Slot; path: (string | number)[]; value?: unknown };
export type Sentence = { parts: SentencePart[] };
export type Upcoming = { assumed_record: boolean; events: { text: string }[] };
export function readPath(root: unknown, path: (string | number)[]): unknown {
  return path.reduce<unknown>((v, k) => (v as Record<string, unknown> | undefined)?.[k], root);
}
export function replaceAt<T>(root: T, path: (string | number)[], value: unknown): T {
  const [k, ...rest] = path;
  if (k === undefined) return value as T;
  if (['__proto__', 'constructor', 'prototype'].includes(String(k)))
    throw new Error('지원하지 않는 항목이에요');
  const next = replaceAt(readPath(root, [k]), rest, value);
  if (Array.isArray(root)) {
    const items = [...root];
    items[Number(k)] = next;
    return items as T;
  }
  return { ...root, [k]: next };
}
export function localSentence(config: AgentConfig, metadata: Ingredient[]): Sentence {
  const parts: SentencePart[] = [];
  for (const trigger of config.triggers ?? []) {
    const t = describeTrigger(trigger).replace(/\btext\b/g, '글');
    parts.push({ text: (t.includes('cron') ? '정해진 시간에' : t) + ' ' });
  }
  for (const section of ['steps', 'outputs'] as const)
    (config[section] ?? []).forEach((item, index) => {
      const meta = metadata.find((m) => m.name === item.block);
      const name =
        meta?.display_name ??
        (meta as (Ingredient & { label?: string }) | undefined)?.label ??
        '재료';
      const blanks: Extract<SentencePart, { slot: Slot }>[] = [];
      function collect(
        key: string,
        path: (string | number)[],
        rawSchema: Schema,
        source: unknown,
        fieldPath: string,
      ) {
        if (!meta || ['cron', 'id', 'deeplink'].includes(key)) return;
        const schema = resolve(rawSchema, meta, source);
        const value = source ?? schema.default;
        if (schema.properties) {
          if (value && typeof value === 'object')
            for (const [child, childSchema] of Object.entries(schema.properties)) {
              collect(
                child,
                [...path, child],
                childSchema,
                readPath(value, [child]),
                fieldPath + '.' + child,
              );
            }
          return;
        }
        if (schema.items && resolve(schema.items, meta).properties) {
          if (Array.isArray(value))
            value.forEach((v, i) => collect(key, [...path, i], schema.items!, v, fieldPath + '[]'));
          return;
        }
        if (
          schema.type === 'object' ||
          (value && typeof value === 'object' && !Array.isArray(value)) ||
          (Array.isArray(value) && value.some((v) => v && typeof v === 'object'))
        )
          return;
        if (value == null && !['collection', 'field', 'weekdays'].includes(key)) return;
        blanks.push({ slot: makeSlot(key, fieldPath, schema, meta, value), path, value });
      }
      if (meta)
        for (const [key, schema] of Object.entries(meta.config_schema.properties ?? {})) {
          collect(key, [section, index, 'config', key], schema, item.config?.[key], key);
        }
      parts.push({
        text: meta?.description ? meta.description.trim() + ' ' : name + ' 작업을 실행해요. ',
      });
      for (const blank of blanks) {
        const title = blank.slot.title;
        const topic = (title.charCodeAt(title.length - 1) - 0xac00) % 28 === 0 ? '는 ' : '은 ';
        parts.push({ text: title + topic }, blank, { text: '예요. ' });
      }
      const trigger = (item as OutputSpec).trigger;
      if (trigger) {
        const when = describeTrigger(trigger);
        parts.push({ text: (when.includes('cron') ? '정해진 시간' : when) + '에 실행해요. ' });
      }
    });
  return { parts };
}
