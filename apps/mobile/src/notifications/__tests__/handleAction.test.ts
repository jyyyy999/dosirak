import AsyncStorage from '@react-native-async-storage/async-storage';
import NetInfo from '@react-native-community/netinfo';

import { ApiError, apiFetch } from '@/api/client';
import { flushQueue, getQueue, resetQueueForTest } from '@/offline/queue';

import { handleActionPress } from '../handleAction';
import { sendNotificationAction } from '../sendAction';

jest.mock('@/api/client', () => {
  const actual = jest.requireActual<typeof import('@/api/client')>('@/api/client');
  return { ...actual, apiFetch: jest.fn() };
});

const mockedApi = jest.mocked(apiFetch);
const fetchNetInfo = NetInfo.fetch as jest.Mock;
const PRESSED = new Date('2026-12-01T00:05:00Z');
const OK = { plan_id: 'p1', action_id: 'done', status: 'recorded', record_id: 7 };

beforeEach(async () => {
  // resetAllMocks는 AsyncStorage 목업의 구현도 지우므로 쓰지 않는다(큐 저장을 실제로 거친다).
  mockedApi.mockReset();
  resetQueueForTest();
  await AsyncStorage.clear();
  fetchNetInfo.mockResolvedValue({ isConnected: true, isInternetReachable: true });
  mockedApi.mockResolvedValue(OK);
});

describe('sendNotificationAction', () => {
  it('POST /notifications/actions에 plan_id, action_id, acted_at을 보낸다', async () => {
    await sendNotificationAction('p1', 'done', PRESSED.toISOString());
    expect(mockedApi).toHaveBeenCalledWith('/notifications/actions', {
      method: 'POST',
      json: { plan_id: 'p1', action_id: 'done', acted_at: '2026-12-01T00:05:00.000Z' },
    });
  });
});

describe('handleActionPress', () => {
  it('온라인이면 바로 보낸다', async () => {
    const result = await handleActionPress('p1', 'done', '먹었어요', PRESSED);
    expect(result).toEqual({ status: 'sent', result: OK });
    expect(getQueue()).toHaveLength(0);
    expect(mockedApi).toHaveBeenCalledTimes(1);
  });

  it('오프라인이면 서버를 부르지 않고 큐에 넣는다', async () => {
    fetchNetInfo.mockResolvedValue({ isConnected: false, isInternetReachable: false });
    const result = await handleActionPress('p1', 'done', '먹었어요', PRESSED);
    expect(result.status).toBe('queued');
    expect(mockedApi).not.toHaveBeenCalled();
    expect(getQueue()).toHaveLength(1);
    expect(getQueue()[0]).toMatchObject({
      label: '알림 버튼: 먹었어요',
      op: {
        type: 'notificationAction',
        planId: 'p1',
        actionId: 'done',
        actedAt: '2026-12-01T00:05:00.000Z',
      },
    });
  });

  it('연결 실패(TypeError)도 큐에 넣는다', async () => {
    mockedApi.mockRejectedValue(new TypeError('Network request failed'));
    const result = await handleActionPress('p1', 'done', '먹었어요', PRESSED);
    expect(result.status).toBe('queued');
    expect(getQueue()).toHaveLength(1);
  });

  it('서버가 거절하면(404 등) 큐에 넣지 않고 오류를 그대로 던진다', async () => {
    mockedApi.mockRejectedValue(new ApiError(404, '알림 계획을 찾을 수 없습니다.'));
    await expect(handleActionPress('p1', 'done', '먹었어요', PRESSED)).rejects.toBeInstanceOf(
      ApiError,
    );
    expect(getQueue()).toHaveLength(0);
  });

  it('큐에 쌓인 버튼은 온라인이 되면 누른 시각 그대로 보낸다', async () => {
    fetchNetInfo.mockResolvedValue({ isConnected: false, isInternetReachable: false });
    await handleActionPress('p1', 'done', '먹었어요', PRESSED);
    fetchNetInfo.mockResolvedValue({ isConnected: true, isInternetReachable: true });

    const result = await flushQueue((op) =>
      op.type === 'notificationAction'
        ? sendNotificationAction(op.planId, op.actionId, op.actedAt)
        : Promise.reject(new Error('unexpected')),
    );
    expect(result).toMatchObject({ sent: 1, remaining: 0 });
    expect(mockedApi).toHaveBeenCalledWith(
      '/notifications/actions',
      expect.objectContaining({
        json: { plan_id: 'p1', action_id: 'done', acted_at: '2026-12-01T00:05:00.000Z' },
      }),
    );
  });

  it('큐 재전송 중 서버가 4xx로 거절하면 그 버튼은 버려진다', async () => {
    fetchNetInfo.mockResolvedValue({ isConnected: false, isInternetReachable: false });
    await handleActionPress('p1', 'done', '먹었어요', PRESSED);
    mockedApi.mockRejectedValue(new ApiError(404, '알림 계획을 찾을 수 없습니다.'));
    const result = await flushQueue((op) =>
      op.type === 'notificationAction'
        ? sendNotificationAction(op.planId, op.actionId, op.actedAt)
        : Promise.reject(new Error('unexpected')),
    );
    expect(result.dropped).toHaveLength(1);
    expect(result.remaining).toBe(0);
  });
});
