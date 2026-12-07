import { fireEvent, screen, waitFor } from '@testing-library/react-native';
import { Alert } from 'react-native';

import AgentDetailScreen from '@/../app/agents/[id]/index';
import EditAgentScreen from '@/../app/agents/[id]/edit';
import { blocks, SAMPLE_LEDGER_CONFIG } from '@/testing/ledgerFixture';
import { mockApi, renderScreen } from '@/testing/render';

const mockBack = jest.fn();
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), back: mockBack, replace: jest.fn() }),
  useLocalSearchParams: () => ({ id: '1' }),
  Stack: { Screen: () => null },
}));

const detail = {
  id: 1,
  name: '가계부',
  template_key: 'ledger',
  current_version_id: 11,
  current_version: 2,
  enabled: true,
  created_at: '2026-11-01T00:00:00Z',
  config: SAMPLE_LEDGER_CONFIG,
};
const versions = [
  {
    id: 11,
    agent_id: 1,
    version: 2,
    config: SAMPLE_LEDGER_CONFIG,
    change_summary: '월 예산 변경',
    created_at: '2026-11-20T00:00:00Z',
  },
  {
    id: 10,
    agent_id: 1,
    version: 1,
    config: SAMPLE_LEDGER_CONFIG,
    change_summary: '템플릿으로 생성',
    created_at: '2026-11-01T00:00:00Z',
  },
];

beforeEach(() => {
  jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
});

describe('에이전트 상세', () => {
  it('설정을 사람이 읽는 카드로 보여준다', async () => {
    mockApi({
      'GET /agents/1': detail,
      'GET /blocks': blocks,
      'GET /agents/1/runs': [],
      'GET /agents/1/versions': versions,
    });
    await renderScreen(<AgentDetailScreen />);
    expect(await screen.findByLabelText('월 예산 고치기')).toBeOnTheScreen();
    // 빈칸 값은 묶음 줄 오른쪽에도, 맨 위 문장 꼬리말에도 보인다.
    expect(screen.getAllByText(/500,000원/).length).toBeGreaterThan(0);
    expect(screen.getByTestId('sentence-summary')).toHaveTextContent(/일요일 21시/);
    expect(screen.getByText('재료로 자세히 보기')).toBeOnTheScreen();
  });

  it('버전 기록에서 이전 버전을 되돌린다', async () => {
    const { calls } = mockApi({
      'GET /agents/1': detail,
      'GET /blocks': blocks,
      'GET /agents/1/runs': [],
      'GET /agents/1/versions': versions,
      'POST /agents/1/rollback': { ...versions[1], id: 12, version: 3 },
    });
    (Alert.alert as jest.Mock).mockImplementation(
      (_t, _m, buttons?: { text: string; onPress?: () => void }[]) =>
        buttons?.find((b) => b.text === '되돌리기')?.onPress?.(),
    );
    await renderScreen(<AgentDetailScreen />);
    await fireEvent.press(await screen.findByText('버전 기록'));
    expect(await screen.findByText('현재')).toBeOnTheScreen();
    await fireEvent.press(screen.getByTestId('rollback-1'));
    await waitFor(() =>
      expect(calls).toContainEqual({
        method: 'POST',
        path: '/agents/1/rollback',
        body: { version: 1 },
      }),
    );
  });
});

describe('말로 바꾸기', () => {
  const proposal = {
    proposal_id: 'p1',
    base_version_id: 11,
    base_version: 2,
    patch: [],
    new_config: SAMPLE_LEDGER_CONFIG,
    diff_summary: ['예산 알림 · 월 예산: 500,000원 → 400,000원'],
    unsupported: ['이메일 발송(이메일을 보내는 블록이 없음)'],
    expires_at: null,
  };

  async function propose() {
    await renderScreen(<EditAgentScreen />);
    await fireEvent.changeText(
      await screen.findByLabelText('바꾸고 싶은 점'),
      '예산 40만원, 메일로도 보내줘',
    );
    await fireEvent.press(screen.getByTestId('propose-edit'));
  }

  it('diff를 변경 전/후 카드로, 지원 안 되는 요청은 안내로 보여주고 적용한다', async () => {
    const { calls } = mockApi({
      'GET /agents/1': detail,
      'POST /agents/1/edit/propose': proposal,
      'POST /agents/1/edit/confirm': { ...versions[0], id: 12, version: 3 },
    });
    await propose();
    expect(await screen.findByText('이렇게 바뀌어요')).toBeOnTheScreen();
    expect(screen.getByText('500,000원')).toBeOnTheScreen();
    expect(screen.getByText('400,000원')).toBeOnTheScreen();
    expect(screen.getByText('아직 지원하지 않는 기능이에요')).toBeOnTheScreen();

    await fireEvent.press(screen.getByTestId('apply-edit'));
    await waitFor(() => expect(mockBack).toHaveBeenCalled());
    expect(calls).toContainEqual({
      method: 'POST',
      path: '/agents/1/edit/confirm',
      body: { proposal_id: 'p1' },
    });
  });

  it('409면 설정이 바뀌었다고 안내한다', async () => {
    mockApi({
      'GET /agents/1': detail,
      'POST /agents/1/edit/propose': proposal,
      'POST /agents/1/edit/confirm': () => [409, { detail: 'conflict' }],
    });
    await propose();
    await fireEvent.press(await screen.findByTestId('apply-edit'));
    expect(await screen.findByText(/설정이 바뀌었어요\. .*다시 시도해 주세요/)).toBeOnTheScreen();
  });
});
