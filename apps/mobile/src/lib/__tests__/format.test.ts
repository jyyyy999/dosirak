import {
  addMonths,
  daysUntil,
  formatDateHeader,
  formatDday,
  formatTime,
  formatWon,
  monthRange,
  parseWonInput,
  seoulDateKey,
  seoulParts,
  seoulToIso,
  weekStartKey,
} from '../format';

describe('formatWon', () => {
  it('천 단위 쉼표와 원을 붙인다', () => {
    expect(formatWon(12345)).toBe('12,345원');
    expect(formatWon(0)).toBe('0원');
    expect(formatWon(-5000)).toBe('-5,000원');
  });
});

describe('parseWonInput', () => {
  it('숫자만 남겨 정수로 바꾼다', () => {
    expect(parseWonInput('12,000원')).toBe(12000);
    expect(parseWonInput('-4500')).toBe(-4500);
    expect(parseWonInput('')).toBeNull();
    expect(parseWonInput('원')).toBeNull();
  });
});

describe('Asia/Seoul 변환', () => {
  it('UTC 15:00은 서울 다음 날 0시다', () => {
    expect(seoulDateKey('2026-11-29T15:00:00Z')).toBe('2026-11-30');
    expect(formatTime('2026-11-29T15:05:00Z')).toBe('00:05');
  });

  it('요일은 0=월 ... 6=일', () => {
    expect(seoulParts('2026-11-30T03:00:00Z').weekday).toBe(0); // 2026-11-30은 월요일
    expect(seoulParts('2026-11-29T03:00:00Z').weekday).toBe(6);
  });

  it('서울 벽시계 시각을 UTC ISO로 바꾼다', () => {
    expect(seoulToIso('2026-11-30', '09:00')).toBe('2026-11-30T00:00:00.000Z');
  });

  it('그 달 범위는 서울 1일 0시부터 다음 달 1일 0시까지', () => {
    expect(monthRange('2026-12')).toEqual({
      from: '2026-11-30T15:00:00.000Z',
      to: '2026-12-31T15:00:00.000Z',
    });
  });

  it('주 시작은 월요일', () => {
    expect(weekStartKey(new Date('2026-12-03T03:00:00Z'))).toBe('2026-11-30');
    expect(weekStartKey(new Date('2026-11-29T03:00:00Z'))).toBe('2026-11-23');
  });

  it('달을 더한다', () => {
    expect(addMonths('2026-12', 1)).toBe('2027-01');
    expect(addMonths('2026-01', -1)).toBe('2025-12');
  });
});

describe('D-day', () => {
  const now = new Date('2026-11-30T03:00:00Z'); // 서울 11/30 12시

  it('서울 달력 기준으로 센다', () => {
    expect(formatDday('2026-11-30T14:59:00Z', now)).toBe('D-day'); // 서울 11/30 23:59
    expect(formatDday('2026-11-30T15:00:00Z', now)).toBe('D-1'); // 서울 12/1 0시
    expect(formatDday('2026-11-28T03:00:00Z', now)).toBe('D+2');
    expect(daysUntil('2026-12-03T03:00:00Z', now)).toBe(3);
  });

  it('날짜 섹션 제목에 오늘·어제를 붙인다', () => {
    expect(formatDateHeader('2026-11-30', now)).toBe('오늘 · 11월 30일 (월)');
    expect(formatDateHeader('2026-11-29', now)).toBe('어제 · 11월 29일 (일)');
    expect(formatDateHeader('2026-11-27', now)).toBe('11월 27일 (금)');
  });
});
