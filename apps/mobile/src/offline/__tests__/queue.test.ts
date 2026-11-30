import AsyncStorage from '@react-native-async-storage/async-storage';
import NetInfo from '@react-native-community/netinfo';

import { ApiError } from '@/api/client';

import {
  enqueue,
  flushQueue,
  getQueue,
  QUEUE_STORAGE_KEY,
  resetQueueForTest,
  submitOrQueue,
  type QueuedOp,
} from '../queue';

const op = (n: number): QueuedOp => ({
  type: 'createTransaction',
  body: { occurred_at: '2026-11-30T03:00:00Z', amount: n, merchant: '가게' } as never,
});

const fetchNetInfo = NetInfo.fetch as jest.Mock;

beforeEach(async () => {
  resetQueueForTest();
  await AsyncStorage.clear();
  fetchNetInfo.mockResolvedValue({ isConnected: true, isInternetReachable: true });
});

describe('offline queue', () => {
  it('넣은 항목을 AsyncStorage에 저장한다', async () => {
    await enqueue(op(1), '하나');
    const raw = await AsyncStorage.getItem(QUEUE_STORAGE_KEY);
    expect(JSON.parse(raw ?? '[]')).toHaveLength(1);
    expect(getQueue()[0]?.label).toBe('하나');
  });

  it('앱을 다시 켜도 저장된 큐를 읽어 보낸다', async () => {
    await enqueue(op(1), '하나');
    resetQueueForTest(); // 메모리만 비움(재시작 흉내)
    const execute = jest.fn().mockResolvedValue(undefined);
    const result = await flushQueue(execute);
    expect(execute).toHaveBeenCalledWith(op(1));
    expect(result).toEqual({ sent: 1, dropped: [], remaining: 0 });
  });

  it('네트워크 오류면 멈추고 남긴다, 4xx는 버린다', async () => {
    await enqueue(op(1), '하나');
    await enqueue(op(2), '둘');
    await enqueue(op(3), '셋');
    const execute = jest
      .fn()
      .mockRejectedValueOnce(new ApiError(422, '잘못된 값'))
      .mockResolvedValueOnce(undefined)
      .mockRejectedValueOnce(new TypeError('Network request failed'));
    const result = await flushQueue(execute);
    expect(result.sent).toBe(1);
    expect(result.dropped.map((i) => i.label)).toEqual(['하나']);
    expect(result.remaining).toBe(1);
    expect(getQueue()[0]?.label).toBe('셋');
  });

  it('오프라인이면 보내지 않고 큐에 넣는다', async () => {
    fetchNetInfo.mockResolvedValueOnce({ isConnected: false, isInternetReachable: false });
    const execute = jest.fn();
    const result = await submitOrQueue(op(1), '하나', execute);
    expect(result.status).toBe('queued');
    expect(execute).not.toHaveBeenCalled();
    expect(getQueue()).toHaveLength(1);
  });

  it('보내다 연결이 끊기면 큐에 넣고, 서버 오류는 그대로 던진다', async () => {
    const offline = await submitOrQueue(op(1), '하나', () =>
      Promise.reject(new TypeError('Network request failed')),
    );
    expect(offline.status).toBe('queued');
    await expect(
      submitOrQueue(op(2), '둘', () => Promise.reject(new ApiError(500, null))),
    ).rejects.toBeInstanceOf(ApiError);
    expect(getQueue()).toHaveLength(1);
  });

  it('온라인이면 바로 보낸다', async () => {
    const result = await submitOrQueue(op(1), '하나', () => Promise.resolve('ok'));
    expect(result).toEqual({ status: 'sent', result: 'ok' });
  });
});
