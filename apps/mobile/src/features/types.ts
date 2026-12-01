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
// 문자 파서가 일시·금액을 추정했을 때 서버가 후보에 덧붙이는 표시.
// TODO(w3): 서버 공용 스키마(TransactionCandidate)에 필드가 올라가면 이 확장을 지운다.
export type TransactionCandidate = Schemas['TransactionCandidate'] & {
  occurred_at_estimated?: boolean;
  amount_estimated?: boolean;
};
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

export type BlockMetadata = Schemas['BlockMetadata'];
export type ParseFailure = Schemas['ParseFailure'];

export const INPUT_KINDS = ['sms_text', 'statement_file', 'receipt_image'] as const;
export type InputKind = (typeof INPUT_KINDS)[number];
