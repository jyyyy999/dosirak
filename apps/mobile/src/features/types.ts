import type { Schemas } from '@/api/client';

export type AgentConfig = Schemas['AgentConfig'];
export type AgentOut = Schemas['AgentOut'];
export type AgentListItem = Schemas['AgentListItem'];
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
export type AssignmentImportRequest = Schemas['AssignmentImportRequest'];
export type AssignmentImportResult = Schemas['AssignmentImportResult'];

/** 기존 설정 요약 카드가 사용하는 카탈로그 필드. */
export type BlockMetadata = Pick<
  Schemas['BlockMetadata'],
  'name' | 'label' | 'description' | 'config_schema'
>;
export type ParseFailure = Schemas['ParseFailure'];

export const INPUT_KINDS = ['sms_text', 'statement_file', 'receipt_image'] as const;
export type InputKind = (typeof INPUT_KINDS)[number];
