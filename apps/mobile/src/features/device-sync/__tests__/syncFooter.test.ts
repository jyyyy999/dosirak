import { syncFooter } from '../components/DeviceSyncSettingsCard';

describe('syncFooter', () => {
  it('마지막 동기화 한 줄만 보여준다', () => {
    // 2026-12-07 13:03Z = 서울 22:03
    expect(syncFooter({ status: 'no-mappings', at: '2026-12-07T13:03:00Z' }, null)).toBe(
      '12월 7일 22:03에 맞췄어요',
    );
  });

  it('실패하면 짧게 알린다', () => {
    expect(syncFooter(null, '네트워크 오류')).toBe('동기화하지 못했어요');
  });
});
