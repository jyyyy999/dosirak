import { alertSubtitle, SUMMARY_MAX } from '../alertLine';

describe('alertSubtitle', () => {
  it('문장이 없으면 켜짐/꺼짐', () => {
    expect(alertSubtitle({ enabled: true, summary: null })).toBe('켜짐');
    expect(alertSubtitle({ enabled: false })).toBe('꺼짐');
  });

  it('문장, 꺼져 있으면 앞에 꺼짐', () => {
    expect(alertSubtitle({ enabled: true, summary: '매일 08:00에 알려줘요' })).toBe(
      '매일 08:00에 알려줘요',
    );
    expect(alertSubtitle({ enabled: false, summary: '매일 08:00에 알려줘요' })).toBe(
      '꺼짐 · 매일 08:00에 알려줘요',
    );
  });

  it('조건은 둘째 줄, 긴 문장은 자른다', () => {
    const long = '가'.repeat(SUMMARY_MAX + 5);
    const text = alertSubtitle({
      enabled: true,
      summary: long,
      condition_summary: '잔 항목이 3 초과인 기록만',
    });
    const [first, second] = text.split('\n');
    expect(first).toHaveLength(SUMMARY_MAX);
    expect(first?.endsWith('…')).toBe(true);
    expect(second).toBe('이럴 때만 · 잔 항목이 3 초과인 기록만');
  });
});
