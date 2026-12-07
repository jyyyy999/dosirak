/**
 * 가계부 에이전트 실행 결과 중 사용자 확인이 필요한 후보(pending)를 화면 사이에 넘기는 저장소.
 * 실행 → 미리보기 화면 → 확정 흐름과, 오프라인 큐가 나중에 보낸 실행 결과가 여기에 쌓인다.
 */
import { useSyncExternalStore } from 'react';

import type { ParseFailure, RunOut, TransactionCandidate } from './types';

export type PendingBatch = {
  runId: number;
  agentId: number;
  candidates: TransactionCandidate[];
  savedCount: number;
  failures: ParseFailure[];
  createdAt: string;
  /** 결제 문자로 넣었을 때 원문(확인 시트 위 회색 상자). 이 폰 메모리에만 둔다. */
  sourceText?: string;
};

let batches: PendingBatch[] = [];
const listeners = new Set<() => void>();

function emit(): void {
  listeners.forEach((l) => l());
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function getPendingBatches(): PendingBatch[] {
  return batches;
}

/** 실행 결과에서 pending·저장 수·읽기 실패를 꺼낸다. */
export function batchFromRun(run: RunOut): PendingBatch {
  const summary = run.output_summary ?? {};
  return {
    runId: run.id,
    agentId: run.agent_id,
    candidates: summary.pending ?? [],
    savedCount: summary.saved_transaction_ids?.length ?? 0,
    failures: summary.parse_failures ?? [],
    createdAt: run.started_at,
  };
}

export function addPendingBatch(batch: PendingBatch): void {
  batches = [batch, ...batches.filter((b) => b.runId !== batch.runId)];
  emit();
}

export function removePendingBatch(runId: number): void {
  batches = batches.filter((b) => b.runId !== runId);
  emit();
}

export function clearPendingBatches(): void {
  batches = [];
  emit();
}

export function usePendingBatches(): PendingBatch[] {
  return useSyncExternalStore(subscribe, getPendingBatches, getPendingBatches);
}

export function usePendingBatch(runId: number): PendingBatch | undefined {
  return usePendingBatches().find((b) => b.runId === runId);
}
