/**
 * 가계부 에이전트 실행(결제 문자·파일) → 확인 대기 후보를 pending 저장소에 넣는 공용 로직.
 * 화면은 결과(kind)에 따라 미리보기로 이동하거나 안내만 띄운다.
 */
import { useMutation } from '@tanstack/react-query';
import { useRouter } from 'expo-router';
import { Alert } from 'react-native';

import { submitOrQueue } from '@/offline/queue';

import * as api from './api';
import { addPendingBatch, batchFromRun, type PendingBatch } from './pendingStore';
import { useInvalidateLedger } from './queries';
import type { RunOut } from './types';

/** 서버 MAX_UPLOAD_BYTES 기본값(10MB)과 맞춘다. */
export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;

const ALLOWED: Record<api.UploadKind, { mimes: string[]; extensions: string[] }> = {
  statement_file: {
    mimes: [
      'text/csv',
      'text/comma-separated-values',

      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    ],
    extensions: ['csv', 'xlsx'],
  },
  receipt_image: {
    mimes: ['image/jpeg', 'image/png', 'image/heic', 'image/webp'],
    extensions: ['jpg', 'jpeg', 'png', 'heic', 'webp'],
  },
};

/** 업로드 전에 앱에서도 크기·형식을 확인한다. 문제가 없으면 null. */
export function validateUpload(
  kind: api.UploadKind,
  file: { name: string; mimeType?: string | null; size?: number | null },
): string | null {
  if (file.size != null && file.size > MAX_UPLOAD_BYTES) {
    return '파일이 너무 커요. 10MB 이하로 올려 주세요.';
  }
  const rule = ALLOWED[kind];
  const ext = file.name.split('.').pop()?.toLowerCase() ?? '';
  const mimeOk = file.mimeType ? rule.mimes.includes(file.mimeType.toLowerCase()) : false;
  if (!mimeOk && !rule.extensions.includes(ext)) {
    return kind === 'statement_file'
      ? 'CSV 또는 엑셀(xlsx) 파일만 올릴 수 있어요.'
      : 'JPG, PNG, HEIC, WEBP 사진만 올릴 수 있어요.';
  }
  return null;
}

export type LedgerRunOutcome =
  | { kind: 'review'; batch: PendingBatch }
  | { kind: 'saved'; count: number }
  | { kind: 'queued' }
  | { kind: 'failed'; message: string };

export function outcomeFromRun(run: RunOut, sourceText?: string): LedgerRunOutcome {
  if (run.status === 'failed' || run.status === 'skipped_llm') {
    return { kind: 'failed', message: run.error ?? '실행하지 못했어요.' };
  }
  const batch = sourceText ? { ...batchFromRun(run), sourceText } : batchFromRun(run);
  if (batch.candidates.length > 0 || batch.failures.length > 0) {
    addPendingBatch(batch);
    return { kind: 'review', batch };
  }
  return { kind: 'saved', count: batch.savedCount };
}

export type LedgerRunInput =
  { type: 'text'; text: string } | { type: 'file'; kind: api.UploadKind; file: api.LocalFile };

export function useLedgerRun(agentId: number | undefined) {
  const invalidate = useInvalidateLedger();
  return useMutation({
    mutationFn: async (input: LedgerRunInput): Promise<LedgerRunOutcome> => {
      if (!agentId) {
        throw new Error('가계부 에이전트가 없어요.');
      }
      if (input.type === 'file') {
        return outcomeFromRun(await api.runAgentUpload(agentId, input.kind, input.file));
      }
      const count = input.text.split(/\n\s*\n/).filter((m) => m.trim()).length;
      const result = await submitOrQueue(
        { type: 'runAgent', agentId, input: { sms_text: input.text } },
        `결제 문자 ${count}건`,
        () => api.runAgent(agentId, { sms_text: input.text }),
      );
      if (result.status === 'queued') {
        return { kind: 'queued' };
      }
      return outcomeFromRun(result.result, input.text);
    },
    onSuccess: invalidate,
  });
}

/** 실행 결과에 맞춰 미리보기로 이동하거나 안내를 띄운다. */
export function useLedgerOutcome() {
  const router = useRouter();
  return (outcome: LedgerRunOutcome) => {
    switch (outcome.kind) {
      case 'review':
        router.replace({
          pathname: '/ledger/pending',
          params: { runId: String(outcome.batch.runId) },
        });
        return;
      case 'saved':
        Alert.alert(
          outcome.count > 0 ? `${outcome.count}건을 저장했어요` : '저장할 거래가 없었어요',
        );
        router.back();
        return;
      case 'queued':
        Alert.alert('오프라인이라 저장해 두었어요', '인터넷에 다시 연결되면 자동으로 보낼게요.');
        router.back();
        return;
      case 'failed':
        Alert.alert('처리하지 못했어요', outcome.message);
    }
  };
}
