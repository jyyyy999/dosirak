import AsyncStorage from '@react-native-async-storage/async-storage';

import {
  getConnectedSchools,
  markSchoolConnected,
  markSchoolDisconnected,
  SCHOOL_CONNECTED_KEY,
} from '../connected';
import { AUTO_MISS_HINT, outcomeOf, timeoutOutcome } from '../flow';
import type { ImportItem } from '../types';

const item: ImportItem = {
  title: '가상 과제',
  dueAt: '2026-12-10T23:59:00+09:00',
  allDay: false,
  kind: 'assignment',
};

describe('outcomeOf', () => {
  it('과제가 있으면 자동이든 수동이든 미리보기', () => {
    for (const auto of [true, false]) {
      expect(outcomeOf({ type: 'result', items: [item], skipped: 1, pages: 2 }, auto)).toEqual({
        kind: 'preview',
        items: [item],
        skipped: 1,
      });
    }
  });

  it('자동 읽기 실패는 웹뷰에 남는다', () => {
    expect(outcomeOf({ type: 'not-ready' }, true)).toEqual({ kind: 'browsing', hint: null });
    expect(outcomeOf({ type: 'error', reason: 'list-not-found' }, true)).toEqual({
      kind: 'browsing',
      hint: AUTO_MISS_HINT,
    });
    expect(outcomeOf({ type: 'result', items: [], skipped: 0, pages: 2 }, true)).toEqual({
      kind: 'browsing',
      hint: AUTO_MISS_HINT,
    });
    expect(timeoutOutcome(true)).toEqual({ kind: 'browsing', hint: AUTO_MISS_HINT });
  });

  it('수동 읽기 실패는 이유와 함께 실패 화면', () => {
    expect(outcomeOf({ type: 'error', reason: 'list-not-found' }, false)).toEqual({
      kind: 'failed',
      reason: 'list-not-found',
    });
    expect(outcomeOf({ type: 'error', reason: '이상한값' }, false)).toEqual({
      kind: 'failed',
      reason: 'unknown',
    });
    expect(outcomeOf({ type: 'result', items: [], skipped: 0, pages: 2 }, false)).toEqual({
      kind: 'failed',
      reason: 'empty',
    });
    expect(timeoutOutcome(false)).toEqual({ kind: 'failed', reason: 'timeout' });
  });

  it('수동 읽기에서 로그인 전이면 로그인 안내와 함께 웹뷰에 남는다', () => {
    expect(outcomeOf({ type: 'not-ready' }, false)).toEqual({
      kind: 'browsing',
      hint: '먼저 학교 화면에서 로그인해 주세요.',
    });
  });
});

describe('학교 연결 기억', () => {
  beforeEach(() => AsyncStorage.clear());

  it('읽은 학교만 기억하고, 끊으면 지운다', async () => {
    expect(await getConnectedSchools()).toEqual([]);
    await markSchoolConnected('syu-eclass');
    await markSchoolConnected('syu-eclass');
    expect(await getConnectedSchools()).toEqual(['syu-eclass']);
    await markSchoolDisconnected('syu-eclass');
    expect(await getConnectedSchools()).toEqual([]);
  });

  it('깨진 저장값은 빈 목록', async () => {
    await AsyncStorage.setItem(SCHOOL_CONNECTED_KEY, '{oops');
    expect(await getConnectedSchools()).toEqual([]);
  });
});
