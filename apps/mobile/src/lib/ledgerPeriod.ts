/**
 * 지출 화면 기간(이번 달 / 지난달 / 올해)과 지난 기간 대비 한 줄(순수 로직).
 * 날짜 경계는 Asia/Seoul, 금액은 원 단위 정수(취소는 음수 그대로 더한다).
 */
import { formatWon, seoulParts } from './format';

export type LedgerPeriod = 'month' | 'lastMonth' | 'year';

export const PERIOD_LABEL: Record<LedgerPeriod, string> = {
  month: '이번 달',
  lastMonth: '지난달',
  year: '올해',
};

const SEOUL_OFFSET_MS = 9 * 60 * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;

/** 서울 날짜(y, m=1~12, d) 00:00 → UTC ISO. d가 그 달을 넘으면 Date가 다음 달로 넘긴다. */
function seoulMidnight(y: number, m: number, d: number): string {
  return new Date(Date.UTC(y, m - 1, d) - SEOUL_OFFSET_MS).toISOString();
}

function daysInMonth(y: number, m: number): number {
  return new Date(Date.UTC(y, m, 0)).getUTCDate();
}

export type Range = { from: string; to: string };

export type PeriodRanges = {
  /** 보여줄 기간 [from, to) */
  current: Range;
  /** 견줄 지난 기간. 진행 중인 기간이면 같은 날수만큼만 잘라 견준다. */
  previous: Range;
  /** 합계 아래 기간 글: "12월 1일 ~ 7일", "11월", "2026년" */
  caption: string;
  /** 비교 문구 주어: "지난달", "11월", "작년" */
  previousName: string;
};

export function periodRanges(period: LedgerPeriod, now: Date = new Date()): PeriodRanges {
  const p = seoulParts(now);
  if (period === 'month') {
    const prevY = p.month === 1 ? p.year - 1 : p.year;
    const prevM = p.month === 1 ? 12 : p.month - 1;
    // 지난달 같은 날까지(지난달이 더 짧으면 말일까지).
    const prevDay = Math.min(p.day, daysInMonth(prevY, prevM));
    return {
      current: {
        from: seoulMidnight(p.year, p.month, 1),
        to: seoulMidnight(p.year, p.month, p.day + 1),
      },
      previous: {
        from: seoulMidnight(prevY, prevM, 1),
        to: seoulMidnight(prevY, prevM, prevDay + 1),
      },
      caption: p.day === 1 ? `${p.month}월 1일` : `${p.month}월 1일 ~ ${p.day}일`,
      previousName: '지난달',
    };
  }
  if (period === 'lastMonth') {
    const y = p.month === 1 ? p.year - 1 : p.year;
    const m = p.month === 1 ? 12 : p.month - 1;
    const py = m === 1 ? y - 1 : y;
    const pm = m === 1 ? 12 : m - 1;
    return {
      current: { from: seoulMidnight(y, m, 1), to: seoulMidnight(y, m + 1, 1) },
      previous: { from: seoulMidnight(py, pm, 1), to: seoulMidnight(py, pm + 1, 1) },
      caption: y === p.year ? `${m}월` : `${y}년 ${m}월`,
      previousName: `${pm}월`,
    };
  }
  // 올해 1월 1일 ~ 오늘, 작년 1월 1일 ~ 작년 같은 날(2/29는 2/28로).
  const startToday = Date.UTC(p.year, p.month - 1, p.day);
  const elapsedDays = Math.round((startToday - Date.UTC(p.year, 0, 1)) / DAY_MS);
  const lastYearDay = Math.min(p.day, daysInMonth(p.year - 1, p.month));
  return {
    current: { from: seoulMidnight(p.year, 1, 1), to: seoulMidnight(p.year, p.month, p.day + 1) },
    previous: {
      from: seoulMidnight(p.year - 1, 1, 1),
      to: seoulMidnight(p.year - 1, p.month, lastYearDay + 1),
    },
    caption:
      elapsedDays === 0 ? `${p.year}년 1월 1일` : `${p.year}년 1월 1일 ~ ${p.month}월 ${p.day}일`,
    previousName: '작년',
  };
}

/** 지난 기간 대비 한 줄. 지난 기간 기록이 없으면 null(견줄 것이 없음). */
export function compareLine(
  current: number,
  previous: number | null,
  previousName: string,
): string | null {
  if (previous === null) return null;
  const diff = current - previous;
  if (diff === 0) return `${previousName}과 같아요`;
  return `${previousName}보다 ${formatWon(Math.abs(diff))} ${diff > 0 ? '더' : '덜'} 썼어요`;
}

export type CategoryTotal = { category: string; total: number };

/** 분류별 합계(큰 순). 분류 없음은 "미분류". 합이 0인 분류는 뺀다. */
export function categoryTotals(
  items: { amount: number; category?: string | null }[],
): CategoryTotal[] {
  const map = new Map<string, number>();
  for (const t of items) {
    const key = t.category || '미분류';
    map.set(key, (map.get(key) ?? 0) + t.amount);
  }
  return [...map.entries()]
    .filter(([, total]) => total !== 0)
    .map(([category, total]) => ({ category, total }))
    .sort((a, b) => b.total - a.total);
}

/**
 * 결제 문자 확인 시트 꼬리말: 넣으면 이번 달 지출과 (넣는 것 중 첫 분류의) 분류 합계가 얼마가 되는지.
 * 이번 달이 아닌 후보는 이번 달 합계에 더하지 않는다. 넣을 것이 없으면 null.
 */
export function projectionLine(
  existing: { amount: number; category?: string | null; occurred_at: string }[],
  chosen: { amount: number; category?: string | null; occurred_at: string }[],
  now: Date = new Date(),
): string | null {
  if (chosen.length === 0) return null;
  const p = seoulParts(now);
  const inMonth = (iso: string) => {
    const q = seoulParts(iso);
    return q.year === p.year && q.month === p.month;
  };
  const month = [...existing, ...chosen].filter((t) => inMonth(t.occurred_at));
  const total = month.reduce((s, t) => s + t.amount, 0);
  const category = chosen[0]?.category || null;
  const parts = [`넣으면 이번 달 지출 ${formatWon(total)}`];
  if (category) {
    const catTotal = month
      .filter((t) => (t.category || null) === category)
      .reduce((s, t) => s + t.amount, 0);
    parts.push(`${category} ${formatWon(catTotal)}`);
  }
  return parts.join(' · ');
}
