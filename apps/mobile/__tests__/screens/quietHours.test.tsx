import { fireEvent, screen, waitFor } from '@testing-library/react-native';

import { QuietHoursRow, quietLabel } from '@/features/today';
import { syncNotifications } from '@/notifications';
import { mockApi, renderScreen } from '@/testing/render';

jest.mock('@/notifications', () => ({
  ...jest.requireActual('@/notifications/deeplink'),
  syncNotifications: jest.fn(() => Promise.resolve()),
}));

const echo = (init: RequestInit | undefined): [number, unknown] => [
  200,
  JSON.parse(String(init?.body)) as unknown,
];

beforeEach(() => jest.mocked(syncNotifications).mockClear());

describe('조용한 시간', () => {
  it('quietLabel', () => {
    expect(quietLabel({ quiet_start: '22:00', quiet_end: '07:00' })).toBe('22:00–07:00');
    expect(quietLabel({ quiet_start: null, quiet_end: null })).toBe('끔');
  });

  it('줄에 지금 값을 보여주고, 시트에서 시작 시각을 바꿔 저장한다', async () => {
    const { calls } = mockApi({
      'GET /settings/quiet-hours': { quiet_start: '22:00', quiet_end: '07:00' },
      'PUT /settings/quiet-hours': echo,
    });
    await renderScreen(<QuietHoursRow />);
    const row = await screen.findByLabelText('조용한 시간 22:00–07:00');
    await fireEvent.press(row);
    expect(screen.getByLabelText('시작 22:00')).toBeOnTheScreen();
    await fireEvent.press(screen.getByLabelText('23시'));
    expect(screen.getByLabelText('시작 23:00')).toBeOnTheScreen();
    await fireEvent.press(screen.getByTestId('quiet-save'));
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({
        quiet_start: '23:00',
        quiet_end: '07:00',
      }),
    );
    expect(await screen.findByLabelText('조용한 시간 23:00–07:00')).toBeOnTheScreen();
    expect(syncNotifications).toHaveBeenCalled();
  });

  it('끄면 둘 다 null로 보낸다', async () => {
    const { calls } = mockApi({
      'GET /settings/quiet-hours': { quiet_start: '22:00', quiet_end: '07:00' },
      'PUT /settings/quiet-hours': echo,
    });
    await renderScreen(<QuietHoursRow />);
    await fireEvent.press(await screen.findByLabelText('조용한 시간 22:00–07:00'));
    await fireEvent(screen.getByLabelText('조용한 시간 켜기'), 'valueChange', false);
    await fireEvent.press(screen.getByTestId('quiet-save'));
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({
        quiet_start: null,
        quiet_end: null,
      }),
    );
    expect(await screen.findByLabelText('조용한 시간 끔')).toBeOnTheScreen();
  });

  it('꺼져 있으면 22:00–07:00으로 켜기 시작하고, 시작과 끝이 같으면 저장을 막는다', async () => {
    mockApi({ 'GET /settings/quiet-hours': { quiet_start: null, quiet_end: null } });
    await renderScreen(<QuietHoursRow />);
    await fireEvent.press(await screen.findByLabelText('조용한 시간 끔'));
    await fireEvent(screen.getByLabelText('조용한 시간 켜기'), 'valueChange', true);
    expect(screen.getByLabelText('시작 22:00')).toBeOnTheScreen();
    expect(screen.getByLabelText('끝 07:00')).toBeOnTheScreen();
    await fireEvent.press(screen.getByLabelText('끝 07:00'));
    await fireEvent.press(screen.getByLabelText('22시'));
    expect(screen.getByText('시작과 끝을 다르게 골라 주세요.')).toBeOnTheScreen();
    expect(screen.getByTestId('quiet-save')).toBeDisabled();
  });
});
