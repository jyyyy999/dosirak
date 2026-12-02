import { renderHook } from '@testing-library/react-native';
import * as Notifications from 'expo-notifications';

import { handleActionPress } from '../handleAction';
import { useNotificationTapRouting } from '../hooks';
import { handleRecordReminderAction } from '../recordReminder';

const mockPush = jest.fn();

jest.mock('expo-router', () => ({ useRouter: () => ({ push: mockPush }) }));
jest.mock('expo-notifications', () => ({
  DEFAULT_ACTION_IDENTIFIER: 'expo.modules.notifications.actions.DEFAULT',
  useLastNotificationResponse: jest.fn(),
  clearLastNotificationResponse: jest.fn(),
}));
jest.mock('../handleAction', () => ({ handleActionPress: jest.fn() }));
jest.mock('../recordReminder', () => ({
  ...jest.requireActual('../recordReminder'),
  handleRecordReminderAction: jest.fn(),
}));
jest.mock('../pinned', () => ({ refreshPinnedNotification: jest.fn() }));
jest.mock('../pushToken', () => ({ registerPushToken: jest.fn() }));
jest.mock('../setup', () => ({
  configureNotificationHandler: jest.fn(),
  ensureNotificationChannels: jest.fn(),
}));
jest.mock('../sync', () => ({ syncNotifications: jest.fn() }));

const mockedNotifications = jest.mocked(Notifications);
const mockedPress = jest.mocked(handleActionPress);
const mockedRecordReminder = jest.mocked(handleRecordReminderAction);

const DATA = {
  planId: 'reminder:3:2026-12-01T21:00:abc',
  deeplink: 'dosirak://collections/3/new',
  actions: [{ id: 'done', label: '먹었어요' }],
};

function respond(actionIdentifier: string, data: unknown = DATA): void {
  mockedNotifications.useLastNotificationResponse.mockReturnValue({
    actionIdentifier,
    notification: { request: { identifier: 'n1', content: { title: '알림', data } } },
  } as never);
}

beforeEach(() => {
  jest.resetAllMocks();
  mockedPress.mockResolvedValue({ status: 'queued' } as never);
  mockedRecordReminder.mockResolvedValue();
});

describe('useNotificationTapRouting', () => {
  it('응답이 없으면 아무것도 하지 않는다', async () => {
    mockedNotifications.useLastNotificationResponse.mockReturnValue(undefined);
    await renderHook(() => useNotificationTapRouting());
    expect(mockPush).not.toHaveBeenCalled();
    expect(mockedPress).not.toHaveBeenCalled();
    expect(mockedNotifications.clearLastNotificationResponse).not.toHaveBeenCalled();
  });

  it('버튼 없이 본문을 탭하면 deeplink 화면(예: 기록 입력)으로 이동한다', async () => {
    respond(Notifications.DEFAULT_ACTION_IDENTIFIER);
    await renderHook(() => useNotificationTapRouting());
    expect(mockPush).toHaveBeenCalledWith('/collections/3/new');
    expect(mockedPress).not.toHaveBeenCalled();
    expect(mockedNotifications.clearLastNotificationResponse).toHaveBeenCalledTimes(1);
  });

  it('버튼을 누르면 화면을 옮기지 않고 서버에 알린다', async () => {
    respond('done');
    await renderHook(() => useNotificationTapRouting());
    expect(mockPush).not.toHaveBeenCalled();
    expect(mockedPress).toHaveBeenCalledWith(DATA.planId, 'done', '먹었어요');
    expect(mockedNotifications.clearLastNotificationResponse).toHaveBeenCalledTimes(1);
  });

  it('버튼 처리가 실패해도 앱은 멈추지 않는다', async () => {
    const warn = jest.spyOn(console, 'warn').mockImplementation(() => undefined);
    mockedPress.mockRejectedValue(new Error('boom'));
    respond('done');
    await renderHook(() => useNotificationTapRouting());
    await new Promise<void>((resolve) => setImmediate(() => resolve()));
    expect(warn).toHaveBeenCalled();
  });

  it('모르는 버튼이나 앱 밖 주소는 무시하고 응답만 지운다', async () => {
    respond('unknown');
    await renderHook(() => useNotificationTapRouting());
    respond(Notifications.DEFAULT_ACTION_IDENTIFIER, {
      planId: 'p',
      deeplink: 'https://evil.example',
    });
    await renderHook(() => useNotificationTapRouting());
    expect(mockPush).not.toHaveBeenCalled();
    expect(mockedPress).not.toHaveBeenCalled();
    expect(mockedNotifications.clearLastNotificationResponse).toHaveBeenCalledTimes(2);
  });

  it('record_reminder의 완료·미루기는 로컬 알림도 정리하는 처리로 보낸다', async () => {
    const data = {
      planId: 'record_reminder:3:41:x',
      kind: 'record_reminder',
      recordId: 41,
      actions: [
        { id: 'done', label: '완료' },
        { id: 'snooze_10', label: '10분 뒤' },
      ],
    };
    respond('snooze_10', data);
    await renderHook(() => useNotificationTapRouting());
    expect(mockedRecordReminder).toHaveBeenCalledWith({
      planId: 'record_reminder:3:41:x',
      actionId: 'snooze_10',
      label: '10분 뒤',
      intent: { type: 'snooze', minutes: 10 },
      notificationId: 'n1',
      content: { title: '알림', data },
    });
    expect(mockedPress).not.toHaveBeenCalled();
  });
});
