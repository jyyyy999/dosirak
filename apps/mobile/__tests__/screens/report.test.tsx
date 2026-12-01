import { fireEvent, screen } from '@testing-library/react-native';

import ReportScreen from '@/../app/ledger/report/[period]';
import { mockApi, renderScreen } from '@/testing/render';

jest.mock('expo-router', () => ({ useLocalSearchParams: () => ({}) }));

beforeEach(() => jest.useFakeTimers());
afterEach(() => {
  jest.clearAllTimers();
  jest.useRealTimers();
});

const weekly = {
  week_start: '2026-11-30',
  week_end: '2026-12-06',
  total_spent: 40000,
  transaction_count: 4,
  by_category: [
    { category: '식비', amount: 30000, count: 3 },
    { category: '카페', amount: 10000, count: 1 },
  ],
  daily: [
    { date: '2026-11-30', amount: 10000 },
    { date: '2026-12-01', amount: 30000 },
  ],
  top_merchants: [{ merchant: '학생식당', amount: 30000, count: 3 }],
  prev_week_total_spent: 50000,
};

describe('리포트', () => {
  it('주간: 합계, 도넛, 라인 차트를 그리고 코멘트가 없으면 숨긴다', async () => {
    mockApi({
      'GET /reports/weekly': weekly,
      'GET /reports/monthly': {
        month: '2026-11',
        total_spent: 90000,
        transaction_count: 9,
        by_category: [],
        daily: [],
        comment: '이번 달은 식비 비중이 커요.',
      },
    });
    await renderScreen(<ReportScreen />);
    expect(
      await screen.findByText('지난주보다 10,000원 덜 썼어요', { exact: false }),
    ).toBeOnTheScreen();
    expect(screen.getByTestId('category-donut')).toBeOnTheScreen();
    expect(screen.getByTestId('daily-line')).toBeOnTheScreen();
    expect(screen.getByText('1. 학생식당')).toBeOnTheScreen();
    expect(screen.queryByTestId('ai-comment')).toBeNull();

    await fireEvent.press(screen.getByText('월간'));
    expect(await screen.findByText('이번 달은 식비 비중이 커요.')).toBeOnTheScreen();
  });
});
