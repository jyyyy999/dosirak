/** 범용 기록 저장소(G0) 타입. 서버 OpenAPI 스키마(`npm run gen:api`)에서 가져온다. */
import type { Schemas } from '@/api/client';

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

export type RecordCandidate = Schemas['RecordCandidate'];

/** 422 응답 detail(RecordErrorDetail). errors는 {필드 key: 한국어 사유}. */
export type RecordErrorDetail = { message: string; errors: Record<string, string> };
