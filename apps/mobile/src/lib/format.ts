/**
 * 금액·날짜 표시 유틸. 금액은 원 단위 정수, 시간은 서버가 UTC로 주고 화면은 Asia/Seoul로 보여준다.
 *
 * 한국은 서머타임이 없어서 Intl 시간대 지원에 기대지 않고 +9시간 고정 오프셋으로 계산한다.
 */

const SEOUL_OFFSET_MS = 9 * 60 * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;
export const WEEKDAY_KO = ['월', '화', '수', '목', '금', '토', '일'] as const;

/** 12345 → "12,345원", -5000 → "-5,000원" */
export function formatWon(amount: number): string {
  const sign = amount < 0 ? '-' : '';
  return `${sign}${Math.abs(Math.trunc(amount)).toLocaleString('en-US')}원`;
}

/** 숫자만 남긴 정수. 빈 값이면 null. "12,000원" → 12000 */
export function parseWonInput(text: string): number | null {
  const negative = text.trim().startsWith('-');
  const digits = text.replace(/[^0-9]/g, '');
  if (!digits) {
    return null;
  }
  const value = Number.parseInt(digits, 10);
  return negative ? -value : value;
}

export type SeoulParts = {
  year: number;
  month: number; // 1~12
  day: number;
  hour: number;
  minute: number;
  /** 0=월 ... 6=일 (서버 Course.weekday와 같은 규칙) */
  weekday: number;
};

export function seoulParts(input: string | Date): SeoulParts {
  const ms = (typeof input === 'string' ? new Date(input) : input).getTime() + SEOUL_OFFSET_MS;
  const d = new Date(ms);
  return {
    year: d.getUTCFullYear(),
    month: d.getUTCMonth() + 1,
    day: d.getUTCDate(),
    hour: d.getUTCHours(),
    minute: d.getUTCMinutes(),
    weekday: (d.getUTCDay() + 6) % 7,
  };
}

const pad = (n: number): string => String(n).padStart(2, '0');

/** Asia/Seoul 날짜 키 "YYYY-MM-DD" */
export function seoulDateKey(input: string | Date): string {
  const p = seoulParts(input);
  return `${p.year}-${pad(p.month)}-${pad(p.day)}`;
}

/** Asia/Seoul "YYYY-MM" */
export function seoulMonthKey(input: string | Date): string {
  const p = seoulParts(input);
  return `${p.year}-${pad(p.month)}`;
}

/** "14:05" */
export function formatTime(input: string | Date): string {
  const p = seoulParts(input);
  return `${pad(p.hour)}:${pad(p.minute)}`;
}

/** 서버 time 문자열 "09:00:00" → "09:00" */
export function formatClock(time: string): string {
  return time.slice(0, 5);
}

/** "11월 30일 (월)" — 날짜 키 기준 */
export function formatDateKey(key: string): string {
  const [y, m, d] = key.split('-').map(Number) as [number, number, number];
  const weekday = (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
  return `${m}월 ${d}일 (${WEEKDAY_KO[weekday]})`;
}

/** 날짜 섹션 제목. 오늘·어제는 그렇게 쓴다. */
export function formatDateHeader(key: string, now: Date = new Date()): string {
  const today = seoulDateKey(now);
  const yesterday = seoulDateKey(new Date(now.getTime() - DAY_MS));
  if (key === today) {
    return `오늘 · ${formatDateKey(key)}`;
  }
  if (key === yesterday) {
    return `어제 · ${formatDateKey(key)}`;
  }
  return formatDateKey(key);
}

/** "11월 30일 (월) 14:05" */
export function formatDateTime(input: string | Date): string {
  return `${formatDateKey(seoulDateKey(input))} ${formatTime(input)}`;
}

function dayNumber(key: string): number {
  const [y, m, d] = key.split('-').map(Number) as [number, number, number];
  return Math.round(Date.UTC(y, m - 1, d) / DAY_MS);
}

/** 마감까지 남은 날(Asia/Seoul 달력 기준). 오늘 마감이면 0, 지났으면 음수. */
export function daysUntil(dueAt: string, now: Date = new Date()): number {
  return dayNumber(seoulDateKey(dueAt)) - dayNumber(seoulDateKey(now));
}

/** "D-3", "D-day", "D+1" */
export function formatDday(dueAt: string, now: Date = new Date()): string {
  const days = daysUntil(dueAt, now);
  if (days === 0) {
    return 'D-day';
  }
  return days > 0 ? `D-${days}` : `D+${-days}`;
}

/** Asia/Seoul 날짜 키 + "HH:MM" → UTC ISO 문자열 */
export function seoulToIso(dateKey: string, clock: string): string {
  const [y, m, d] = dateKey.split('-').map(Number) as [number, number, number];
  const [hh, mm] = clock.split(':').map(Number) as [number, number];
  return new Date(Date.UTC(y, m - 1, d, hh, mm) - SEOUL_OFFSET_MS).toISOString();
}

/** 그 달 1일 00:00(Asia/Seoul)부터 다음 달 1일 00:00까지 [from, to) UTC ISO */
export function monthRange(month: string): { from: string; to: string } {
  const [y, m] = month.split('-').map(Number) as [number, number];
  const from = new Date(Date.UTC(y, m - 1, 1) - SEOUL_OFFSET_MS);
  const to = new Date(Date.UTC(y, m, 1) - SEOUL_OFFSET_MS);
  return { from: from.toISOString(), to: to.toISOString() };
}

/** 월요일 날짜 키(Asia/Seoul). 주간 리포트 week_start에 쓴다. */
export function weekStartKey(now: Date = new Date()): string {
  const p = seoulParts(now);
  const monday = new Date(Date.UTC(p.year, p.month - 1, p.day) - p.weekday * DAY_MS);
  return `${monday.getUTCFullYear()}-${pad(monday.getUTCMonth() + 1)}-${pad(monday.getUTCDate())}`;
}

/** 날짜 키에 n일을 더한다. */
export function addDays(key: string, n: number): string {
  const [y, m, d] = key.split('-').map(Number) as [number, number, number];
  const t = new Date(Date.UTC(y, m - 1, d) + n * DAY_MS);
  return `${t.getUTCFullYear()}-${pad(t.getUTCMonth() + 1)}-${pad(t.getUTCDate())}`;
}

/** "YYYY-MM"에 n달을 더한다. */
export function addMonths(month: string, n: number): string {
  const [y, m] = month.split('-').map(Number) as [number, number];
  const t = new Date(Date.UTC(y, m - 1 + n, 1));
  return `${t.getUTCFullYear()}-${pad(t.getUTCMonth() + 1)}`;
}

/** "2026-11" → "11월" (올해가 아니면 "2025년 11월") */
export function formatMonth(month: string, now: Date = new Date()): string {
  const [y, m] = month.split('-').map(Number) as [number, number];
  return y === seoulParts(now).year ? `${m}월` : `${y}년 ${m}월`;
}

/** 지금부터 얼마나 지났는지. "방금", "5분 전", "3시간 전", "2일 전" */
export function formatRelative(input: string, now: Date = new Date()): string {
  const diff = now.getTime() - new Date(input).getTime();
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) {
    return '방금';
  }
  if (minutes < 60) {
    return `${minutes}분 전`;
  }
  const hours = Math.floor(minutes / 60);
  if (hours < 24) {
    return `${hours}시간 전`;
  }
  return `${Math.floor(hours / 24)}일 전`;
}
