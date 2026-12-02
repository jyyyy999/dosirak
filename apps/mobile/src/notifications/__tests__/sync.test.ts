import * as Notifications from 'expo-notifications';

import { apiFetch } from '@/api/client';

import { categoryIdForActions } from '../actions';
import { restoreCategories, syncCategories } from '../categories';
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
// 카테고리 등록·저장은 categories.test.ts에서 따로 확인한다. 여기서는 동기화가 언제 부르는지만 본다.
jest.mock('../categories', () => ({ restoreCategories: jest.fn(), syncCategories: jest.fn() }));

const mocked = jest.mocked(Notifications);
const mockedApi = jest.mocked(apiFetch);
const mockedRestore = jest.mocked(restoreCategories);
const mockedSyncCategories = jest.mocked(syncCategories);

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

beforeEach(async () => {
  jest.resetAllMocks();
  mockedRestore.mockResolvedValue();
  mockedSyncCategories.mockResolvedValue();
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

describe('record_reminder 계획', () => {
  it('계획에 record_id가 있으면 data.recordId로 넣는다(완료 시 남은 알림 취소용)', async () => {
    givenPlan({ ...planItem('record_reminder:3:41:a', 60, 'other'), record_id: 41 } as PlanItem);
    await syncNotifications();
    const request = mocked.scheduleNotificationAsync.mock.calls[0]?.[0];
    expect(request?.content.data).toMatchObject({ planId: 'record_reminder:3:41:a', recordId: 41 });
  });
});

describe('반복 알림(reminder)과 알림 버튼', () => {
  const actions = [
    { id: 'done', label: '먹었어요', record: { collection: 'meds', data: { taken: true } } },
    { id: 'skip', label: '건너뛰기' },
  ];
  const withActions = (id: string, minutes: number): PlanItem => ({
    ...planItem(id, minutes, 'reminder'),
    deeplink: 'dosirak://collections/3/new',
    agent_id: 3,
    actions,
  });

  it('버튼이 있는 알림은 카테고리를 붙이고 버튼 정보를 data에 넣는다', async () => {
    givenPlan(withActions('reminder:3:a', 60));
    await syncNotifications();
    const request = mocked.scheduleNotificationAsync.mock.calls[0]?.[0];
    expect(request?.content.categoryIdentifier).toBe(categoryIdForActions(actions));
    expect(request?.content.data).toEqual({
      source: MANAGED_SOURCE,
      planId: 'reminder:3:a',
      kind: 'reminder',
      deeplink: 'dosirak://collections/3/new',
      actions: [
        { id: 'done', label: '먹었어요' },
        { id: 'skip', label: '건너뛰기' },
      ],
    });
    expect(request?.trigger).toMatchObject({ type: 'date', channelId: 'reminder' });
  });

  it('카테고리를 알림을 예약하기 전에 계획 전체로 등록한다', async () => {
    const item = withActions('reminder:3:a', 60);
    givenPlan(item);
    await syncNotifications();
    expect(mockedSyncCategories).toHaveBeenCalledWith([item]);
    const registered = mockedSyncCategories.mock.invocationCallOrder[0] ?? Infinity;
    const scheduled = mocked.scheduleNotificationAsync.mock.invocationCallOrder[0] ?? 0;
    expect(registered).toBeLessThan(scheduled);
  });

  it('이미 예약된 반복 알림도 카테고리는 다시 등록한다(iOS는 앱을 켤 때마다 필요)', async () => {
    const item = withActions('reminder:3:a', 60);
    givenPlan(item);
    mocked.getAllScheduledNotificationsAsync.mockResolvedValue([scheduledRequest('reminder:3:a')]);
    await syncNotifications();
    expect(mocked.scheduleNotificationAsync).not.toHaveBeenCalled();
    expect(mockedSyncCategories).toHaveBeenCalledWith([item]);
  });

  it('버튼이 없는 알림은 카테고리 없이 예전과 같은 모양으로 예약한다', async () => {
    givenPlan(planItem('class-1', 10));
    await syncNotifications();
    const content = mocked.scheduleNotificationAsync.mock.calls[0]?.[0].content;
    expect(content).not.toHaveProperty('categoryIdentifier');
    expect(content?.data).not.toHaveProperty('actions');
  });

  it('카테고리 등록이 실패해도 알림은 예약한다', async () => {
    mockedSyncCategories.mockRejectedValue(new Error('category'));
    jest.spyOn(console, 'warn').mockImplementation(() => undefined);
    givenPlan(withActions('reminder:3:a', 60));
    const result = await syncNotifications();
    expect(result).toEqual({ status: 'synced', added: 1, cancelled: 0, failed: 0 });
  });

  it('서버를 부르기 전에 저장해 둔 카테고리를 복원한다(서버에 닿지 못해도 버튼이 보이게)', async () => {
    mockedApi.mockRejectedValue(new Error('offline'));
    await expect(syncNotifications()).rejects.toThrow('offline');
    expect(mockedRestore).toHaveBeenCalledTimes(1);
    expect(mockedSyncCategories).not.toHaveBeenCalled();
  });

  it('카테고리 복원이 실패해도 동기화는 계속한다', async () => {
    mockedRestore.mockRejectedValue(new Error('storage'));
    jest.spyOn(console, 'warn').mockImplementation(() => undefined);
    givenPlan(planItem('a', 10));
    await expect(syncNotifications()).resolves.toMatchObject({ status: 'synced', added: 1 });
  });

  it('반복 알림이 많아도 iOS에서는 64개까지만, 가까운 것부터 예약한다', async () => {
    givenPlan(...Array.from({ length: 80 }, (_, i) => withActions(`reminder:3:${i}`, i + 1)));
    const result = await syncNotifications();
    expect(result).toMatchObject({ status: 'synced', added: 64 });
    const last = mocked.scheduleNotificationAsync.mock.calls.at(-1)?.[0];
    expect(last?.identifier).toBe('reminder:3:63');
  });
});
