import AsyncStorage from '@react-native-async-storage/async-storage';

import { DEVICE_SYNC_STORAGE_KEY, emptyState, loadState, parseState, saveState } from '../storage';

describe('parseState', () => {
  it('없거나 깨졌거나 버전이 다르면 빈 상태', () => {
    expect(parseState(null)).toEqual(emptyState());
    expect(parseState('{')).toEqual(emptyState());
    expect(parseState(JSON.stringify({ version: 2 }))).toEqual(emptyState());
  });

  it('모양이 틀린 연결만 버린다', () => {
    const raw = JSON.stringify({
      version: 1,
      calendars: { calendar: 'c1', reminders: 5 },
      links: {
        '7:calendar': {
          1: { deviceId: 'ev1', hash: 'h', done: null },
          2: { deviceId: 3, hash: 'h', done: null },
        },
        bad: 'x',
      },
    });
    expect(parseState(raw)).toEqual({
      version: 1,
      calendars: { calendar: 'c1' },
      links: { '7:calendar': { 1: { deviceId: 'ev1', hash: 'h', done: null } } },
    });
  });
});

it('저장하고 다시 읽는다', async () => {
  const state = { ...emptyState(), calendars: { calendar: 'c1' } };
  state.links['7:calendar'] = { 1: { deviceId: 'ev1', hash: 'h', done: null } };
  await saveState(state);
  expect(await AsyncStorage.getItem(DEVICE_SYNC_STORAGE_KEY)).toContain('ev1');
  expect(await loadState()).toEqual(state);
});
