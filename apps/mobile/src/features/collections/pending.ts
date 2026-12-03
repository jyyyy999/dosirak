/**
 * 빠른 입력(한 줄 텍스트 → 에이전트 실행) 결과에서 확인할 기록 후보를 꺼낸다(순수 로직).
 *
 * 실행 엔진은 설정의 steps를 순서대로 돌릴 뿐이고(text_input → llm_extract → save_records),
 * 앱은 결과의 records(저장 전 후보)와 saved_record_ids만 읽는다.
 */
import type { AgentConfig, RunOut } from '@/features/types';

import type { RecordCandidate } from './types';

/** save_records의 기본 min_confidence와 같다. 이보다 낮으면 "추정"으로 보여준다. */
export const ESTIMATE_CONFIDENCE = 0.7;

/** 에이전트가 텍스트 직접 입력(manual_input accepts "text")을 받는지. */
export function acceptsText(config: AgentConfig | null | undefined): boolean {
  return (config?.triggers ?? []).some(
    (t) => t.type === 'manual_input' && (t.accepts ?? []).includes('text'),
  );
}

export type QuickRunResult = {
  /** 이번 실행에서 바로 저장된 기록 수 */
  saved: number;
  /** 사용자가 확인하고 저장할 후보(이 컬렉션 것만) */
  pending: RecordCandidate[];
};

/**
 * 실행 결과 → 저장 수와 확인할 후보.
 * - save_records가 돌았으면(saved_record_ids 있음) records에 남은 것은 저장 못 한 후보다.
 * - 저장 블록이 없으면(saved_record_ids 없음) records 전부가 확인할 후보다.
 */
export function readQuickRun(run: RunOut, collectionKey: string): QuickRunResult {
  const summary = run.output_summary ?? {};
  const candidates = (summary.records ?? []).filter((c) => c.collection === collectionKey);
  return { saved: summary.saved_record_ids?.length ?? 0, pending: candidates };
}

/** 후보 전체가 추정인지(신뢰도 낮음). */
export function isLowConfidence(candidate: RecordCandidate): boolean {
  return typeof candidate.confidence === 'number' && candidate.confidence < ESTIMATE_CONFIDENCE;
}

/** 필드 값이 추정인지: 서버가 estimated_fields로 표시했거나, 후보 신뢰도가 낮고 값이 있으면. */
export function isEstimatedField(candidate: RecordCandidate, key: string): boolean {
  if (candidate.estimated_fields?.includes(key)) return true;
  const value = candidate.data?.[key];
  return isLowConfidence(candidate) && value !== undefined && value !== null;
}

/** 실행이 실패·건너뜀이면 보여줄 문구, 성공이면 null. */
export function runFailureMessage(run: RunOut): string | null {
  if (run.status === 'failed') return run.error ?? '실행하지 못했어요';
  if (run.status === 'skipped_llm') {
    if (run.error === '오늘 AI 사용량을 다 썼어요') return run.error;
    return 'AI를 지금 쓸 수 없어서 내용을 읽지 못했어요. 직접 입력으로 저장해 주세요.';
  }
  return null;
}
