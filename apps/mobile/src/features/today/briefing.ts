/** 아침 브리핑 화면 표시 규칙(순수 함수). 섹션은 서버(GET /today/briefing)가 만든다. */
import { formatTime } from '@/lib/format';

import type { BriefingCheck, BriefingSections } from './api';
import { dateTitle } from './view';

/** 90 → "1시간 30분", 60 → "1시간", 40 → "40분" */
export function durationText(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (!hours) return `${rest}분`;
  return rest ? `${hours}시간 ${rest}분` : `${hours}시간`;
}

/** 첫 일정 보조 줄: "통학 1시간이면 08:00엔 나가요". 통학 시간이 없으면 null. */
export function leaveLine(first: BriefingSections['first_event']): string | null {
  if (!first?.leave_at || !first.commute_min) return null;
  return `통학 ${durationText(first.commute_min)}이면 ${formatTime(first.leave_at)}엔 나가요`;
}

/** 큰 제목 아래: "12월 7일 월요일 · 08:12" */
export function briefingSubtitle(date: string, now: Date): string {
  return `${dateTitle(date)} · ${formatTime(now)}`;
}

/** 챙길 것 체크 원으로 쓸 동작: 했으면 완료 취소, 아니면 완료(또는 기록 버튼). */
export function checkActionOf(item: BriefingCheck): string | null {
  const actions = item.actions ?? [];
  if (item.done) return actions.find((a) => a.id === 'undo')?.id ?? null;
  return actions.find((a) => a.id !== 'snooze' && a.id !== 'undo')?.id ?? null;
}

/** 보여줄 섹션이 하나라도 있는지. */
export function hasSections(sections: BriefingSections | undefined): boolean {
  if (!sections) return false;
  return !!(
    sections.first_event ||
    sections.due_today?.length ||
    sections.checklist?.length ||
    sections.yesterday ||
    sections.evening_question
  );
}

/** 조용한 시간 값 글: "22:00–07:00", 꺼져 있으면 "끔". */
export function quietLabel(quiet: { quiet_start?: string | null; quiet_end?: string | null }) {
  return quiet.quiet_start && quiet.quiet_end ? `${quiet.quiet_start}–${quiet.quiet_end}` : '끔';
}
