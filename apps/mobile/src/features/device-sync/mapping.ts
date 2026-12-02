/**
 * 기기 내보내기 매핑(순수 로직). 어떤 컬렉션이든 필드 타입만 보고 매핑을 고르고 검증한다.
 * 특정 템플릿을 알지 않는다.
 */
import { primaryField, visibleFields } from '@/features/collections/schema';
import type { CollectionField, CollectionSpec, FieldType } from '@/features/collections/types';
import type { AgentConfig } from '@/features/types';

import {
  DEVICE_EXPORT_BLOCK,
  type DeviceExportMapping,
  type DeviceTarget,
  type MappingRole,
} from './types';

export type DevicePlatform = 'ios' | 'android' | 'web' | 'windows' | 'macos';

export const TARGET_LABEL: Record<DeviceTarget, string> = {
  calendar: '캘린더',
  reminders: '미리알림',
};

export const ROLE_LABEL: Record<MappingRole, string> = {
  title_field: '제목',
  start_field: '시작',
  end_field: '종료',
  done_field: '완료',
  notes_field: '메모',
};

/** 미리알림에서는 시작 칸이 마감 시각이다. */
export function roleLabel(role: MappingRole, target: DeviceTarget): string {
  return role === 'start_field' && target === 'reminders' ? '마감' : ROLE_LABEL[role];
}

export const REQUIRED_ROLES: readonly MappingRole[] = ['title_field', 'start_field'];
export const OPTIONAL_ROLES: readonly MappingRole[] = ['end_field', 'done_field', 'notes_field'];

const DATE_TYPES: readonly FieldType[] = ['date', 'datetime'];
const ROLE_TYPES: Record<MappingRole, readonly FieldType[]> = {
  title_field: ['text', 'select', 'tags', 'number', 'integer', 'computed'],
  start_field: DATE_TYPES,
  end_field: DATE_TYPES,
  done_field: ['bool'],
  notes_field: [
    'text',
    'select',
    'tags',
    'number',
    'integer',
    'duration_min',
    'date',
    'datetime',
    'computed',
  ],
};

/** 이 칸에 쓸 수 있는 필드(숨김 제외). 종료는 일정에만, 완료는 미리알림에만 쓴다. */
export function eligibleFields(spec: CollectionSpec, role: MappingRole): CollectionField[] {
  return visibleFields(spec).filter((f) => ROLE_TYPES[role].includes(f.type));
}

/** 이 대상에서 쓰는 칸. 종료는 일정에만, 완료는 미리알림에만 의미가 있다. */
export function rolesForTarget(target: DeviceTarget): MappingRole[] {
  return target === 'calendar'
    ? ['title_field', 'start_field', 'end_field', 'notes_field']
    : ['title_field', 'start_field', 'done_field', 'notes_field'];
}

/** 이 플랫폼에서 쓸 수 있는 대상. 안드로이드에는 미리알림 앱 API가 없다. */
export function supportedTargets(platform: DevicePlatform): DeviceTarget[] {
  if (platform === 'ios') {
    return ['calendar', 'reminders'];
  }
  return platform === 'android' ? ['calendar'] : [];
}

export const mappingKey = (collectionId: number, target: DeviceTarget): string =>
  `${collectionId}:${target}`;

const KEY_RE = /^[a-z][a-z0-9_]{0,49}$/;
const optionalKey = (value: unknown): string | null =>
  typeof value === 'string' && KEY_RE.test(value) ? value : null;

/** outputs[].config → 매핑. 모양이 틀리면 null(서버가 검증하지만 방어적으로 읽는다). */
export function parseMapping(raw: unknown): DeviceExportMapping | null {
  if (typeof raw !== 'object' || raw === null) {
    return null;
  }
  const value = raw as Record<string, unknown>;
  const collection = optionalKey(value.collection);
  const title = optionalKey(value.title_field);
  const start = optionalKey(value.start_field);
  const target = value.target ?? 'calendar';
  if (!collection || !title || !start || (target !== 'calendar' && target !== 'reminders')) {
    return null;
  }
  return {
    collection,
    target,
    title_field: title,
    start_field: start,
    end_field: optionalKey(value.end_field),
    done_field: optionalKey(value.done_field),
    notes_field: optionalKey(value.notes_field),
  };
}

/** 설정의 device_export 매핑. 같은 컬렉션·대상이 여러 번 있으면 처음 것만 쓴다. */
export function mappingsFromConfig(config: AgentConfig | null | undefined): DeviceExportMapping[] {
  const seen = new Set<string>();
  const result: DeviceExportMapping[] = [];
  for (const output of config?.outputs ?? []) {
    if (output.block !== DEVICE_EXPORT_BLOCK) {
      continue;
    }
    const mapping = parseMapping(output.config);
    const key = mapping ? `${mapping.collection}:${mapping.target}` : null;
    if (mapping && key && !seen.has(key)) {
      seen.add(key);
      result.push(mapping);
    }
  }
  return result;
}

/** 컬렉션 하나의 매핑(대상 무관하게 처음 것). */
export function mappingForCollection(
  config: AgentConfig | null | undefined,
  collectionKey: string,
): DeviceExportMapping | null {
  return mappingsFromConfig(config).find((m) => m.collection === collectionKey) ?? null;
}

/** 매핑이 컬렉션 스키마·플랫폼과 맞는지. 문제가 있으면 한국어 이유 목록. */
export function validateMapping(
  mapping: DeviceExportMapping,
  spec: CollectionSpec,
  platform: DevicePlatform,
): string[] {
  const errors: string[] = [];
  if (!supportedTargets(platform).includes(mapping.target)) {
    errors.push(
      platform === 'android'
        ? '안드로이드에는 미리알림이 없어 내보내지 않아요. 캘린더로 바꿔 주세요.'
        : `이 기기에서는 ${TARGET_LABEL[mapping.target]}로 내보낼 수 없어요.`,
    );
  }
  const fields = new Map(spec.fields.map((f) => [f.key, f]));
  const roles: MappingRole[] = [...REQUIRED_ROLES, ...OPTIONAL_ROLES];
  for (const role of roles) {
    const key = mapping[role];
    if (key == null) {
      continue;
    }
    const label = roleLabel(role, mapping.target);
    const field = fields.get(key);
    if (!field) {
      errors.push(`${label} 필드 '${key}'가 컬렉션에 없어요.`);
    } else if (field.hidden) {
      errors.push(`${label} 필드 '${field.label}'는 숨긴 필드예요.`);
    } else if (!ROLE_TYPES[role].includes(field.type)) {
      errors.push(`${label} 칸에는 '${field.label}' 필드를 쓸 수 없어요.`);
    }
  }
  return errors;
}

/** 처음 설정할 때 미리 골라 둘 매핑. 시작에 쓸 날짜 필드가 없으면 null. */
export function suggestMapping(
  spec: CollectionSpec,
  collectionKey: string,
  platform: DevicePlatform,
): DeviceExportMapping | null {
  const starts = eligibleFields(spec, 'start_field');
  const titles = eligibleFields(spec, 'title_field');
  const primary = primaryField(spec);
  const title = titles.find((f) => f.key === primary?.key) ?? titles[0];
  const start = starts.find((f) => f.type === 'datetime') ?? starts[0];
  if (!title || !start) {
    return null;
  }
  const done = eligibleFields(spec, 'done_field')[0];
  const target: DeviceTarget = platform === 'ios' && done ? 'reminders' : 'calendar';
  return {
    collection: collectionKey,
    target,
    title_field: title.key,
    start_field: start.key,
    end_field: null,
    done_field: target === 'reminders' ? (done?.key ?? null) : null,
    notes_field: null,
  };
}

/** 저장할 config: 대상에서 안 쓰는 칸과 null 칸은 뺀다(diff가 깔끔하게 보인다). */
export function mappingToConfig(mapping: DeviceExportMapping): Record<string, string> {
  const used = new Set<MappingRole>(rolesForTarget(mapping.target));
  const config: Record<string, string> = {
    collection: mapping.collection,
    target: mapping.target,
  };
  for (const role of [...REQUIRED_ROLES, ...OPTIONAL_ROLES]) {
    const key = mapping[role];
    if (key && used.has(role)) {
      config[role] = key;
    }
  }
  return config;
}

type OutputLike = NonNullable<AgentConfig['outputs']>[number];

function isMappingFor(output: OutputLike, collectionKey: string): boolean {
  return (
    output.block === DEVICE_EXPORT_BLOCK &&
    typeof output.config === 'object' &&
    output.config !== null &&
    (output.config as { collection?: unknown }).collection === collectionKey
  );
}

/** 설정에서 이 컬렉션의 device_export 항목을 mapping으로 바꾼다(null이면 지운다). */
export function applyMappingToConfig(
  config: AgentConfig,
  collectionKey: string,
  mapping: DeviceExportMapping | null,
): AgentConfig {
  const outputs = config.outputs ?? [];
  const index = outputs.findIndex((o) => isMappingFor(o, collectionKey));
  const rest = outputs.filter((o) => !isMappingFor(o, collectionKey));
  if (!mapping) {
    return { ...config, outputs: rest };
  }
  const item: OutputLike = { block: DEVICE_EXPORT_BLOCK, config: mappingToConfig(mapping) };
  const next = [...rest];
  next.splice(index < 0 ? next.length : index, 0, item);
  return { ...config, outputs: next };
}

/** null·undefined 값을 지우고 키를 정렬한 JSON(서버가 채운 기본값 null과 비교하려고). */
function canonical(value: unknown): string {
  const strip = (v: unknown): unknown => {
    if (Array.isArray(v)) {
      return v.map(strip);
    }
    if (typeof v === 'object' && v !== null) {
      return Object.fromEntries(
        Object.entries(v as Record<string, unknown>)
          .filter(([, inner]) => inner !== null && inner !== undefined)
          .sort(([a], [b]) => a.localeCompare(b))
          .map(([k, inner]) => [k, strip(inner)]),
      );
    }
    return v;
  };
  return JSON.stringify(strip(value));
}

/**
 * 편집기(LLM)가 만든 수정안이 요청한 매핑과 정확히 같은지.
 * 이 컬렉션의 device_export 항목만 바뀌고 나머지 설정은 그대로여야 한다.
 * 다르면 화면이 적용을 막고 다시 만들게 한다.
 */
export function proposalMatchesMapping(
  current: AgentConfig,
  proposed: AgentConfig,
  collectionKey: string,
  mapping: DeviceExportMapping | null,
): boolean {
  const pick = (c: AgentConfig) =>
    (c.outputs ?? []).filter((o) => isMappingFor(o, collectionKey)).map((o) => o.config);
  const without = (c: AgentConfig) => ({
    ...c,
    outputs: (c.outputs ?? []).filter((o) => !isMappingFor(o, collectionKey)),
  });
  const wanted = mapping ? [mappingToConfig(mapping)] : [];
  const got = pick(proposed).map((raw) => {
    const parsed = parseMapping(raw);
    return parsed ? mappingToConfig(parsed) : raw;
  });
  return (
    canonical(got) === canonical(wanted) &&
    canonical(without(proposed)) === canonical(without(current))
  );
}

/**
 * "말로 바꾸기" 편집기에 보낼 요청문. 편집기는 수정안 → diff 미리보기 → 확인 흐름을 그대로 탄다.
 * 결과는 proposalMatchesMapping으로 다시 확인한다.
 */
export function mappingEditMessage(
  collectionName: string,
  collectionKey: string,
  mapping: DeviceExportMapping | null,
): string {
  const where = `outputs에서 block이 "${DEVICE_EXPORT_BLOCK}"이고 config.collection이 "${collectionKey}"인 항목`;
  if (!mapping) {
    return `'${collectionName}' 기기 내보내기를 끄고 싶어. ${where}을 삭제해줘. 다른 설정은 바꾸지 마.`;
  }
  return (
    `'${collectionName}' 기록을 폰 ${TARGET_LABEL[mapping.target]}로 내보내도록 설정해줘. ` +
    `${where}의 config를 아래 JSON과 정확히 같게 바꿔줘(없으면 outputs 끝에 trigger 없이 추가). ` +
    `다른 설정은 바꾸지 마.\nconfig: ${JSON.stringify(mappingToConfig(mapping))}`
  );
}

/** 화면 한 줄 요약. 예: "캘린더 · 제목 운동 · 시작 날짜" */
export function describeMapping(mapping: DeviceExportMapping, spec: CollectionSpec): string {
  const labels = new Map(spec.fields.map((f) => [f.key, f.label]));
  const parts = [TARGET_LABEL[mapping.target]];
  for (const role of rolesForTarget(mapping.target)) {
    const key = mapping[role];
    if (key) {
      parts.push(`${roleLabel(role, mapping.target)} ${labels.get(key) ?? key}`);
    }
  }
  return parts.join(' · ');
}
