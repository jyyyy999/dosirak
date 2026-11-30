import { compareText, donutSlices, linePoints } from '../reportView';

describe('donutSlices', () => {
  it('지출만 큰 순서로, 넘치면 그 외로 묶는다', () => {
    const slices = donutSlices(
      [
        { category: '식비', amount: 5000, count: 2 },
        { category: '카페', amount: 3000, count: 1 },
        { category: '환불', amount: -1000, count: 1 },
        { category: '교통', amount: 2000, count: 3 },
      ],
      2,
    );
    expect(slices.map((s) => [s.category, s.value, s.percent])).toEqual([
      ['식비', 5000, 50],
      ['카페', 3000, 30],
      ['그 외', 2000, 20],
    ]);
  });
});

describe('linePoints', () => {
  it('날짜순으로 정렬하고 음수는 0으로', () => {
    expect(
      linePoints([
        { date: '2026-11-02', amount: -100 },
        { date: '2026-11-01', amount: 300 },
      ]),
    ).toEqual([
      { value: 300, label: '1일' },
      { value: 0, label: '2일' },
    ]);
  });
});

describe('compareText', () => {
  it('이전 기간과 비교한다', () => {
    expect(compareText(15000, 10000, '지난주')).toBe('지난주보다 5,000원 더 썼어요');
    expect(compareText(5000, 10000, '지난주')).toBe('지난주보다 5,000원 덜 썼어요');
  });
});
