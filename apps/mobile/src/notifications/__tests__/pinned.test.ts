import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';

import { getView, listCollections } from '@/features/collections/api';
import { WORKOUT, record } from '@/features/collections/fixtures';
import widget from '@/widgets/PinnedViews';
import { syncPinnedViews } from '../pinned';

jest.mock('expo', () => ({ requireOptionalNativeModule: () => ({}) }));
jest.mock('@/features/collections/api', () => ({ getView: jest.fn(), listCollections: jest.fn() }));
jest.mock('@/widgets/PinnedViews', () => ({
  __esModule: true,
  default: { updateSnapshot: jest.fn() },
}));
jest.mock('expo-notifications', () => ({
  getPermissionsAsync: jest.fn(async () => ({ granted: true })),
  getPresentedNotificationsAsync: jest.fn(async () => [
    { request: { identifier: 'old', content: { data: { source: 'dosirak-pinned' } } } },
  ]),
  setNotificationChannelAsync: jest.fn(),
  dismissNotificationAsync: jest.fn(),
  scheduleNotificationAsync: jest.fn(),
  AndroidImportance: { LOW: 2 },
}));

test('고정 보기만 읽고 위젯과 Android 고정 알림에 반영한다', async () => {
  jest.replaceProperty(Platform, 'OS', 'android');
  try {
    const view = { key: 'today', label: '오늘', pin: true, limit: 3 };
    jest.mocked(listCollections).mockResolvedValue([
      {
        ...WORKOUT,
        spec: { ...WORKOUT.spec, views: [view, { ...view, key: 'hidden', pin: false }] },
      },
    ]);
    jest.mocked(getView).mockResolvedValue({
      items: [record(1, '2026-12-07T00:00:00Z', { exercise: '걷기' })],
      total: 1,
      offset: 0,
      limit: 3,
    });
    await syncPinnedViews();
    expect(getView).toHaveBeenCalledTimes(1);
    expect(getView).toHaveBeenCalledWith(WORKOUT.id, 'today');
    expect(widget.updateSnapshot).toHaveBeenCalledWith({ text: '오늘\n걷기' });
    expect(Notifications.dismissNotificationAsync).toHaveBeenCalledWith('old');
    expect(Notifications.scheduleNotificationAsync).toHaveBeenCalledWith(
      expect.objectContaining({
        content: expect.objectContaining({ title: '오늘', body: '걷기', sticky: true }),
      }),
    );
  } finally {
    jest.restoreAllMocks();
  }
});
