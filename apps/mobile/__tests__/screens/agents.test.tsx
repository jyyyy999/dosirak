import { fireEvent, screen, waitFor } from '@testing-library/react-native';

import AgentsScreen from '@/../app/(tabs)/agents';
import { SAMPLE_LEDGER_CONFIG } from '@/testing/ledgerFixture';
import { mockApi, renderScreen } from '@/testing/render';

const mockPush = jest.fn();
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: mockPush, back: jest.fn(), replace: jest.fn() }),
}));

const agent = {
  id: 1,
  name: '가계부',
  template_key: 'ledger',
  current_version_id: 10,
  enabled: true,
  created_at: '2026-11-30T00:00:00Z',
};

describe('에이전트 탭', () => {
  it.each([404, 501])('에이전트 목록의 %i 오류를 화면에 표시한다', async (status) => {
    mockApi({
      'GET /agents': () => [status, { detail: '목록을 불러올 수 없습니다.' }],
      'GET /templates': [],
    });
    await renderScreen(<AgentsScreen />);
    expect(await screen.findByText('목록을 불러올 수 없습니다.')).toBeOnTheScreen();
    expect(screen.queryByText('아직 에이전트가 없어요')).toBeNull();
  });

  it('내 에이전트와 템플릿을 보여주고, 스위치로 끈다', async () => {
    const { calls } = mockApi({
      'GET /agents': [agent],
      'GET /templates': [
        { key: 'ledger', config: SAMPLE_LEDGER_CONFIG },
        { key: 'class_alarm', config: { name: '수업 알림' } },
      ],
      'PATCH /agents/1': { ...agent, enabled: false },
    });
    await renderScreen(<AgentsScreen />);

    expect(await screen.findByText('켜짐')).toBeOnTheScreen();
    expect(screen.getByText('수업·과제 알림')).toBeOnTheScreen();
    expect(screen.getByTestId('template-add-ledger')).toBeOnTheScreen();

    await fireEvent(screen.getByTestId('agent-switch-1'), 'valueChange', false);
    await waitFor(() =>
      expect(calls).toContainEqual({
        method: 'PATCH',
        path: '/agents/1',
        body: { enabled: false },
      }),
    );
  });

  it('템플릿으로 추가하면 상세로 이동한다', async () => {
    mockApi({
      'GET /agents': [],
      'GET /templates': [{ key: 'ledger', config: SAMPLE_LEDGER_CONFIG }],
      'POST /agents': () => [
        201,
        { ...agent, id: 5, current_version: 1, config: SAMPLE_LEDGER_CONFIG },
      ],
    });
    await renderScreen(<AgentsScreen />);
    expect(await screen.findByText('아직 에이전트가 없어요')).toBeOnTheScreen();
    await fireEvent.press(screen.getByTestId('template-add-ledger'));
    await waitFor(() => expect(mockPush).toHaveBeenCalledWith('/agents/5'));
  });
});
