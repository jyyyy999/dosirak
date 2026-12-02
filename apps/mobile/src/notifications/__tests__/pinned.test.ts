import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';

import { refreshPinnedNotification, resetPinnedForTest, PINNED_NOTIFICATION_ID } from '../pinned';
import { loadPinnedViews } from '../pinnedViews';

jest.mock('expo-notifications', () => ({
  getPermissionsAsync: jest.fn(),
  getPresentedNotificationsAsync: jest.fn(),
  dismissNotificationAsync: jest.fn(),
  scheduleNotificationAsync: jest.fn(),
  AndroidNotificationPriority: { LOW: 'low' },
}));
jest.mock('../pinnedViews', () => ({ loadPinnedViews: jest.fn() }));

const mocked = jest.mocked(Notifications);
const mockedViews = jest.mocked(loadPinnedViews);

const VIEW = {
  collectionId: 7,
  collectionName: '할 일',
  viewKey: 'today',
  viewName: '오늘',
  total: 1,
  items: [{ title: '장보기' }],
};

const originalOS = Platform.OS;
function setOS(os: typeof Platform.OS): void {
  Object.defineProperty(Platform, 'OS', { value: os, configurable: true });
}

beforeEach(() => {
  jest.resetAllMocks();
  resetPinnedForTest();
  setOS('android');
  mocked.getPermissionsAsync.mockResolvedValue({ granted: true } as never);
  mocked.getPresentedNotificationsAsync.mockResolvedValue([]);
  mocked.dismissNotificationAsync.mockResolvedValue();
  mocked.scheduleNotificationAsync.mockResolvedValue(PINNED_NOTIFICATION_ID);
});
afterAll(() => setOS(originalOS));

it('iOS에서는 아무것도 하지 않는다', async () => {
  setOS('ios');
  await expect(refreshPinnedNotification()).resolves.toEqual({ status: 'unsupported' });
  expect(mockedViews).not.toHaveBeenCalled();
});

it('알림 권한이 없으면 띄우지 않는다', async () => {
  mocked.getPermissionsAsync.mockResolvedValue({ granted: false } as never);
  await expect(refreshPinnedNotification()).resolves.toEqual({ status: 'no-permission' });
  expect(mocked.scheduleNotificationAsync).not.toHaveBeenCalled();
});

it('pin 보기를 지울 수 없는(sticky) 알림 하나로 띄우고, 같은 내용이면 다시 띄우지 않는다', async () => {
  mockedViews.mockResolvedValue([VIEW]);
  await expect(refreshPinnedNotification()).resolves.toEqual({
    status: 'shown',
    views: 1,
    changed: true,
  });
  expect(mocked.scheduleNotificationAsync).toHaveBeenCalledWith({
    identifier: PINNED_NOTIFICATION_ID,
    content: expect.objectContaining({
      title: '할 일 · 오늘 1개',
      sticky: true,
      autoDismiss: false,
      data: { source: 'dosirak-pinned', deeplink: 'dosirak://collections/7?view=today' },
    }),
    trigger: { channelId: 'pinned' },
  });

  mocked.getPresentedNotificationsAsync.mockResolvedValue([
    { request: { identifier: PINNED_NOTIFICATION_ID } },
  ] as never);
  await expect(refreshPinnedNotification()).resolves.toMatchObject({ changed: false });
  expect(mocked.scheduleNotificationAsync).toHaveBeenCalledTimes(1);
});

it('항목이 0개가 되면 알림을 없앤다', async () => {
  mockedViews.mockResolvedValue([{ ...VIEW, total: 0, items: [] }]);
  await expect(refreshPinnedNotification()).resolves.toEqual({ status: 'removed' });
  expect(mocked.dismissNotificationAsync).toHaveBeenCalledWith(PINNED_NOTIFICATION_ID);
  expect(mocked.scheduleNotificationAsync).not.toHaveBeenCalled();
});
