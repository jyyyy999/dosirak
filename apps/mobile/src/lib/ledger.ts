/** 가계부 화면용 순수 로직: 날짜별 묶기, 후보 중복 표시. */
import type { Transaction, TransactionCandidate } from '@/features/types';

import { TILE_ORDER, type TileColor } from '@/theme/tokens';

import { formatDateHeader, seoulDateKey } from './format';

export const DEFAULT_CATEGORIES = [
  '식비',
  '카페',
  '교통',
  '쇼핑',
  '생활',
  '문화',
  '의료',
  '교육',
  '기타',
] as const;

export const CATEGORY_EMOJI: Record<string, string> = {
  식비: '🍚',
  카페: '☕️',
  교통: '🚌',
  쇼핑: '🛍️',
  생활: '🧺',
  문화: '🎬',
  의료: '💊',
  교육: '📖',
  기타: '📦',
  미분류: '❔',
};

export function categoryEmoji(category: string | null | undefined): string {
  return CATEGORY_EMOJI[category ?? '미분류'] ?? '📦';
}

export type LedgerSection = {
  key: string;
  title: string;
  /** 그날 지출 합계(취소는 음수라 자동으로 빠진다) */
  total: number;
  data: Transaction[];
};

/** occurred_at(Asia/Seoul) 날짜별로 묶는다. 최신 날짜·최신 시각 순. */
export function groupByDate(items: Transaction[], now: Date = new Date()): LedgerSection[] {
  const map = new Map<string, Transaction[]>();
  for (const item of items) {
    const key = seoulDateKey(item.occurred_at);
    const list = map.get(key) ?? [];
    list.push(item);
    map.set(key, list);
  }
  return [...map.entries()]
    .sort(([a], [b]) => (a < b ? 1 : -1))
    .map(([key, data]) => ({
      key,
      title: formatDateHeader(key, now),
      total: data.reduce((sum, t) => sum + t.amount, 0),
      data: [...data].sort((a, b) => (a.occurred_at < b.occurred_at ? 1 : -1)),
    }));
}

export function sumAmount(items: { amount: number }[]): number {
  return items.reduce((sum, t) => sum + t.amount, 0);
}

type Comparable = { occurred_at: string; amount: number; merchant: string };

function sameMinute(a: string, b: string): boolean {
  return Math.abs(new Date(a).getTime() - new Date(b).getTime()) < 60_000;
}

function sameTransaction(a: Comparable, b: Comparable): boolean {
  return (
    a.amount === b.amount &&
    a.merchant.trim() === b.merchant.trim() &&
    sameMinute(a.occurred_at, b.occurred_at)
  );
}

export type CandidateStatus = 'ok' | 'duplicate' | 'needs_review';

export type ReviewedCandidate = {
  key: string;
  candidate: TransactionCandidate;
  status: CandidateStatus;
  /** 사용자에게 보여줄 이유 */
  reason: string | null;
};

/**
 * 확인 대기 후보에 상태를 붙인다.
 * - 이미 저장된 거래나 같은 목록 앞쪽 후보와 같으면(같은 분·가맹점·금액) 중복
 * - pending_reason이 있거나 필수값이 비면 확인 필요
 */
export function reviewCandidates(
  candidates: TransactionCandidate[],
  existing: Comparable[] = [],
): ReviewedCandidate[] {
  const seen: TransactionCandidate[] = [];
  return candidates.map((candidate, i) => {
    const key = `${i}-${candidate.dedup_hash ?? candidate.occurred_at}`;
    const duplicate =
      existing.some((e) => sameTransaction(e, candidate)) ||
      seen.some((s) => sameTransaction(s, candidate)) ||
      (candidate.pending_reason ?? '').includes('중복');
    seen.push(candidate);
    if (duplicate) {
      return { key, candidate, status: 'duplicate', reason: '이미 있는 거래 같아요' };
    }
    if (candidate.pending_reason || !candidate.merchant.trim() || candidate.amount === 0) {
      return {
        key,
        candidate,
        status: 'needs_review',
        reason: candidate.pending_reason ?? '값을 확인해 주세요',
      };
    }
    return { key, candidate, status: 'ok', reason: null };
  });
}

/** 분류 색 점: 기본 분류 순서대로 돌아가며, 미분류·모르는 분류는 회색. */
export function categoryColor(category: string | null | undefined): TileColor {
  const i = (DEFAULT_CATEGORIES as readonly string[]).indexOf(category ?? '');
  if (i < 0 || category === '기타') return 'gray';
  return TILE_ORDER[i % (TILE_ORDER.length - 1)] ?? 'gray';
}
