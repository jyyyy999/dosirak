import { slotLabel, weekdaysText } from '../slots';

describe('빈칸 글', () => {
  it.each([
    [[], '매일'],
    [['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'], '매일'],
    [['mon', 'tue', 'wed', 'thu', 'fri'], '평일'],
    [['sun', 'sat'], '주말'],
    [['sun'], '매주 일요일'],
    [['wed', 'mon'], '매주 월·수요일'],
  ])('요일 %j → %s (서버 weekdays_text와 같음)', (value, text) => {
    expect(weekdaysText(value)).toBe(text);
    expect(slotLabel({ kind: 'weekdays', title: '요일' }, value)).toBe(text);
  });

  it('목록은 가운뎃점으로 붙인다', () => {
    expect(slotLabel({ kind: 'number', title: '알림', unit: '시간' }, [24, 1])).toBe(
      '24시간·1시간',
    );
  });
});
