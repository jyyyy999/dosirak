import { apiFetch, type Schemas } from '@/api/client';

export type ComposeProposal = Schemas['ComposeProposal'];
export type ComposeCard = Schemas['ComposeCard'];
export type Preview = Schemas['Preview'];

export const proposeAgent = (body: Schemas['ComposeRequest']) =>
  apiFetch<ComposeProposal>('/agents/compose/propose', { method: 'POST', json: body });

export const confirmAgent = (body: Schemas['ComposeConfirmRequest']) =>
  apiFetch<Schemas['AgentDetail']>('/agents/compose/confirm', { method: 'POST', json: body });

export const validateDraft = (body: Schemas['ComposeValidateRequest']) =>
  apiFetch<Preview>('/agents/compose/validate', { method: 'POST', json: body });
