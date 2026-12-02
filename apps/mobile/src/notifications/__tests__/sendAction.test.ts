import { apiFetch } from '@/api/client';

import { cancelScheduledForRecord } from '../recordPlan';
import { sendNotificationAction } from '../sendAction';
import { syncNotifications } from '../sync';

jest.mock('@/api/client', () => ({ apiFetch: jest.fn() }));
jest.mock('@/api/queryClient', () => ({ queryClient: { invalidateQueries: jest.fn() } }));
jest.mock('../recordPlan', () => ({
  ...jest.requireActual('../recordPlan'),
  cancelScheduledForRecord: jest.fn(),
}));
jest.mock('../sync', () => ({ syncNotifications: jest.fn() }));

const mockedApi = jest.mocked(apiFetch);
const mockedCancel = jest.mocked(cancelScheduledForRecord);
const mockedSync = jest.mocked(syncNotifications);
const PLAN = 'record:7:41:0123456789ab:0123456789:1764666000000000';

beforeEach(() => {
  jest.resetAllMocks();
  mockedCancel.mockResolvedValue();
  mockedSync.mockResolvedValue({ status: 'synced', added: 1, cancelled: 0, failed: 0 });
});

const flush = () => new Promise<void>((resolve) => setImmediate(() => resolve()));

it('record 계획 버튼이 반영되면 폰의 대신 미루기 알림을 지우고 서버 계획을 다시 받는다', async () => {
  mockedApi.mockResolvedValue({
    plan_id: PLAN,
    action_id: 'snooze',
    status: 'recorded',
    record_id: 41,
  });
  await sendNotificationAction(PLAN, 'snooze', '2026-12-02T00:00:00Z');
  await flush();
  expect(mockedCancel).toHaveBeenCalledWith(
    { collectionId: 7, recordId: 41, prefix: 'record:7:41:' },
    { snoozesOnly: true },
  );
  expect(mockedSync).toHaveBeenCalledTimes(1);
});

it('이미 처리된 버튼(duplicate)이어도 계획을 맞춘다', async () => {
  mockedApi.mockResolvedValue({ plan_id: PLAN, action_id: 'done', status: 'duplicate' });
  await sendNotificationAction(PLAN, 'done', '2026-12-02T00:00:00Z');
  await flush();
  expect(mockedSync).toHaveBeenCalledTimes(1);
});

it('일반 반복 알림 버튼은 계획을 다시 받지 않는다', async () => {
  mockedApi.mockResolvedValue({ plan_id: 'reminder:3:a', action_id: 'done', status: 'recorded' });
  await sendNotificationAction('reminder:3:a', 'done', '2026-12-02T00:00:00Z');
  await flush();
  expect(mockedCancel).not.toHaveBeenCalled();
  expect(mockedSync).not.toHaveBeenCalled();
});
