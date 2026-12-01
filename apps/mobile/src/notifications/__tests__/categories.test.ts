import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Notifications from 'expo-notifications';

import { categoryIdForActions } from '../actions';
import { CATEGORY_STORAGE_KEY, restoreCategories, syncCategories } from '../categories';
import type { PlanAction, PlanItem } from '../types';

jest.mock('expo-notifications', () => ({ setNotificationCategoryAsync: jest.fn() }));

const mocked = jest.mocked(Notifications);
const DONE: PlanAction = { id: 'done', label: '먹었어요', record: null };
const SKIP: PlanAction = { id: 'skip', label: '건너뛰기' };

function reminder(id: string, actions: PlanAction[] | null): PlanItem {
  return {
    plan_id: id,
    fire_at: '2026-12-01T00:00:00Z',
    title: '약',
    body: '',
    deeplink: null,
    kind: 'reminder',
    actions,
  };
}

beforeEach(async () => {
  // resetAllMocks는 AsyncStorage 목업의 구현도 지우므로 쓰지 않는다.
  mocked.setNotificationCategoryAsync.mockReset();
  await AsyncStorage.clear();
  mocked.setNotificationCategoryAsync.mockResolvedValue(null as never);
});

describe('syncCategories', () => {
  it('계획의 버튼 구성마다 카테고리를 한 번씩 등록하고 앱을 앞으로 가져오지 않는다', async () => {
    await syncCategories([
      reminder('a', [DONE, SKIP]),
      reminder('b', [DONE, SKIP]),
      reminder('c', null),
    ]);
    expect(mocked.setNotificationCategoryAsync).toHaveBeenCalledTimes(1);
    expect(mocked.setNotificationCategoryAsync).toHaveBeenCalledWith(
      categoryIdForActions([DONE, SKIP]),
      [
        { identifier: 'done', buttonTitle: '먹었어요', options: { opensAppToForeground: false } },
        { identifier: 'skip', buttonTitle: '건너뛰기', options: { opensAppToForeground: false } },
      ],
    );
  });

  it('버튼이 없는 계획이면 등록하지 않고 저장본은 빈 목록으로 교체한다', async () => {
    await syncCategories([reminder('a', [DONE])]);
    await syncCategories([reminder('b', null)]);
    expect(mocked.setNotificationCategoryAsync).toHaveBeenCalledTimes(1);
    expect(JSON.parse((await AsyncStorage.getItem(CATEGORY_STORAGE_KEY)) ?? 'null')).toEqual([]);
  });
});

describe('restoreCategories', () => {
  it('저장본이 없으면 아무것도 하지 않는다', async () => {
    await restoreCategories();
    expect(mocked.setNotificationCategoryAsync).not.toHaveBeenCalled();
  });

  it('앱을 다시 켜면 저장해 둔 카테고리를 같은 내용으로 다시 등록한다', async () => {
    await syncCategories([reminder('a', [DONE, SKIP])]);
    const registered = mocked.setNotificationCategoryAsync.mock.calls[0];
    jest.mocked(mocked.setNotificationCategoryAsync).mockClear();

    await restoreCategories();
    expect(mocked.setNotificationCategoryAsync.mock.calls[0]).toEqual(registered);
  });

  it('저장본이 깨져 있으면 무시한다', async () => {
    for (const raw of ['{not json', '{"a":1}', '[1,"x",["id","notarray"],["id",[{"id":1}]]]']) {
      await AsyncStorage.setItem(CATEGORY_STORAGE_KEY, raw);
      await expect(restoreCategories()).resolves.toBeUndefined();
    }
    expect(mocked.setNotificationCategoryAsync).not.toHaveBeenCalled();
  });
});
