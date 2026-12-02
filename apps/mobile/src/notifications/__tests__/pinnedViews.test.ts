import { ApiError, apiFetch } from '@/api/client';
import type { CollectionSpec } from '@/features/collections/types';
import { listCollections } from '@/features/collections/api';
import { TASKS, record } from '@/features/device-sync/testFixtures';

import { loadPinnedViews, pinnedViewsOf } from '../pinnedViews';

jest.mock('@/api/client', () => {
  const actual = jest.requireActual('@/api/client');
  return { ...actual, apiFetch: jest.fn() };
});
jest.mock('@/features/collections/api', () => ({ listCollections: jest.fn() }));

const mockedFetch = jest.mocked(apiFetch);
const mockedList = jest.mocked(listCollections);

/** B1a CollectionViewSpec 모양 그대로. */
const spec: CollectionSpec = {
  ...TASKS,
  views: [
    {
      key: 'today',
      label: '오늘',
      filter: [{ field: 'due', op: '오늘' }],
      sort: [{ field: 'due', direction: 'asc' }],
      limit: 50,
      pin: true,
    },
    { key: 'all', label: '전체', filter: [], sort: [], limit: 50, pin: false },
  ],
};

beforeEach(() => jest.resetAllMocks());

describe('pinnedViewsOf', () => {
  it('pin=true 보기만, 보관된 컬렉션이나 보기가 없는 컬렉션은 없음', () => {
    expect(pinnedViewsOf({ spec, archived: false }).map((v) => v.key)).toEqual(['today']);
    expect(pinnedViewsOf({ spec, archived: true })).toEqual([]);
    expect(pinnedViewsOf({ spec: TASKS, archived: false })).toEqual([]);
  });
});

describe('loadPinnedViews', () => {
  it('GET /collections/{id}/views/{key} 결과로 한 줄씩 만든다. 그사이 지워진 보기(404)는 건너뛴다', async () => {
    mockedList.mockResolvedValue([
      { id: 7, agent_id: 1, key: 'tasks', name: '할 일', spec, archived: false },
      { id: 8, agent_id: 1, key: 'other', name: '기타', spec, archived: false },
    ] as never);
    const items = Array.from({ length: 7 }, (_, i) => record(i + 1, { title: `일 ${i + 1}` }));
    items[0] = record(1, { title: '장보기', memo: '우유' });
    mockedFetch.mockImplementation(async (path: string) => {
      if (path.startsWith('/collections/8/')) {
        throw new ApiError(404, '보기를 찾을 수 없습니다.');
      }
      return { items, total: 9, limit: 50, offset: 0 };
    });
    const views = await loadPinnedViews();
    expect(mockedFetch).toHaveBeenCalledWith('/collections/7/views/today');
    expect(views).toHaveLength(1);
    expect(views[0]).toMatchObject({
      collectionId: 7,
      collectionName: '할 일',
      viewKey: 'today',
      viewName: '오늘',
      total: 9,
    });
    expect(views[0]?.items).toHaveLength(5);
    expect(views[0]?.items[0]).toEqual({ title: '장보기', detail: '우유' });
  });

  it('404가 아닌 오류는 그대로 던진다(다음 갱신 때 다시)', async () => {
    mockedList.mockResolvedValue([
      { id: 7, agent_id: 1, key: 'tasks', name: '할 일', spec, archived: false },
    ] as never);
    mockedFetch.mockRejectedValue(new ApiError(500, 'boom'));
    await expect(loadPinnedViews()).rejects.toThrow('boom');
  });
});
