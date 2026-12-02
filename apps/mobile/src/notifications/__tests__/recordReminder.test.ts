import * as Notifications from 'expo-notifications';

import { handleActionPress } from '../handleAction';
import { parseRecordPlanId, scheduledForRecord, SNOOZE_SOURCE } from '../recordPlan';
import { handleRecordReminderAction, recordReminderIntent, snoozeRequest } from '../recordReminder';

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

/** B1a record_reminder 계획 id: record:{cid}:{rid}:{digest12}:{version10}:{µs}. */
const PLAN = 'record:7:41:0123456789ab:0123456789:1764666000000000';
const LATER = 'record:7:41:0123456789ab:0123456789:1764667800000000';
const OTHER = 'record:7:42:0123456789ab:0123456789:1764666000000000';
const DATA = {
  source: 'dosirak-plan',
  planId: PLAN,
  kind: 'reminder',
  deeplink: 'dosirak://collections/7',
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
  mockedPress.mockResolvedValue({ status: 'sent', result: {} } as never);
});

describe('parseRecordPlanId', () => {
  it('record:{cid}:{rid}: 계획만 알아본다', () => {
    expect(parseRecordPlanId(PLAN)).toEqual({
      collectionId: 7,
      recordId: 41,
      prefix: 'record:7:41:',
    });
    expect(parseRecordPlanId('reminder:3:2026-12-01T21:00:abc')).toBeNull();
    expect(parseRecordPlanId(undefined)).toBeNull();
  });
});

describe('recordReminderIntent', () => {
  it('record 계획의 done·snooze 버튼만(미루기는 서버 기본 10분)', () => {
    expect(recordReminderIntent(DATA, 'done')).toEqual({ type: 'done' });
    expect(recordReminderIntent(DATA, 'snooze')).toEqual({ type: 'snooze', minutes: 10 });
    expect(recordReminderIntent(DATA, 'skip')).toBeNull();
    expect(recordReminderIntent({ ...DATA, planId: 'reminder:3:x' }, 'done')).toBeNull();
    expect(recordReminderIntent(null, 'done')).toBeNull();
  });
});

describe('scheduledForRecord', () => {
  const scheduled = [
    { id: LATER, data: { source: 'dosirak-plan' } },
    { id: OTHER, data: { source: 'dosirak-plan' } },
    { id: `snooze:${PLAN}`, data: { planId: PLAN, source: SNOOZE_SOURCE } },
    { id: `snooze:${OTHER}`, data: { planId: OTHER, source: SNOOZE_SOURCE } },
    { id: 'x', data: null },
  ];
  const ref = parseRecordPlanId(PLAN)!;

  it('같은 기록의 서버 계획 알림과 폰 미루기 알림을 고른다', () => {
    expect(scheduledForRecord(scheduled, ref)).toEqual([LATER, `snooze:${PLAN}`]);
  });

  it('snoozesOnly면 폰이 만든 미루기 알림만', () => {
    expect(scheduledForRecord(scheduled, ref, { snoozesOnly: true })).toEqual([`snooze:${PLAN}`]);
  });
});

describe('snoozeRequest', () => {
  it('같은 내용·버튼으로 N분 뒤에, 동기화가 지우지 않는 source로', () => {
    const request = snoozeRequest(PLAN, CONTENT, NOW, 10);
    expect(request.fireAt.toISOString()).toBe('2026-12-02T00:10:00.000Z');
    expect(request.identifier).toBe(`snooze:${PLAN}`);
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

  it('완료: 알림을 닫고 같은 기록의 남은 예약을 바로 취소한 뒤 서버에 보낸다', async () => {
    mocked.getAllScheduledNotificationsAsync.mockResolvedValue([
      { identifier: LATER, content: { data: {} } },
      { identifier: OTHER, content: { data: {} } },
    ] as never);
    await handleRecordReminderAction({ ...press, actionId: 'done', intent: { type: 'done' } }, NOW);
    expect(mocked.dismissNotificationAsync).toHaveBeenCalledWith('n1');
    expect(mocked.cancelScheduledNotificationAsync).toHaveBeenCalledTimes(1);
    expect(mocked.cancelScheduledNotificationAsync).toHaveBeenCalledWith(LATER);
    expect(mockedPress).toHaveBeenCalledWith(PLAN, 'done', '완료', NOW);
  });

  it('미루기를 바로 보냈으면 폰이 따로 예약하지 않는다(서버가 계획을 다시 만든다)', async () => {
    await handleRecordReminderAction(
      { ...press, label: '미루기', actionId: 'snooze', intent: { type: 'snooze', minutes: 10 } },
      NOW,
    );
    expect(mockedPress).toHaveBeenCalledWith(PLAN, 'snooze', '미루기', NOW);
    expect(mocked.scheduleNotificationAsync).not.toHaveBeenCalled();
    expect(mocked.cancelScheduledNotificationAsync).not.toHaveBeenCalled();
  });

  it('오프라인이라 큐에 들어가면 10분 뒤 같은 알림을 폰이 대신 예약한다', async () => {
    mockedPress.mockResolvedValue({ status: 'queued', item: {} } as never);
    await handleRecordReminderAction(
      { ...press, label: '미루기', actionId: 'snooze', intent: { type: 'snooze', minutes: 10 } },
      NOW,
    );
    expect(mocked.scheduleNotificationAsync).toHaveBeenCalledWith({
      identifier: `snooze:${PLAN}`,
      content: expect.objectContaining({
        title: '보고서 마감',
        categoryIdentifier: 'dosirak.actions.ab',
        data: expect.objectContaining({ source: SNOOZE_SOURCE, planId: PLAN }),
      }),
      trigger: { type: 'date', date: new Date('2026-12-02T00:10:00Z'), channelId: 'reminder' },
    });
  });
});
