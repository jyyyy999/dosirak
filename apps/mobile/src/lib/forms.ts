/** 입력 폼 검증. 화면과 분리해 테스트한다. */
import type { AssignmentCreate, CourseCreate, TransactionCreate } from '@/features/types';

import { parseWonInput, seoulToIso } from './format';

export type FormResult<T> = { ok: true; value: T } | { ok: false; errors: Record<string, string> };

/** schedule_plan 블록이 수업 알림을 최대 3시간 전까지만 만든다(backend/app/blocks/schedule/config.py). */
export const MAX_CLASS_NOTIFY_MIN = 180;

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const CLOCK_RE = /^([01]?\d|2[0-3]):[0-5]\d$/;

function validDate(key: string): boolean {
  if (!DATE_RE.test(key)) {
    return false;
  }
  const [y, m, d] = key.split('-').map(Number) as [number, number, number];
  const t = new Date(Date.UTC(y, m - 1, d));
  return t.getUTCMonth() === m - 1 && t.getUTCDate() === d;
}

function normalizeClock(clock: string): string {
  const [h, m] = clock.split(':') as [string, string];
  return `${h.padStart(2, '0')}:${m}`;
}

export type ManualTransactionForm = {
  amount: string;
  merchant: string;
  date: string; // YYYY-MM-DD (Asia/Seoul)
  time: string; // HH:MM
  category: string | null;
  paymentMethod: string;
  memo: string;
  refund: boolean;
};

export function validateManualTransaction(
  form: ManualTransactionForm,
): FormResult<TransactionCreate> {
  const errors: Record<string, string> = {};
  const amount = parseWonInput(form.amount);
  if (amount === null || amount === 0) {
    errors.amount = '금액을 입력해 주세요';
  }
  if (!form.merchant.trim()) {
    errors.merchant = '어디서 썼는지 입력해 주세요';
  }
  if (!validDate(form.date)) {
    errors.date = '날짜를 YYYY-MM-DD로 입력해 주세요';
  }
  if (!CLOCK_RE.test(form.time)) {
    errors.time = '시간을 HH:MM으로 입력해 주세요';
  }
  if (Object.keys(errors).length > 0 || amount === null) {
    return { ok: false, errors };
  }
  const abs = Math.abs(amount);
  return {
    ok: true,
    value: {
      occurred_at: seoulToIso(form.date, normalizeClock(form.time)),
      amount: form.refund ? -abs : abs,
      merchant: form.merchant.trim(),
      category: form.category,
      payment_method: form.paymentMethod.trim() || null,
      memo: form.memo.trim() || null,
    },
  };
}

export type CourseForm = {
  name: string;
  weekday: number;
  start: string; // HH:MM
  end: string;
  room: string;
  notifyBeforeMin: string;
};

export function validateCourse(form: CourseForm): FormResult<CourseCreate> {
  const errors: Record<string, string> = {};
  if (!form.name.trim()) {
    errors.name = '과목 이름을 입력해 주세요';
  }
  if (!CLOCK_RE.test(form.start)) {
    errors.start = 'HH:MM으로 입력해 주세요';
  }
  if (!CLOCK_RE.test(form.end)) {
    errors.end = 'HH:MM으로 입력해 주세요';
  }
  if (!errors.start && !errors.end && normalizeClock(form.end) <= normalizeClock(form.start)) {
    errors.end = '끝나는 시간이 시작보다 늦어야 해요';
  }
  const notify = Number.parseInt(form.notifyBeforeMin || '0', 10);
  if (Number.isNaN(notify) || notify < 0 || notify > MAX_CLASS_NOTIFY_MIN) {
    errors.notifyBeforeMin = `수업 알림은 0~${MAX_CLASS_NOTIFY_MIN}분 전까지 설정할 수 있어요`;
  }
  if (form.weekday < 0 || form.weekday > 6) {
    errors.weekday = '요일을 골라 주세요';
  }
  if (Object.keys(errors).length > 0) {
    return { ok: false, errors };
  }
  return {
    ok: true,
    value: {
      name: form.name.trim(),
      weekday: form.weekday,
      start_time: `${normalizeClock(form.start)}:00`,
      end_time: `${normalizeClock(form.end)}:00`,
      room: form.room.trim() || null,
      notify_before_min: notify,
    },
  };
}

export type AssignmentForm = {
  title: string;
  courseId: number | null;
  dueDate: string;
  dueTime: string;
};

export function validateAssignment(form: AssignmentForm): FormResult<AssignmentCreate> {
  const errors: Record<string, string> = {};
  if (!form.title.trim()) {
    errors.title = '과제 이름을 입력해 주세요';
  }
  if (!validDate(form.dueDate)) {
    errors.dueDate = '날짜를 YYYY-MM-DD로 입력해 주세요';
  }
  if (!CLOCK_RE.test(form.dueTime)) {
    errors.dueTime = 'HH:MM으로 입력해 주세요';
  }
  if (Object.keys(errors).length > 0) {
    return { ok: false, errors };
  }
  return {
    ok: true,
    value: {
      title: form.title.trim(),
      course_id: form.courseId,
      due_at: seoulToIso(form.dueDate, normalizeClock(form.dueTime)),
      done: false,
    },
  };
}
