/** 실행 이력(RunOut)을 한 줄 요약으로. */
import type { RunOut, RunOutputSummary } from '@/features/types';

export const RUN_STATUS_LABEL: Record<RunOut['status'], string> = {
  running: '실행 중',
  succeeded: '완료',
  failed: '실패',
  skipped_llm: 'AI 사용 불가로 건너뜀',
};

export const RUN_TRIGGER_LABEL: Record<RunOut['trigger'], string> = {
  manual_input: '직접 입력',
  schedule: '예약 실행',
  data_changed: '데이터 변경',
};

export function runStatusTone(status: RunOut['status']): 'green' | 'red' | 'orange' | 'blue' {
  switch (status) {
    case 'succeeded':
      return 'green';
    case 'failed':
      return 'red';
    case 'skipped_llm':
      return 'orange';
    default:
      return 'blue';
  }
}

export function summarizeRun(run: RunOut): string {
  if (run.status === 'failed' || run.status === 'skipped_llm') {
    return run.error ?? RUN_STATUS_LABEL[run.status];
  }
  if (run.status === 'running') {
    return '실행하고 있어요';
  }
  const summary = (run.output_summary ?? {}) as RunOutputSummary;
  const parts: string[] = [];
  const saved = summary.saved_transaction_ids?.length ?? 0;
  const pending = summary.pending?.length ?? 0;
  const failures = summary.parse_failures?.length ?? 0;
  if (saved) parts.push(`거래 ${saved}건 저장`);
  if (pending) parts.push(`${pending}건 확인 대기`);
  if (failures) parts.push(`${failures}건 읽기 실패`);
  if (summary.report) parts.push('리포트 작성');
  if (summary.notifications?.length) parts.push(`알림 ${summary.notifications.length}개 예약`);
  return parts.length ? parts.join(' · ') : '바뀐 내용 없음';
}
