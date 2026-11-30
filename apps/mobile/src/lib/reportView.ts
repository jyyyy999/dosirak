/** 리포트 차트용 데이터 변환(react-native-gifted-charts 형식). */
import { chartPalette } from '@/components/theme';
import type { CategoryAmount, DailyAmount } from '@/features/types';

export type DonutSlice = {
  value: number;
  color: string;
  category: string;
  percent: number;
  count: number;
};

/** 지출(양수)만 도넛에 넣는다. 큰 순서로, 7개 넘으면 나머지는 "그 외"로 묶는다. */
export function donutSlices(byCategory: CategoryAmount[], max = 7): DonutSlice[] {
  const positive = byCategory.filter((c) => c.amount > 0).sort((a, b) => b.amount - a.amount);
  const head = positive.slice(0, max);
  const tail = positive.slice(max);
  const rows =
    tail.length > 0
      ? [
          ...head,
          {
            category: '그 외',
            amount: tail.reduce((s, c) => s + c.amount, 0),
            count: tail.reduce((s, c) => s + c.count, 0),
          },
        ]
      : head;
  const total = rows.reduce((s, c) => s + c.amount, 0);
  return rows.map((c, i) => ({
    value: c.amount,
    color: chartPalette[i % chartPalette.length] ?? '#A0AEC0',
    category: c.category,
    count: c.count,
    percent: total > 0 ? Math.round((c.amount / total) * 100) : 0,
  }));
}

export type LinePoint = { value: number; label: string; dataPointText?: string };

/** 일별 지출 → 라인 차트 점. 라벨은 너무 빽빽하지 않게 일부만 단다. */
export function linePoints(daily: DailyAmount[]): LinePoint[] {
  const sorted = [...daily].sort((a, b) => (a.date < b.date ? -1 : 1));
  const every = sorted.length > 14 ? 5 : 1;
  return sorted.map((d, i) => {
    const day = Number(d.date.slice(8, 10));
    const showLabel = every === 1 || i === 0 || day % every === 0;
    return { value: Math.max(0, d.amount), label: showLabel ? `${day}일` : '' };
  });
}

/** 이전 기간 대비 문구. "지난주보다 12,000원 더 썼어요" */
export function compareText(current: number, previous: number, unit: string): string {
  const diff = current - previous;
  if (previous === 0 && current === 0) {
    return `${unit}과 같아요`;
  }
  if (diff === 0) {
    return `${unit}과 똑같이 썼어요`;
  }
  const amount = Math.abs(diff).toLocaleString('en-US');
  return diff > 0 ? `${unit}보다 ${amount}원 더 썼어요` : `${unit}보다 ${amount}원 덜 썼어요`;
}
