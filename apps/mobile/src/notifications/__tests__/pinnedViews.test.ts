import { ApiError, apiFetch } from '@/api/client';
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

const spec = {
  ...TASKS,
  views: [
    { key: 'today', name: '오늘', pin: true },
    { key: 'all', name: '전체' },
    { key: 'broken', pin: true },
  ],
};

beforeEach(() => jest.resetAllMocks());

describe('pinnedViewsOf', () => {
  it('pin=true이고 모양이 맞는 보기만, 보관된 컬렉션은 없음', () => {
    expect(pinnedViewsOf({ spec, archived: false } as never)).toEqual([
      { key: 'today', name: '오늘', pin: true },
    ]);
    expect(pinnedViewsOf({ spec, archived: true } as never)).toEqual([]);
    expect(pinnedViewsOf({ spec: TASKS, archived: false })).toEqual([]);
  });
});

describe('loadPinnedViews', () => {
  it('보기 기록을 받아 한 줄씩 만든다. 엔드포인트가 없으면(404) 건너뛴다', async () => {
    mockedList.mockResolvedValue([
      { id: 7, agent_id: 1, key: 'tasks', name: '할 일', spec, archived: false },
      { id: 8, agent_id: 1, key: 'other', name: '기타', spec, archived: false },
    ] as never);
    mockedFetch.mockImplementation(async (path: string) => {
      if (path.startsWith('/collections/8/')) {
        throw new ApiError(404, 'Not Found');
      }
      return { items: [record(1, { title: '장보기', memo: '우유' })], total: 3 };
    });
    const views = await loadPinnedViews();
    expect(mockedFetch).toHaveBeenCalledWith('/collections/7/views/today/records?limit=5');
    expect(views).toEqual([
      {
        collectionId: 7,
        collectionName: '할 일',
        viewKey: 'today',
        viewName: '오늘',
        total: 3,
        items: [{ title: '장보기', detail: '우유' }],
      },
    ]);
  });
});
