/** 테스트용 컬렉션·기록 샘플. 앱 코드에서 import하지 않는다. */
import type { AgentConfig, RunOut } from '@/features/types';

import type { Collection, CollectionSpec, RecordOut } from './types';

export const WORKOUT_SPEC: CollectionSpec = {
  key: 'workout',
  name: '운동 기록',
  fields: [
    { key: 'exercise', label: '종목', type: 'text', required: true, hidden: false },
    { key: 'weight', label: '무게', type: 'number', unit: 'kg', required: false, hidden: false },
    { key: 'reps', label: '횟수', type: 'integer', unit: '회', required: false, hidden: false },
    { key: 'minutes', label: '운동 시간', type: 'duration_min', required: false, hidden: false },
    { key: 'done', label: '완료', type: 'bool', required: false, hidden: false },
    {
      key: 'part',
      label: '부위',
      type: 'select',
      options: ['상체', '하체', '유산소'],
      required: false,
      hidden: false,
    },
    { key: 'tags', label: '태그', type: 'tags', required: false, hidden: false },
    { key: 'memo', label: '메모(옛 필드)', type: 'text', required: false, hidden: true },
  ],
  display: {
    primary_field: 'exercise',
    summaries: [
      { field: 'minutes', agg: 'sum', period: 'week', label: '이번 주 운동' },
      { field: null, agg: 'count', period: 'day', label: '오늘 기록' },
      { field: 'weight', agg: 'max', period: 'week', label: '최고 무게' },
    ],
  },
};

export const WORKOUT: Collection = {
  id: 7,
  agent_id: 3,
  key: 'workout',
  name: '운동 기록',
  spec: WORKOUT_SPEC,
  archived: false,
  created_at: '2026-11-01T00:00:00Z',
  updated_at: '2026-11-01T00:00:00Z',
};

export function record(id: number, occurredAt: string, data: Record<string, unknown>): RecordOut {
  return {
    id,
    collection_id: 7,
    occurred_at: occurredAt,
    data,
    source: 'manual',
    created_at: occurredAt,
    updated_at: occurredAt,
  };
}

/** 텍스트 입력 → 추출 → 저장 순서의 기록 에이전트 설정 */
export const WORKOUT_AGENT_CONFIG: AgentConfig = {
  name: '운동 기록',
  triggers: [{ type: 'manual_input', accepts: ['text'] }],
  steps: [
    { block: 'text_input', config: {} },
    { block: 'llm_extract', config: { collection: 'workout' } },
    { block: 'save_records', config: {} },
  ],
  outputs: [],
  collections: [WORKOUT_SPEC],
};

export const WORKOUT_AGENT = {
  id: 3,
  name: '운동 기록',
  template_key: null,
  current_version_id: 30,
  current_version: 1,
  enabled: true,
  created_at: '2026-11-01T00:00:00Z',
  config: WORKOUT_AGENT_CONFIG,
};

export function run(
  outputSummary: Record<string, unknown>,
  status: RunOut['status'] = 'succeeded',
) {
  return {
    id: 99,
    agent_id: 3,
    version_id: 30,
    trigger: 'manual_input',
    status,
    input_summary: '입력 항목 1개',
    output_summary: outputSummary,
    error: status === 'failed' ? 'llm_extract: 실패' : null,
    started_at: '2026-12-01T00:00:00Z',
    finished_at: '2026-12-01T00:00:01Z',
  } as RunOut;
}
