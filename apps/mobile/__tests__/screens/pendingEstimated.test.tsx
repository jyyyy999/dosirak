import { fireEvent, screen, waitFor } from '@testing-library/react-native';
import { Alert } from 'react-native';

import PendingScreen from '@/../app/ledger/pending';
import { addPendingBatch, clearPendingBatches } from '@/features/pendingStore';
import { mockApi, renderScreen } from '@/testing/render';

jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), back: jest.fn(), replace: jest.fn() }),
  useLocalSearchParams: () => ({ runId: '88' }),
}));

// 한국 시간 2026-12-01 12:00
const PASTED_AT = '2026-12-01T03:00:00Z';

function addBatch() {
  addPendingBatch({
    runId: 88,
    agentId: 1,
    savedCount: 0,
    createdAt: PASTED_AT,
    failures: [],
    candidates: [
      {
        occurred_at: PASTED_AT,
        amount: 26000,
        merchant: '단박왕돈까스',
        source: 'sms',
        memo: '일시 추정(붙여넣은 시각)',
        dedup_hash: 'h1',
        pending_reason: '시각을 추정했어요',
        occurred_at_estimated: true,
        amount_estimated: false,
      },
      {
        occurred_at: '2026-11-15T09:50:00Z',
        amount: 31900,
        merchant: 'ANTHROPIC CLAUDE SU',
        source: 'sms',
        memo: 'USD 22.00 · 환율 추정 1,450원 · (US)',
        dedup_hash: 'h2',
        pending_reason: '금액을 추정했어요',
        occurred_at_estimated: false,
        amount_estimated: true,
      },
      {
        occurred_at: '2026-11-15T03:00:00Z',
        amount: 12000,
        merchant: '샘플상점',
        source: 'sms',
        dedup_hash: 'h3',
      },
    ] as never,
  });
}

beforeEach(() => {
  clearPendingBatches();
  jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
});

describe('추정값이 있는 후보', () => {
  it('"시각 추정", "금액 추정" 배지를 해당 후보에만 보여준다', async () => {
    addBatch();
    mockApi({ 'GET /transactions': [] });
    await renderScreen(<PendingScreen />);
    expect(await screen.findByText('시각 추정')).toBeOnTheScreen();
    expect(screen.getAllByText('시각 추정')).toHaveLength(1);
    expect(screen.getAllByText('금액 추정')).toHaveLength(1);
    // 추정된 후보는 바로 고칠 수 있게 펼쳐져 있다.
    expect(screen.getByTestId('0-h1-date').props.value).toBe('2026-12-01 12:00');
    expect(screen.queryByTestId('2-h3-date')).toBeNull();
  });

  it('일시와 금액을 고쳐서 확정하면 수정값을 보내고 배지가 사라진다', async () => {
    addBatch();
    const { calls } = mockApi({
      'GET /transactions': [],
      'POST /transactions/confirm': { saved: [], skipped_duplicates: 0 },
    });
    await renderScreen(<PendingScreen />);
    await fireEvent.changeText(await screen.findByTestId('0-h1-date'), '2026-11-30 19:40');
    await fireEvent.changeText(screen.getByTestId('1-h2-amount'), '31500');
    expect(screen.queryByText('시각 추정')).toBeNull();
    expect(screen.queryByText('금액 추정')).toBeNull();

    await fireEvent.press(screen.getByTestId('pending-save'));
    await waitFor(() => expect(calls.some((c) => c.path === '/transactions/confirm')).toBe(true));
    const body = calls.find((c) => c.path === '/transactions/confirm')?.body as {
      candidates: {
        merchant: string;
        occurred_at: string;
        amount: number;
        dedup_hash: string;
        pending_reason?: string | null;
      }[];
    };
    const [payface, overseas] = body.candidates;
    expect(payface).toMatchObject({
      merchant: '단박왕돈까스',
      occurred_at: '2026-11-30T10:40:00.000Z',
      dedup_hash: 'h1', // 서버가 pending 후보를 찾는 키는 바꾸지 않는다
      pending_reason: null,
    });
    expect(overseas).toMatchObject({ amount: 31500, dedup_hash: 'h2' });
  });

  it('잘못된 일시는 오류를 보여주고 값을 바꾸지 않는다', async () => {
    addBatch();
    mockApi({ 'GET /transactions': [] });
    await renderScreen(<PendingScreen />);
    await fireEvent.changeText(await screen.findByTestId('0-h1-date'), '2026-02-30 10:00');
    expect(screen.getByText('2026-11-15 18:50 형식으로 입력해 주세요')).toBeOnTheScreen();
    expect(screen.getByText('시각 추정')).toBeOnTheScreen();
  });
});
