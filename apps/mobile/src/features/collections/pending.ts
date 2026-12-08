/**
 * 빠른 입력(한 줄 텍스트 → 에이전트 실행) 결과에서 확인할 기록 후보를 꺼낸다(순수 로직).
 *
 * 실행 엔진은 설정의 steps를 순서대로 돌릴 뿐이고(text_input → llm_extract → save_records),
 * 앱은 결과의 records(저장 전 후보)와 saved_record_ids만 읽는다.
 */
import type { AgentConfig, RunOut } from '@/features/types';
import { seoulParts } from '@/lib/format';

import type { CollectionSpec, RecordCandidate } from './types';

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

// --- 입력 확인 시트(순수 로직) ---------------------------------------------------------

/**
 * 시트 제목: 냉장고 종류로 "새 지출"/"새 할 일"/"새 일정"을 고른다. 모르면 "새 {이름} 기록".
 * 원 단위 금액 필드가 있으면 지출, 이름에 할 일·일정이 들어가면 그것으로 본다.
 */
export function previewTitle(spec: CollectionSpec): string {
  const name = `${spec.name} ${spec.key}`.toLowerCase();
  if (spec.fields.some((f) => f.unit === '원') || /지출|가계|expense|spend/.test(name)) {
    return '새 지출';
  }
  if (/할\s?일|todo|task/.test(name)) return '새 할 일';
  if (/일정|약속|schedule|calendar|event/.test(name)) return '새 일정';
  return spec.name.endsWith('기록') ? `새 ${spec.name}` : `새 ${spec.name} 기록`;
}

/** 오전·오후를 말한 낱말. 하나라도 있으면 추정하지 않은 것으로 본다. */
const MERIDIEM_WORDS = /오전|오후|아침|점심|저녁|밤|새벽|낮|정오|자정|am|pm/i;
/** "4시", "4시 반", "4:30" 같은 1~12시 표현 */
const TWELVE_HOUR = /(?:^|[^\d])(1[0-2]|0?[1-9])\s*(?:시|:[0-5]\d)/;

/**
 * 원문에 1~12시만 있고 오전·오후 말이 없으면, 고른 쪽의 반대를 알려주는 꼬리말.
 * 시각이 없거나 오전·오후를 말했으면 null.
 */
export function meridiemHint(
  sourceText: string | null | undefined,
  occurredAt: string | null | undefined,
): string | null {
  if (!sourceText || !occurredAt) return null;
  if (MERIDIEM_WORDS.test(sourceText) || !TWELVE_HOUR.test(sourceText)) return null;
  return seoulParts(occurredAt).hour >= 12
    ? '오전이었다면 시간을 눌러 바꾸세요.'
    : '오후였다면 시간을 눌러 바꾸세요.';
}

/** 같은 날 같은 분에서 오전↔오후만 바꾼다(12시간 앞뒤로). */
export function flipMeridiem(iso: string): string {
  const shift = seoulParts(iso).hour >= 12 ? -12 : 12;
  return new Date(new Date(iso).getTime() + shift * 60 * 60 * 1000).toISOString();
}

/** "오후 4:00" (Asia/Seoul) */
export function meridiemTime(iso: string): string {
  const { hour, minute } = seoulParts(iso);
  const h12 = hour % 12 === 0 ? 12 : hour % 12;
  return `${hour < 12 ? '오전' : '오후'} ${h12}:${String(minute).padStart(2, '0')}`;
}

export type Repeat = NonNullable<RecordCandidate['repeat']>;

/** 반복 고르기 순서와 이름. */
export const REPEAT_CHOICES: readonly { value: Repeat; label: string }[] = [
  { value: 'daily', label: '매일' },
  { value: 'weekly', label: '매주' },
  { value: 'monthly', label: '매달' },
  { value: 'yearly', label: '매년' },
];

/** 알림 시점 고르기(분). 원문 값이 목록에 없으면 그 값도 넣어 보여준다. */
export const OFFSET_CHOICES: readonly number[] = [10, 30, 60, 120, 1440];

export function repeatName(repeat: Repeat): string {
  return REPEAT_CHOICES.find((c) => c.value === repeat)?.label ?? repeat;
}

/** 30 → "30분 전", 90 → "1시간 30분 전", 1440 → "하루 전", 2880 → "2일 전" */
export function offsetLabel(minutes: number): string {
  if (minutes % 1440 === 0) return minutes === 1440 ? '하루 전' : `${minutes / 1440}일 전`;
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const rest = minutes % 60;
  const parts = [days ? `${days}일` : '', hours ? `${hours}시간` : '', rest ? `${rest}분` : ''];
  return `${parts.filter(Boolean).join(' ')} 전`;
}

/** 고를 알림 시점 목록(원문 값 포함, 오름차순). */
export function offsetChoices(current: number | null | undefined): number[] {
  const all = new Set(OFFSET_CHOICES);
  if (current) all.add(current);
  return [...all].sort((a, b) => a - b);
}
