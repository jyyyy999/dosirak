import { fireEvent, screen, waitFor } from '@testing-library/react-native';
import { Alert } from 'react-native';

import LedgerScreen from '@/../app/(tabs)/ledger';
import PendingScreen from '@/../app/ledger/pending';
import { addPendingBatch, clearPendingBatches } from '@/features/pendingStore';
import { mockApi, renderScreen } from '@/testing/render';

jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), back: jest.fn(), replace: jest.fn() }),
  useLocalSearchParams: () => ({ runId: '77' }),
}));

const now = new Date();
const iso = (minutesAgo: number) => new Date(now.getTime() - minutesAgo * 60000).toISOString();
const tx = (id: number, merchant: string, amount: number, minutesAgo: number) => ({
  id,
  occurred_at: iso(minutesAgo),
  amount,
  merchant,
  category: '카페',
  payment_method: null,
  source: 'sms',
  memo: null,
  created_at: iso(minutesAgo),
});

beforeEach(() => {
  clearPendingBatches();
  jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
});

describe('가계부', () => {
  it('날짜별로 보여주고, 밀어서 나온 삭제 버튼으로 지운다', async () => {
    const { calls } = mockApi({
      'GET /transactions': [tx(1, '커피집', 4500, 1), tx(2, '서점', 12000, 2)],
      'DELETE /transactions/1': () => [204, null],
    });
    await renderScreen(<LedgerScreen />);
    expect(await screen.findByText('커피집')).toBeOnTheScreen();
    expect(screen.getByTestId('ledger-total')).toHaveTextContent('16,500원');

    await fireEvent.press(screen.getByTestId('tx-1-delete'));
    await waitFor(() =>
      expect(calls).toContainEqual({ method: 'DELETE', path: '/transactions/1', body: undefined }),
    );
  });

  it('카테고리 아이콘을 눌러 카테고리를 바꾼다', async () => {
    const { calls } = mockApi({
      'GET /transactions': [tx(1, '커피집', 4500, 1)],
      'PATCH /transactions/1': { ...tx(1, '커피집', 4500, 1), category: '식비' },
    });
    await renderScreen(<LedgerScreen />);
    await fireEvent.press(await screen.findByTestId('category-1'));
    await fireEvent.press(screen.getByText('식비'));
    await waitFor(() =>
      expect(calls).toContainEqual({
        method: 'PATCH',
        path: '/transactions/1',
        body: { category: '식비' },
      }),
    );
  });
});

describe('확인하고 저장하기', () => {
  it('중복·확인 필요·읽기 실패를 표시하고, 중복은 빼고 저장한다', async () => {
    const existing = tx(1, '커피집', 4500, 1);
    addPendingBatch({
      runId: 77,
      agentId: 1,
      savedCount: 0,
      createdAt: iso(0),
      failures: [{ message_index: 2, reason: '금액을 찾지 못했어요' }],
      candidates: [
        { occurred_at: existing.occurred_at, amount: 4500, merchant: '커피집', source: 'sms' },
        {
          occurred_at: iso(5),
          amount: 23800,
          merchant: '동네마트',
          source: 'receipt',
          pending_reason: '금액을 확실히 읽지 못했어요',
        },
      ] as never,
    });
    const { calls } = mockApi({
      'GET /transactions': [existing],
      'POST /transactions/confirm': { saved: [tx(9, '동네마트', 23800, 5)], skipped_duplicates: 0 },
    });
    await renderScreen(<PendingScreen />);
    expect(await screen.findByText('이미 넣은 기록')).toBeOnTheScreen();
    expect(screen.getByText('확인 필요')).toBeOnTheScreen();
    expect(screen.getByText('2번째 문자: 금액을 찾지 못했어요')).toBeOnTheScreen();
    expect(screen.getByTestId('pending-save')).toHaveProp('accessibilityLabel', '1건 넣기');

    await fireEvent.press(screen.getByTestId('pending-save'));
    await waitFor(() => expect(calls.some((c) => c.path === '/transactions/confirm')).toBe(true));
    const body = calls.find((c) => c.path === '/transactions/confirm')?.body as {
      candidates: { merchant: string }[];
    };
    expect(body.candidates.map((c) => c.merchant)).toEqual(['동네마트']);
  });
});

describe('결제 문자 확인 시트', () => {
  it('원문 상자와 찾은 지출, 넣으면 이번 달 합계를 보여준다', async () => {
    const existing = tx(1, '커피집', 4500, 1);
    addPendingBatch({
      runId: 77,
      agentId: 1,
      savedCount: 0,
      createdAt: iso(0),
      failures: [],
      sourceText: '[Web발신]\nOO카드 승인\n3,000원 일시불\n학생식당',
      candidates: [
        {
          occurred_at: iso(0),
          amount: 3000,
          merchant: '학생식당',
          category: '카페',
          source: 'sms',
        },
      ] as never,
    });
    mockApi({ 'GET /transactions': [existing] });
    await renderScreen(<PendingScreen />);
    expect(await screen.findByTestId('pending-source')).toHaveTextContent(/OO카드 승인/);
    expect(screen.getByText('찾은 지출 1')).toBeOnTheScreen();
    expect(await screen.findByText(/넣으면 이번 달 지출 7,500원 · 카페 7,500원/)).toBeOnTheScreen();
  });
});
