import * as Notifications from 'expo-notifications';

import { apiFetch } from '@/api/client';

import { MANAGED_SOURCE, syncNotifications } from '../sync';
import type { PlanItem } from '../types';

jest.mock('@/api/client', () => ({ apiFetch: jest.fn() }));
jest.mock('expo-notifications', () => ({
  getPermissionsAsync: jest.fn(),
  getAllScheduledNotificationsAsync: jest.fn(),
  scheduleNotificationAsync: jest.fn(),
  cancelScheduledNotificationAsync: jest.fn(),
  setNotificationChannelAsync: jest.fn(),
  SchedulableTriggerInputTypes: { DATE: 'date' },
  AndroidImportance: { HIGH: 6, DEFAULT: 5 },
}));

const mocked = jest.mocked(Notifications);
const mockedApi = jest.mocked(apiFetch);

function planItem(id: string, minutes: number, kind: PlanItem['kind'] = 'class'): PlanItem {
  return {
    plan_id: id,
    fire_at: new Date(Date.now() + minutes * 60_000).toISOString(),
    title: `제목 ${id}`,
    body: `본문 ${id}`,
    deeplink: 'dosirak://timetable',
    kind,
  };
}

function scheduledRequest(id: string, managed = true): Notifications.NotificationRequest {
  return {
    identifier: id,
    content: { data: managed ? { source: MANAGED_SOURCE } : {} },
    trigger: null,
  } as unknown as Notifications.NotificationRequest;
}

function givenPlan(...items: PlanItem[]): void {
  mockedApi.mockResolvedValue({ generated_at: new Date().toISOString(), items });
}

beforeEach(() => {
  jest.resetAllMocks();
  mocked.getPermissionsAsync.mockResolvedValue({ granted: true } as never);
  mocked.getAllScheduledNotificationsAsync.mockResolvedValue([]);
  mocked.scheduleNotificationAsync.mockResolvedValue('id');
  mocked.cancelScheduledNotificationAsync.mockResolvedValue();
});

describe('syncNotifications', () => {
  it('권한이 없으면 서버도 부르지 않고 건너뛴다', async () => {
    mocked.getPermissionsAsync.mockResolvedValue({ granted: false } as never);
    await expect(syncNotifications()).resolves.toEqual({ status: 'no-permission' });
    expect(mockedApi).not.toHaveBeenCalled();
    expect(mocked.scheduleNotificationAsync).not.toHaveBeenCalled();
  });

  it('서버 계획의 새 항목을 plan_id를 식별자로 예약한다', async () => {
    givenPlan(planItem('assignment-1', 60, 'assignment'));
    const result = await syncNotifications();
    expect(result).toEqual({ status: 'synced', added: 1, cancelled: 0, failed: 0 });
    const request = mocked.scheduleNotificationAsync.mock.calls[0]?.[0];
    expect(request?.identifier).toBe('assignment-1');
    expect(request?.content).toMatchObject({
      title: '제목 assignment-1',
      body: '본문 assignment-1',
      data: { source: MANAGED_SOURCE, deeplink: 'dosirak://timetable', kind: 'assignment' },
    });
    expect(request?.trigger).toMatchObject({ type: 'date', channelId: 'assignment' });
  });

  it('GET /notifications/plan을 지금부터의 범위로 부른다', async () => {
    givenPlan();
    await syncNotifications();
    const path = mockedApi.mock.calls[0]?.[0] as string;
    expect(path).toMatch(/^\/notifications\/plan\?from=.+&to=.+/);
  });

  it('이미 예약된 plan_id는 다시 예약하지 않고, 사라진 것만 취소한다', async () => {
    givenPlan(planItem('keep', 10), planItem('new', 20));
    mocked.getAllScheduledNotificationsAsync.mockResolvedValue([
      scheduledRequest('keep'),
      scheduledRequest('gone'),
    ]);
    const result = await syncNotifications();
    expect(result).toEqual({ status: 'synced', added: 1, cancelled: 1, failed: 0 });
    expect(mocked.cancelScheduledNotificationAsync).toHaveBeenCalledWith('gone');
    expect(mocked.cancelScheduledNotificationAsync).toHaveBeenCalledTimes(1);
    expect(mocked.scheduleNotificationAsync).toHaveBeenCalledTimes(1);
    expect(mocked.scheduleNotificationAsync.mock.calls[0]?.[0].identifier).toBe('new');
  });

  it('우리가 만들지 않은 예약은 취소하지 않는다', async () => {
    givenPlan();
    mocked.getAllScheduledNotificationsAsync.mockResolvedValue([
      scheduledRequest('foreign', false),
    ]);
    await syncNotifications();
    expect(mocked.cancelScheduledNotificationAsync).not.toHaveBeenCalled();
  });

  it('iOS에서는 64개까지만 예약한다', async () => {
    givenPlan(...Array.from({ length: 80 }, (_, i) => planItem(`n${i}`, i + 1)));
    const result = await syncNotifications();
    expect(result).toMatchObject({ status: 'synced', added: 64 });
  });

  it('예약 하나가 실패해도 나머지는 계속하고 실패 수를 센다', async () => {
    givenPlan(planItem('a', 10), planItem('b', 20), planItem('c', 30));
    mocked.scheduleNotificationAsync
      .mockResolvedValueOnce('a')
      .mockRejectedValueOnce(new Error('boom'))
      .mockResolvedValueOnce('c');
    const result = await syncNotifications();
    expect(result).toEqual({ status: 'synced', added: 2, cancelled: 0, failed: 1 });
  });

  it('서버 요청이 실패하면 기존 예약을 건드리지 않고 에러를 던진다', async () => {
    mockedApi.mockRejectedValue(new Error('network'));
    mocked.getAllScheduledNotificationsAsync.mockResolvedValue([scheduledRequest('old')]);
    await expect(syncNotifications()).rejects.toThrow('network');
    expect(mocked.cancelScheduledNotificationAsync).not.toHaveBeenCalled();
  });

  it('동시에 여러 번 불러도 한 번에 하나씩 돌고, 대기 중인 요청은 하나로 합쳐진다', async () => {
    givenPlan(planItem('a', 10));
    const first = syncNotifications();
    const second = syncNotifications();
    const third = syncNotifications();
    expect(third).toBe(second);
    await Promise.all([first, second, third]);
    expect(mockedApi).toHaveBeenCalledTimes(2);
  });
});
