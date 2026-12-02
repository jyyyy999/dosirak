import { channelForKind, CHANNELS } from '../channels';
import { deeplinkToHref, hrefFromNotificationData } from '../deeplink';
import { decidePermissionAction } from '../permission';

describe('channelForKind', () => {
  it('종류별로 채널을 나눈다', () => {
    expect(channelForKind('class')).toBe('class');
    expect(channelForKind('assignment')).toBe('assignment');
    expect(channelForKind('briefing')).toBe('briefing');
    expect(channelForKind('reminder')).toBe('reminder');
  });

  it('서버가 브리핑을 other로 보내도 브리핑 채널을 쓴다', () => {
    expect(channelForKind('other')).toBe('briefing');
  });

  it('채널은 수업/과제/브리핑/반복 알림/리포트/고정 알림 여섯 개다', () => {
    expect(CHANNELS.map((c) => c.id)).toEqual([
      'class',
      'assignment',
      'briefing',
      'reminder',
      'report',
      'pinned',
    ]);
    expect(CHANNELS.map((c) => c.name)).toEqual([
      '수업',
      '과제',
      '아침 브리핑',
      '반복 알림',
      '리포트',
      '고정 알림',
    ]);
  });

  it('고정 알림 채널은 소리·배너 없는 LOW다', () => {
    expect(CHANNELS.find((c) => c.id === 'pinned')?.importance).toBe('LOW');
  });
});

describe('deeplinkToHref', () => {
  it.each([
    ['dosirak://timetable?course=3', '/timetable?course=3'],
    ['dosirak://timetable', '/timetable'],
    ['dosirak:///timetable', '/timetable'],
    ['dosirak://ledger/report/weekly', '/ledger/report/weekly'],
    ['/timetable?assignment=7', '/timetable?assignment=7'],
    ['  DOSIRAK://timetable  ', '/timetable'],
  ])('%s → %s', (input, expected) => {
    expect(deeplinkToHref(input)).toBe(expected);
  });

  it.each([
    ['https://evil.example/x'],
    ['//evil.example/x'],
    ['other://timetable'],
    [''],
    [null],
    [undefined],
    [42],
  ])('라우팅할 수 없는 값 %p은 null', (input) => {
    expect(deeplinkToHref(input)).toBeNull();
  });
});

describe('hrefFromNotificationData', () => {
  it('data.deeplink에서 경로를 꺼낸다', () => {
    expect(hrefFromNotificationData({ deeplink: 'dosirak://timetable?course=1' })).toBe(
      '/timetable?course=1',
    );
  });

  it('deeplink가 없거나 data가 이상하면 null', () => {
    expect(hrefFromNotificationData({})).toBeNull();
    expect(hrefFromNotificationData({ deeplink: null })).toBeNull();
    expect(hrefFromNotificationData(null)).toBeNull();
    expect(hrefFromNotificationData('dosirak://timetable')).toBeNull();
  });
});

describe('decidePermissionAction', () => {
  it('허용됐으면 그대로 진행', () => {
    expect(decidePermissionAction({ granted: true, canAskAgain: true })).toBe('granted');
    expect(decidePermissionAction({ granted: true, canAskAgain: false })).toBe('granted');
  });

  it('아직 거절하지 않았으면 권한 창을 띄운다', () => {
    expect(decidePermissionAction({ granted: false, canAskAgain: true })).toBe('ask');
  });

  it('거절하고 다시 물을 수 없으면 설정으로 안내한다', () => {
    expect(decidePermissionAction({ granted: false, canAskAgain: false })).toBe('open-settings');
  });
});
