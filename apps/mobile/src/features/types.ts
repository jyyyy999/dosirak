import type { Schemas } from '@/api/client';

export type AgentConfig = Schemas['AgentConfig'];
export type AgentOut = Schemas['AgentOut'];
export type AgentDetail = Schemas['AgentDetail'];
export type AgentUpdate = Schemas['AgentUpdate'];
export type AgentCreate = Schemas['AgentCreate'];
export type AgentVersion = Schemas['AgentVersionOut'];
export type RunOut = Schemas['RunOut'];
export type TemplateOut = Schemas['TemplateOut'];
export type EditProposal = Schemas['EditProposal'];
export type StepSpec = Schemas['StepSpec'];
export type OutputSpec = Schemas['OutputSpec'];
export type Trigger = NonNullable<AgentConfig['triggers']>[number];

export type Transaction = Schemas['TransactionOut'];
export type TransactionCreate = Schemas['TransactionCreate'];
export type TransactionUpdate = Schemas['TransactionUpdate'];
export type TransactionCandidate = Schemas['TransactionCandidate'];
export type TransactionConfirmResponse = Schemas['TransactionConfirmResponse'];

export type WeeklyReport = Schemas['WeeklyReport'];
export type MonthlyReport = Schemas['MonthlyReport'];
export type CategoryAmount = Schemas['CategoryAmount'];
export type DailyAmount = Schemas['DailyAmount'];
export type UsageSummary = Schemas['UsageSummary'];

export type Course = Schemas['CourseOut'];
export type CourseCreate = Schemas['CourseCreate'];
export type CourseUpdate = Schemas['CourseUpdate'];
export type Assignment = Schemas['AssignmentOut'];
export type AssignmentCreate = Schemas['AssignmentCreate'];
export type AssignmentUpdate = Schemas['AssignmentUpdate'];

/** 리포트 API에는 아직 AI 코멘트가 없다. 들어오면 보여주고, 없으면(null) 카드를 숨긴다. */
// TODO(w8): 리포트 응답에 comment 필드가 생기면 스키마 타입으로 바꾼다.
export type WithComment<T> = T & { comment?: string | null };

/** 실행 결과 output_summary에서 앱이 읽는 키(app.engine.runner 참고). */
export type RunOutputSummary = {
  saved_transaction_ids?: number[];
  pending?: TransactionCandidate[];
  report?: Record<string, unknown> & { comment?: string | null };
  notifications?: unknown[];
  push?: unknown;
  /** sms_parse의 읽지 못한 문자. 엔진이 아직 output_summary에 넣지 않는다. */
  // TODO(w8): 엔진이 parse_failures를 output_summary에 넣으면 그대로 표시된다.
  parse_failures?: { message_index: number; reason: string }[];
};

export const INPUT_KINDS = ['sms_text', 'statement_file', 'receipt_image'] as const;
export type InputKind = (typeof INPUT_KINDS)[number];
