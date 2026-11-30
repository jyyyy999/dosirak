import type { Transaction, TransactionCandidate } from '@/features/types';

import { groupByDate, reviewCandidates } from '../ledger';

function tx(id: number, occurred_at: string, amount: number, merchant = '가게'): Transaction {
  return {
    id,
    occurred_at,
    amount,
    merchant,
    category: null,
    payment_method: null,
    source: 'manual',
    memo: null,
    created_at: occurred_at,
  };
}

function cand(partial: Partial<TransactionCandidate>): TransactionCandidate {
  return {
    occurred_at: '2026-11-30T03:00:00Z',
    amount: 4500,
    merchant: '카페',
    source: 'sms',
    ...partial,
  } as TransactionCandidate;
}

describe('groupByDate', () => {
  it('서울 날짜별로 묶고 최신 날짜·시각 순, 합계는 취소를 뺀다', () => {
    const now = new Date('2026-11-30T05:00:00Z');
    const sections = groupByDate(
      [
        tx(1, '2026-11-29T01:00:00Z', 1000),
        tx(2, '2026-11-29T16:00:00Z', 3000), // 서울 11/30 01시
        tx(3, '2026-11-30T02:00:00Z', 5000),
        tx(4, '2026-11-29T02:00:00Z', -1000),
      ],
      now,
    );
    expect(sections.map((s) => s.key)).toEqual(['2026-11-30', '2026-11-29']);
    expect(sections[0]?.data.map((t) => t.id)).toEqual([3, 2]);
    expect(sections[0]?.total).toBe(8000);
    expect(sections[1]?.total).toBe(0);
    expect(sections[0]?.title).toBe('오늘 · 11월 30일 (월)');
  });
});

describe('reviewCandidates', () => {
  it('이미 있는 거래와 같은 후보는 중복, pending_reason이 있으면 확인 필요', () => {
    const existing = [tx(1, '2026-11-30T03:00:00Z', 4500, '카페')];
    const result = reviewCandidates(
      [
        cand({}),
        cand({ merchant: '서점', amount: 12000, pending_reason: '금액을 확실히 읽지 못했어요' }),
        cand({ merchant: '편의점', amount: 3000 }),
        cand({ merchant: '편의점', amount: 3000 }),
      ],
      existing,
    );
    expect(result.map((r) => r.status)).toEqual(['duplicate', 'needs_review', 'ok', 'duplicate']);
    expect(result[1]?.reason).toBe('금액을 확실히 읽지 못했어요');
  });
});
