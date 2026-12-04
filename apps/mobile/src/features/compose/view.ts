import { ApiError } from '@/api/client';
import { errorMessage } from '@/features/api';
import type { ComposeProposal } from './api';

export const EXAMPLES = [
  '아침 8시 저녁 9시에 약 먹으라고 알려줘',
  '매일 물 마신 거 기록하고 밤 9시에 몇 잔인지 알려줘',
  '할 일 안 끝나면 계속 알려줘',
];

interface CardView {
  key: string;
  icon: string;
  category: string;
  displayName: string;
  summary: string;
  section: 'steps' | 'outputs';
  index: number;
  ingredients: CardView[];
}

export interface ComposeView {
  name: string;
  box: string;
  cards: CardView[];
  notes: string[];
  unsupported: string[];
  canSave: boolean;
}

/** 서버 제안을 미리보기 화면 문구로 바꾼다. */
export function composeView(p: ComposeProposal): ComposeView {
  const positions = { steps: 0, outputs: 0 };
  function cardView(c: ComposeProposal['cards'][number], index: number): CardView {
    return {
      key: `${c.section}-${index}`,
      icon: c.icon,
      category: c.category,
      displayName: c.display_name,
      summary: c.summary,
      section: c.section,
      index,
      ingredients: c.ingredients?.map((child, offset) => cardView(child, index + offset)) ?? [],
    };
  }
  return {
    name: p.name,
    box: p.lunchbox.is_new
      ? `새 도시락 「${p.lunchbox.name}」에 담겨요`
      : `「${p.lunchbox.name}」에 담겨요`,
    cards: p.cards.map((c) => {
      const index = positions[c.section];
      positions[c.section] += c.ingredients?.length || 1;
      return cardView(c, index);
    }),
    notes: [
      ...p.reused_collections.map((c) => `냉장고에서 가져옴: ${c.name}`),
      ...p.new_collections.map(
        (c) => `새로 만들 기록: ${c.name}` + (c.fields.length ? `(${c.fields.join(', ')})` : ''),
      ),
    ],
    unsupported: p.unsupported.map((u) => `아직 못 하는 일: ${u}`),
    canSave: p.proposal_id != null && p.cards.length > 0,
  };
}

const NO_AI = '오늘 AI 사용량을 다 썼어요';

/** 말로 만들기 오류 문구. AI 한도 초과·키 없음(503)은 기존 문구로 안내한다. */
export function composeErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 503) {
      return typeof error.detail === 'string' && error.detail.includes('사용량')
        ? NO_AI
        : 'AI를 지금 쓸 수 없어요. 잠시 후 다시 시도해 주세요.';
    }
    if (error.status === 409) return '이미 담은 반찬이에요.';
    if (error.status === 410) return '30분이 지나 만료됐어요. 다시 말해 주세요.';
    const detail = error.detail as { message?: unknown } | undefined;
    if (error.status === 422 && typeof detail?.message === 'string') return detail.message;
  }
  return errorMessage(error);
}
