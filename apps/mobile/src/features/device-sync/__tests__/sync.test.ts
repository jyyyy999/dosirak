import AsyncStorage from '@react-native-async-storage/async-storage';

import { getAgent, listAgents } from '@/features/api';
import { listCollections, listRecords, updateRecord } from '@/features/collections/api';
import type { RecordOut } from '@/features/collections/types';

import * as device from '../device';
import { mappingToConfig } from '../mapping';
import { loadState } from '../storage';
import { resetDeviceSyncForTest, syncDeviceExports } from '../sync';
import { CAL_MAPPING, REM_MAPPING, TASKS, record } from '../testFixtures';
import type { DeviceExportMapping } from '../types';

jest.mock('@/features/api', () => ({ listAgents: jest.fn(), getAgent: jest.fn() }));
jest.mock('@/features/collections/api', () => ({
  listCollections: jest.fn(),
  listRecords: jest.fn(),
  updateRecord: jest.fn(),
}));
jest.mock('../device', () => ({
  getDevicePermission: jest.fn(),
  ensureDosirakCalendar: jest.fn(),
  createDeviceItem: jest.fn(),
  updateDeviceItem: jest.fn(),
  deleteDeviceItem: jest.fn(),
  readDeviceItem: jest.fn(),
}));

const api = { listAgents: jest.mocked(listAgents), getAgent: jest.mocked(getAgent) };
const records = {
  listCollections: jest.mocked(listCollections),
  listRecords: jest.mocked(listRecords),
  updateRecord: jest.mocked(updateRecord),
};
const dev = jest.mocked(device);

const DUE = new Date(Date.now() + 3 * 86_400_000).toISOString();

/** 기기 항목 저장소(가짜). */
let items: Map<string, { completed?: boolean; title: string }>;
let serverRecords: RecordOut[];

function givenAgent(mappings: DeviceExportMapping[]): void {
  api.listAgents.mockResolvedValue([{ id: 1, name: '할 일 관리' }] as never);
  api.getAgent.mockResolvedValue({
    id: 1,
    name: '할 일 관리',
    config: {
      name: '할 일 관리',
      triggers: [],
      steps: [],
      outputs: mappings.map((m) => ({ block: 'device_export', config: mappingToConfig(m) })),
      collections: [TASKS],
    },
  } as never);
}

beforeEach(async () => {
  // resetAllMocks는 AsyncStorage 목업 구현까지 지워서 clearAllMocks를 쓴다(구현은 아래에서 다시 정한다).
  jest.clearAllMocks();
  resetDeviceSyncForTest();
  await AsyncStorage.clear();
  items = new Map();
  serverRecords = [];
  let seq = 0;
  records.listCollections.mockResolvedValue([
    { id: 7, agent_id: 1, key: 'tasks', name: '할 일', spec: TASKS, archived: false },
  ] as never);
  records.listRecords.mockImplementation(async () => ({
    items: serverRecords,
    total: serverRecords.length,
    limit: 500,
    offset: 0,
  }));
  records.updateRecord.mockResolvedValue({} as never);
  dev.getDevicePermission.mockResolvedValue('granted');
  dev.ensureDosirakCalendar.mockImplementation(async (target) => `cal-${target}`);
  dev.createDeviceItem.mockImplementation(async (_cal, draft) => {
    seq += 1;
    const id = `item${seq}`;
    items.set(id, { title: draft.title, completed: draft.completed ?? undefined });
    return id;
  });
  dev.updateDeviceItem.mockImplementation(async (id, draft) => {
    items.set(id, { title: draft.title, completed: draft.completed ?? items.get(id)?.completed });
  });
  dev.deleteDeviceItem.mockImplementation(async (_t, id) => {
    items.delete(id);
  });
  dev.readDeviceItem.mockImplementation(async (_t, id) => {
    const item = items.get(id);
    return item ? { exists: true, completed: item.completed } : { exists: false };
  });
});

it('매핑이 없으면 아무것도 하지 않는다', async () => {
  givenAgent([]);
  await expect(syncDeviceExports()).resolves.toMatchObject({ status: 'no-mappings' });
  expect(dev.createDeviceItem).not.toHaveBeenCalled();
});

it('기록을 dosirak 캘린더에 만들고, 다시 동기화해도 중복으로 만들지 않는다', async () => {
  givenAgent([CAL_MAPPING]);
  serverRecords = [record(1, { title: '치과', due: DUE }), record(2, { title: '은행', due: DUE })];

  const first = await syncDeviceExports();
  expect(first).toMatchObject({ status: 'synced', created: 2, failed: 0 });
  expect(dev.createDeviceItem).toHaveBeenCalledWith(
    'cal-calendar',
    expect.objectContaining({ title: '치과' }),
  );
  expect(Object.keys((await loadState()).links['7:calendar'] ?? {})).toEqual(['1', '2']);

  const second = await syncDeviceExports();
  expect(second).toMatchObject({ created: 0, updated: 0, removed: 0 });
  expect(items.size).toBe(2);

  serverRecords = [record(1, { title: '치과 (변경)', due: DUE })];
  const third = await syncDeviceExports();
  expect(third).toMatchObject({ updated: 1, removed: 1 });
  expect([...items.values()].map((i) => i.title)).toEqual(['치과 (변경)']);
});

it('설정에서 매핑이 빠지면 기기 항목을 지운다', async () => {
  givenAgent([CAL_MAPPING]);
  serverRecords = [record(1, { title: '치과', due: DUE })];
  await syncDeviceExports();
  expect(items.size).toBe(1);

  givenAgent([]);
  await expect(syncDeviceExports()).resolves.toMatchObject({ status: 'synced', removed: 1 });
  expect(items.size).toBe(0);
  expect((await loadState()).links).toEqual({});
});

it('매핑에 오류가 있으면 건너뛰되 이미 내보낸 항목은 지우지 않는다', async () => {
  givenAgent([CAL_MAPPING]);
  serverRecords = [record(1, { title: '치과', due: DUE })];
  await syncDeviceExports();

  givenAgent([{ ...CAL_MAPPING, start_field: 'memo' }]);
  const result = await syncDeviceExports();
  expect(result.status === 'synced' && result.mappings[0]?.errors[0]).toContain('시작 칸');
  expect(items.size).toBe(1);
});

it('기기에서 완료한 미리알림을 서버 기록의 done_field에 반영한다', async () => {
  givenAgent([REM_MAPPING]);
  serverRecords = [record(1, { title: '보고서', due: DUE, done: false })];
  await syncDeviceExports();
  const [id] = [...items.keys()];
  items.set(id!, { title: '보고서', completed: true });

  const result = await syncDeviceExports();
  expect(result).toMatchObject({ doneUpdates: 1, failed: 0 });
  expect(records.updateRecord).toHaveBeenCalledWith(7, 1, { data: { done: true } });
});

it('서버 반영이 실패하면 연결을 그대로 두어 다음에 다시 시도한다', async () => {
  givenAgent([REM_MAPPING]);
  serverRecords = [record(1, { title: '보고서', due: DUE, done: false })];
  await syncDeviceExports();
  const [id] = [...items.keys()];
  items.set(id!, { title: '보고서', completed: true });

  records.updateRecord.mockRejectedValueOnce(new Error('offline'));
  await expect(syncDeviceExports()).resolves.toMatchObject({ failed: 1, doneUpdates: 0 });
  await expect(syncDeviceExports()).resolves.toMatchObject({ failed: 0, doneUpdates: 1 });
});

it('권한이 없으면 만들지 않고 이유를 돌려준다', async () => {
  givenAgent([CAL_MAPPING]);
  serverRecords = [record(1, { title: '치과', due: DUE })];
  dev.getDevicePermission.mockResolvedValue('denied');
  const result = await syncDeviceExports();
  expect(result.status === 'synced' && result.mappings[0]?.errors).toEqual([
    '캘린더 권한이 없어요.',
  ]);
  expect(dev.createDeviceItem).not.toHaveBeenCalled();
});

it('dosirak 캘린더가 새로 만들어지면 옛 연결을 버리고 다시 만든다', async () => {
  givenAgent([CAL_MAPPING]);
  serverRecords = [record(1, { title: '치과', due: DUE })];
  await syncDeviceExports();
  items.clear(); // 사용자가 캘린더째 지움
  dev.ensureDosirakCalendar.mockResolvedValue('cal-new');
  await expect(syncDeviceExports()).resolves.toMatchObject({ created: 1 });
  expect(items.size).toBe(1);
});
