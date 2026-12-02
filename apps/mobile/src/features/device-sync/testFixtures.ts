/** 기기 내보내기 테스트용 데이터(테스트에서만 쓴다). */
import type { CollectionSpec, RecordOut } from '@/features/collections/types';

import type { DeviceExportMapping, ResolvedMapping } from './types';

/** 어떤 템플릿과도 관계없는 테스트용 컬렉션. 날짜·시각·bool·숨김 필드를 골고루 둔다. */
export const TASKS: CollectionSpec = {
  key: 'tasks',
  name: '할 일',
  fields: [
    { key: 'title', label: '제목', type: 'text', required: true, hidden: false },
    { key: 'due', label: '마감', type: 'datetime', required: false, hidden: false },
    { key: 'day', label: '날짜', type: 'date', required: false, hidden: false },
    { key: 'until', label: '끝', type: 'datetime', required: false, hidden: false },
    { key: 'last_day', label: '마지막 날', type: 'date', required: false, hidden: false },
    { key: 'done', label: '완료', type: 'bool', required: false, hidden: false },
    { key: 'memo', label: '메모', type: 'text', required: false, hidden: false },
    { key: 'tags', label: '태그', type: 'tags', required: false, hidden: false },
    { key: 'old_due', label: '옛 마감', type: 'datetime', required: false, hidden: true },
    {
      key: 'left_min',
      label: '남은 분',
      type: 'computed',
      formula: "date_diff(due, until, '분')",
      required: false,
      hidden: false,
    },
  ],
  display: { primary_field: 'title', summaries: [] },
} as CollectionSpec;

export const CAL_MAPPING: DeviceExportMapping = {
  collection: 'tasks',
  target: 'calendar',
  title_field: 'title',
  start_field: 'due',
  end_field: 'until',
  done_field: null,
  notes_field: 'memo',
};

export const REM_MAPPING: DeviceExportMapping = {
  collection: 'tasks',
  target: 'reminders',
  title_field: 'title',
  start_field: 'due',
  done_field: 'done',
  notes_field: 'memo',
};

export function resolved(mapping: DeviceExportMapping = CAL_MAPPING): ResolvedMapping {
  return {
    agentId: 1,
    agentName: '할 일 관리',
    collectionId: 7,
    collectionName: '할 일',
    spec: TASKS,
    mapping,
  };
}

export function record(id: number, data: Record<string, unknown>): RecordOut {
  return {
    id,
    collection_id: 7,
    occurred_at: '2026-12-01T00:00:00Z',
    data,
    source: 'manual',
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  } as RecordOut;
}
