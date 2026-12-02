import * as Notifications from 'expo-notifications';

import { handleActionPress } from '../handleAction';
import {
  DEFAULT_SNOOZE_MINUTES,
  handleRecordReminderAction,
  recordReminderIntent,
  relatedScheduledIds,
  SNOOZE_SOURCE,
  snoozeRequest,
} from '../recordReminder';

jest.mock('expo-notifications', () => ({
  dismissNotificationAsync: jest.fn(),
  getAllScheduledNotificationsAsync: jest.fn(),
  cancelScheduledNotificationAsync: jest.fn(),
  scheduleNotificationAsync: jest.fn(),
  SchedulableTriggerInputTypes: { DATE: 'date' },
}));
jest.mock('../handleAction', () => ({ handleActionPress: jest.fn() }));

const mocked = jest.mocked(Notifications);
const mockedPress = jest.mocked(handleActionPress);

const PLAN = 'record_reminder:3:41:2026-12-02T09:00';
const DATA = {
  source: 'dosirak-plan',
  planId: PLAN,
  kind: 'record_reminder',
  recordId: 41,
  deeplink: 'dosirak://collections/7/records/41',
  actions: [
    { id: 'done', label: '완료' },
    { id: 'snooze', label: '미루기' },
  ],
};
const CONTENT = {
  title: '보고서 마감',
  body: '오늘 18시',
  data: DATA,
  categoryIdentifier: 'dosirak.actions.ab',
};
const NOW = new Date('2026-12-02T00:00:00Z');

beforeEach(() => {
  jest.resetAllMocks();
  mocked.dismissNotificationAsync.mockResolvedValue();
  mocked.getAllScheduledNotificationsAsync.mockResolvedValue([]);
  mocked.cancelScheduledNotificationAsync.mockResolvedValue();
  mocked.scheduleNotificationAsync.mockResolvedValue('id');
  mockedPress.mockResolvedValue({ status: 'queued' } as never);
});

describe('recordReminderIntent', () => {
  it('record_reminder 알림의 완료·미루기만 알아본다', () => {
    expect(recordReminderIntent(DATA, 'done')).toEqual({ type: 'done' });
    expect(recordReminderIntent(DATA, 'snooze')).toEqual({
      type: 'snooze',
      minutes: DEFAULT_SNOOZE_MINUTES,
    });
    expect(recordReminderIntent(DATA, 'snooze_10')).toEqual({ type: 'snooze', minutes: 10 });
    expect(recordReminderIntent(DATA, 'snooze_9999')).toEqual({ type: 'snooze', minutes: 1440 });
    expect(recordReminderIntent(DATA, 'skip')).toBeNull();
    expect(recordReminderIntent({ ...DATA, kind: 'reminder' }, 'done')).toBeNull();
    expect(recordReminderIntent(null, 'done')).toBeNull();
  });
});

describe('relatedScheduledIds', () => {
  it('같은 기록의 알림과 이 계획의 미루기 알림을 고른다', () => {
    const scheduled = [
      { id: 'a', data: { recordId: 41, source: 'dosirak-plan' } },
      { id: 'b', data: { recordId: 42, source: 'dosirak-plan' } },
      { id: 'c', data: { planId: PLAN, source: SNOOZE_SOURCE } },
      { id: 'd', data: { planId: 'other', source: SNOOZE_SOURCE } },
      { id: 'e', data: null },
    ];
    expect(relatedScheduledIds(scheduled, PLAN, 41)).toEqual(['a', 'c']);
    expect(relatedScheduledIds(scheduled, PLAN, null)).toEqual(['c']);
  });
});

describe('snoozeRequest', () => {
  it('같은 내용·버튼으로 N분 뒤에, 동기화가 지우지 않는 source로', () => {
    const request = snoozeRequest(PLAN, CONTENT, NOW, 30);
    expect(request.fireAt.toISOString()).toBe('2026-12-02T00:30:00.000Z');
    expect(request.identifier).toBe(`${PLAN}:snooze:${request.fireAt.getTime()}`);
    expect(request.content).toEqual({
      title: '보고서 마감',
      body: '오늘 18시',
      categoryIdentifier: 'dosirak.actions.ab',
      data: { ...DATA, source: SNOOZE_SOURCE, planId: PLAN },
    });
  });
});

describe('handleRecordReminderAction', () => {
  const press = { planId: PLAN, label: '완료', notificationId: 'n1', content: CONTENT };

  it('완료: 알림을 닫고 같은 기록의 남은 예약을 취소한 뒤 서버(오프라인 큐)에 보낸다', async () => {
    mocked.getAllScheduledNotificationsAsync.mockResolvedValue([
      { identifier: 'later', content: { data: { recordId: 41 } } },
      { identifier: 'other', content: { data: { recordId: 99 } } },
    ] as never);
    await handleRecordReminderAction({ ...press, actionId: 'done', intent: { type: 'done' } }, NOW);
    expect(mocked.dismissNotificationAsync).toHaveBeenCalledWith('n1');
    expect(mocked.cancelScheduledNotificationAsync).toHaveBeenCalledTimes(1);
    expect(mocked.cancelScheduledNotificationAsync).toHaveBeenCalledWith('later');
    expect(mockedPress).toHaveBeenCalledWith(PLAN, 'done', '완료', NOW);
  });

  it('미루기: 알림을 닫고 N분 뒤 다시 울리게 예약한다(오프라인이어도 동작)', async () => {
    await handleRecordReminderAction(
      { ...press, label: '미루기', actionId: 'snooze_10', intent: { type: 'snooze', minutes: 10 } },
      NOW,
    );
    expect(mocked.scheduleNotificationAsync).toHaveBeenCalledWith({
      identifier: expect.stringContaining(`${PLAN}:snooze:`),
      content: expect.objectContaining({
        title: '보고서 마감',
        categoryIdentifier: 'dosirak.actions.ab',
        data: expect.objectContaining({ source: SNOOZE_SOURCE, recordId: 41 }),
      }),
      trigger: { type: 'date', date: new Date('2026-12-02T00:10:00Z'), channelId: 'reminder' },
    });
    expect(mocked.cancelScheduledNotificationAsync).not.toHaveBeenCalled();
    expect(mockedPress).toHaveBeenCalledWith(PLAN, 'snooze_10', '미루기', NOW);
  });
});
