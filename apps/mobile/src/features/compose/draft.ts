import type { AgentConfig } from '@/features/types';
import type { ComposeProposal } from './api';

/** 확정 전 제안을 조립 화면으로 넘긴다(저장 안 된 초안). 화면 전환 동안만 메모리에 둔다. */
export interface Draft {
  proposalId: string;
  config: AgentConfig;
  proposal: ComposeProposal;
  edit?: { section: 'steps' | 'outputs'; index: number };
}
let current: Draft | null = null;
export const setDraft = (draft: Draft | null) => {
  current = draft;
};
export const getDraft = () => current;
