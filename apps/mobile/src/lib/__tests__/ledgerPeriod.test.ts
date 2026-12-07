import { categoryTotals, compareLine, periodRanges, projectionLine } from '../ledgerPeriod';

// 2026-12-07 10:00 (서울)
const NOW = new Date('2026-12-07T01:00:00Z');

describe('지출 기간', () => {
  it('이번 달은 1일~오늘, 지난달 같은 날까지와 견준다', () => {
    const r = periodRanges('month', NOW);
    expect(r.current).toEqual({ from: '2026-11-30T15:00:00.000Z', to: '2026-12-07T15:00:00.000Z' });
    expect(r.previous).toEqual({
      from: '2026-10-31T15:00:00.000Z',
      to: '2026-11-07T15:00:00.000Z',
    });
    expect(r.caption).toBe('12월 1일 ~ 7일');
    expect(r.previousName).toBe('지난달');
  });

  it('지난달이 더 짧으면 말일까지만 견준다(3월 31일 → 2월 28일)', () => {
    const r = periodRanges('month', new Date('2026-03-31T03:00:00Z'));
    expect(r.previous.to).toBe('2026-02-28T15:00:00.000Z');
  });

  it('지난달은 그 달 전체, 그 전 달 전체와 견준다(1월이면 작년 12월)', () => {
    const r = periodRanges('lastMonth', new Date('2026-01-10T03:00:00Z'));
    expect(r.current).toEqual({ from: '2025-11-30T15:00:00.000Z', to: '2025-12-31T15:00:00.000Z' });
    expect(r.previous).toEqual({
      from: '2025-10-31T15:00:00.000Z',
      to: '2025-11-30T15:00:00.000Z',
    });
    expect(r.caption).toBe('2025년 12월');
    expect(r.previousName).toBe('11월');
  });

  it('올해는 1월 1일~오늘, 작년 같은 날까지와 견준다', () => {
    const r = periodRanges('year', NOW);
    expect(r.current.from).toBe('2025-12-31T15:00:00.000Z');
    expect(r.previous).toEqual({
      from: '2024-12-31T15:00:00.000Z',
      to: '2025-12-07T15:00:00.000Z',
    });
    expect(r.caption).toBe('2026년 1월 1일 ~ 12월 7일');
    expect(r.previousName).toBe('작년');
  });
});

describe('지난 기간 대비', () => {
  it('더·덜·같음을 정수 원으로 말하고, 견줄 기록이 없으면 null', () => {
    expect(compareLine(32500, 20000, '지난달')).toBe('지난달보다 12,500원 더 썼어요');
    expect(compareLine(10000, 20000, '11월')).toBe('11월보다 10,000원 덜 썼어요');
    expect(compareLine(5000, 5000, '작년')).toBe('작년과 같아요');
    expect(compareLine(5000, null, '지난달')).toBeNull();
  });
});

describe('분류별 합계', () => {
  it('취소(음수)까지 더해 큰 순으로, 0원 분류는 뺀다', () => {
    expect(
      categoryTotals([
        { amount: 4500, category: '카페' },
        { amount: 12000, category: '식비' },
        { amount: 3000, category: '카페' },
        { amount: 2000, category: '교통' },
        { amount: -2000, category: '교통' },
        { amount: 1000, category: null },
      ]),
    ).toEqual([
      { category: '식비', total: 12000 },
      { category: '카페', total: 7500 },
      { category: '미분류', total: 1000 },
    ]);
  });
});

describe('넣으면 이번 달 지출', () => {
  it('이번 달 것만 더하고, 넣는 것 첫 분류의 합계를 붙인다', () => {
    const existing = [
      { amount: 25000, category: '카페', occurred_at: '2026-12-02T03:00:00Z' },
      { amount: 9000, category: '식비', occurred_at: '2026-12-03T03:00:00Z' },
      { amount: 7000, category: '카페', occurred_at: '2026-11-28T03:00:00Z' }, // 지난달
    ];
    const chosen = [{ amount: 7500, category: '카페', occurred_at: '2026-12-07T00:30:00Z' }];
    expect(projectionLine(existing, chosen, NOW)).toBe(
      '넣으면 이번 달 지출 41,500원 · 카페 32,500원',
    );
    expect(projectionLine(existing, [], NOW)).toBeNull();
    expect(
      projectionLine(
        [],
        [{ amount: 1000, category: null, occurred_at: '2026-12-07T00:00:00Z' }],
        NOW,
      ),
    ).toBe('넣으면 이번 달 지출 1,000원');
  });
});
