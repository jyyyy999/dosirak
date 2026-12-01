/** 범용 기록 저장소(G0) 타입. 서버 OpenAPI 스키마(`npm run gen:api`)에서 가져온다. */
import type { Schemas } from '@/api/client';
import type { RunOut } from '@/features/types';

export type Collection = Schemas['CollectionOut'];
export type CollectionSpec = Schemas['CollectionSpec'];
export type CollectionField = Schemas['CollectionField'];
export type CollectionSummary = Schemas['CollectionSummary'];
export type FieldType = CollectionField['type'];
export type SummaryAgg = CollectionSummary['agg'];
export type SummaryPeriod = CollectionSummary['period'];

export type RecordOut = Schemas['RecordOut'];
export type RecordPage = Schemas['RecordPage'];
export type RecordCreate = Schemas['RecordCreate'];
export type RecordUpdate = Schemas['RecordUpdate'];
export type CollectionSummaryOut = Schemas['CollectionSummaryOut'];
export type SummaryItemOut = Schemas['SummaryItemOut'];

/** 기록 data. 필드 key → JSON 값(서버 validate_record가 정규화한 값). */
export type RecordData = Record<string, unknown>;

/**
 * 추출 블록(llm_extract)이 만든 저장 전 기록 후보. backend/app/schemas/data.py `RecordCandidate`.
 * TODO(g1): 서버 OpenAPI에 RecordCandidate가 올라가면 Schemas['RecordCandidate']로 바꾼다.
 */
export type RecordCandidate = {
  collection: string;
  occurred_at?: string | null;
  data: RecordData;
  confidence?: number | null;
  pending_reason?: string | null;
  /** 추정한 필드 key 목록(선택). 서버가 채우면 필드 옆에 "추정"을 표시한다. */
  estimated_fields?: string[] | null;
};

/**
 * 기록 블록 실행 결과. 엔진(runner)이 output_summary에 records·saved_record_ids를 남겨야 한다.
 * TODO(w1): RunOutputSummary에 records·saved_record_ids가 올라가면 이 확장을 지운다.
 */
export type RecordRunSummary = NonNullable<RunOut['output_summary']> & {
  records?: RecordCandidate[];
  saved_record_ids?: number[];
};

/** 422 응답 detail(RecordErrorDetail). errors는 {필드 key: 한국어 사유}. */
export type RecordErrorDetail = { message: string; errors: Record<string, string> };
