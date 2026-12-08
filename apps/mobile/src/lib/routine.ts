/**
 * 매일 챙길 것(루틴) 상세 계산(순수 함수). 루틴 = 반복 알림(recurring_reminder) 규칙 중 시각(time)이
 * 있고, 누르면 냉장고에 기록을 남기는 알림 버튼이 붙은 첫 규칙. 화면은 이 규칙 하나만 다룬다.
 */
import type { AgentConfig } from '@/features/types';

import { addDays, seoulDateKey, WEEKDAY_KO } from './format';

export const WEEKDAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'] as const;
export type Weekday = (typeof WEEKDAYS)[number];

export type RoutineAction = {
  id: string;
  label: string;
  collection: string;
  data: Record<string, unknown>;
};

export type Routine = {
  stepIndex: number;
  scheduleIndex: number;
  /** 알림 시각 HH:MM(Asia/Seoul) */
  time: string;
  /** null이면 매일 */
  weekdays: Weekday[] | null;
  title: string;
  body: string;
  action: RoutineAction;
  /** 같은 반찬의 다른 알림 규칙 수(다시 알림처럼 쓰는 것) */
  otherSchedules: number;
};

type Schedule = {
  time?: string | null;
  cron?: string | null;
  weekdays?: string[] | null;
  title?: string;
  body?: string;
  actions?: { id: string; label: string; record?: { collection: string; data?: object } | null }[];
};

function schedulesOf(config: AgentConfig): { stepIndex: number; schedules: Schedule[] }[] {
  return (config.steps ?? [])
    .map((step, stepIndex) => ({ step, stepIndex }))
    .filter(({ step }) => step.block === 'recurring_reminder')
    .map(({ step, stepIndex }) => ({
      stepIndex,
      schedules: ((step.config?.schedules as Schedule[] | undefined) ?? []).filter(Boolean),
    }));
}

/** 설정에서 루틴 규칙을 찾는다. 없으면 null(루틴 화면 대신 고급 화면을 쓴다). */
export function findRoutine(config: AgentConfig | null | undefined): Routine | null {
  if (!config) return null;
  for (const { stepIndex, schedules } of schedulesOf(config)) {
    for (const [scheduleIndex, schedule] of schedules.entries()) {
      const button = schedule.actions?.find((a) => a.record?.collection);
      if (!schedule.time || !button?.record) continue;
      return {
        stepIndex,
        scheduleIndex,
        time: schedule.time,
        weekdays: (schedule.weekdays as Weekday[] | null | undefined) ?? null,
        title: schedule.title ?? config.name,
        body: schedule.body ?? '',
        action: {
          id: button.id,
          label: button.label,
          collection: button.record.collection,
          data: (button.record.data ?? {}) as Record<string, unknown>,
        },
        otherSchedules: schedules.length - 1,
      };
    }
  }
  return null;
}

/** 루틴 규칙의 한 값을 바꾼 새 설정(원본은 그대로). 저장은 수정안 → 확인 흐름으로 한다. */
export function withRoutineChange(
  config: AgentConfig,
  routine: Routine,
  change: { time?: string; weekdays?: Weekday[] | null },
): AgentConfig {
  const steps = (config.steps ?? []).map((step, i) => {
    if (i !== routine.stepIndex) return step;
    const schedules = [...((step.config?.schedules as Schedule[] | undefined) ?? [])];
    const current = schedules[routine.scheduleIndex] ?? {};
    const next: Schedule = { ...current };
    if (change.time !== undefined) next.time = change.time;
    if (change.weekdays !== undefined) {
      if (change.weekdays === null || change.weekdays.length === 7) delete next.weekdays;
      else next.weekdays = WEEKDAYS.filter((d) => change.weekdays?.includes(d));
    }
    schedules[routine.scheduleIndex] = next;
    return { ...step, config: { ...step.config, schedules } };
  });
  return { ...config, steps };
}

/** "아침"(5–11시) · "낮"(11–17시) · "저녁"(17–22시) · "밤" */
export function partOfDay(time: string): string {
  const hour = Number(time.slice(0, 2));
  if (hour >= 5 && hour < 11) return '아침';
  if (hour >= 11 && hour < 17) return '낮';
  if (hour >= 17 && hour < 22) return '저녁';
  return '밤';
}

/** 요일 묶음 말: 매일 · 평일 · 주말 · "월·수·금" */
export function repeatLabel(weekdays: readonly Weekday[] | null): string {
  if (!weekdays || weekdays.length === 0 || weekdays.length === 7) return '매일';
  const set = new Set(weekdays);
  const weekdaysOnly = ['mon', 'tue', 'wed', 'thu', 'fri'] as const;
  if (set.size === 5 && weekdaysOnly.every((d) => set.has(d))) return '평일';
  if (set.size === 2 && set.has('sat') && set.has('sun')) return '주말';
  return WEEKDAYS.filter((d) => set.has(d))
    .map((d) => WEEKDAY_KO[WEEKDAYS.indexOf(d)])
    .join('·');
}

/** 날짜 키(YYYY-MM-DD)의 요일(월=0). */
export function weekdayIndex(key: string): number {
  const [y, m, d] = key.split('-').map(Number) as [number, number, number];
  return (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
}

function isScheduled(key: string, weekdays: readonly Weekday[] | null): boolean {
  return !weekdays || weekdays.length === 0 || weekdays.includes(WEEKDAYS[weekdayIndex(key)]!);
}

/**
 * 연속 일수: 오늘(또는 오늘 아직 안 했으면 어제)부터 거꾸로, 챙겨야 하는 날마다 기록이 있었던 날 수.
 * 챙기지 않는 요일은 건너뛴다(끊기지 않는다). days는 기록이 있는 날짜 키 목록.
 */
export function streakDays(
  days: readonly string[],
  today: string,
  weekdays: readonly Weekday[] | null = null,
): number {
  const done = new Set(days);
  let cursor = done.has(today) ? today : addDays(today, -1);
  let count = 0;
  for (let guard = 0; guard < 400; guard += 1) {
    if (isScheduled(cursor, weekdays)) {
      if (!done.has(cursor)) break;
      count += 1;
    }
    cursor = addDays(cursor, -1);
  }
  return count;
}

/** 큰 제목 아래 보조 줄: "매일 아침 · 12일째" (연속이 없으면 일수 생략). */
export function routineSubtitle(routine: Routine, streak: number): string {
  const when = `${repeatLabel(routine.weekdays)} ${partOfDay(routine.time)}`;
  return streak > 0 ? `${when} · ${streak}일째` : when;
}

export type WeekCell = {
  key: string;
  /** 월·화… */
  label: string;
  state: 'done' | 'missed' | 'today' | 'future' | 'off';
};

/** 이번 주(월요일 시작) 7칸. 챙기지 않는 요일은 off. */
export function weekCells(
  days: readonly string[],
  today: string,
  weekdays: readonly Weekday[] | null = null,
): WeekCell[] {
  const done = new Set(days);
  const monday = addDays(today, -weekdayIndex(today));
  return WEEKDAY_KO.map((label, i) => {
    const key = addDays(monday, i);
    let state: WeekCell['state'];
    if (done.has(key)) state = 'done';
    else if (key > today) state = 'future';
    else if (!isScheduled(key, weekdays)) state = 'off';
    else state = key === today ? 'today' : 'missed';
    return { key, label, state };
  });
}

/** "먹었어요" → "오늘 먹었어요". 버튼 이름이 "~어요"가 아니면 "오늘 했어요". */
export function doneLabel(action: RoutineAction): string {
  return /(었|았|했)어요$/.test(action.label) ? `오늘 ${action.label}` : '오늘 했어요';
}

/** 알림 문구 미리보기(꼬리말). */
export function reminderPreview(routine: Routine): string {
  const text = routine.body ? `${routine.title} — ${routine.body}` : routine.title;
  return `${routine.time}에 “${text}” 알림이 오고, “${routine.action.label}”를 누르면 바로 기록돼요.`;
}

/** 확인 시트 한 줄: "08:00 → 07:30" */
export function changeLine(before: string, after: string): string {
  return `${before} → ${after}`;
}

/** 기록 목록에서 기록이 있는 날짜 키(Asia/Seoul) 목록. */
export function recordDays(records: readonly { occurred_at: string }[]): string[] {
  return [...new Set(records.map((r) => seoulDateKey(r.occurred_at)))].sort();
}

/** 요일 하나를 켜거나 끈 새 목록(월→일 순서). null(매일)은 7개 모두 켜진 것으로 본다. */
export function toggleWeekday(weekdays: readonly Weekday[] | null, day: Weekday): Weekday[] {
  const set = new Set<Weekday>(weekdays && weekdays.length ? weekdays : WEEKDAYS);
  if (set.has(day)) set.delete(day);
  else set.add(day);
  return WEEKDAYS.filter((d) => set.has(d));
}
