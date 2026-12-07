/** 가져오기 결과 미리보기와 서버 요청 변환. 순수 함수만 둔다. */
import type { AssignmentImportRequest } from '@/features/types';
import { formatDateKey, formatDateTime } from '@/lib/format';

import type { DetailField, DetailKind, ImportDetail, ImportItem } from './types';

export const FALLBACK_MESSAGE = '화면을 못 읽었어요. 일정 목록을 스크린샷으로 넣어주세요';

/** 서버에 저장할 마감 시각. 날짜만 있으면 그날 23:59로 본다. */
export function deadlineOf(item: ImportItem): string {
  return item.allDay ? `${item.dueAt.slice(0, 10)}T23:59:00+09:00` : item.dueAt;
}

/** 처음 체크 상태: 아직 안 낸, 마감이 지나지 않은 과제만. 학사 일정은 해제. */
export function isDefaultSelected(item: ImportItem, now: Date = new Date()): boolean {
  return (
    item.kind === 'assignment' &&
    item.status !== '제출' &&
    Date.parse(deadlineOf(item)) > now.getTime()
  );
}

export function defaultSelection(items: ImportItem[], now: Date = new Date()): Set<number> {
  const selected = new Set<number>();
  items.forEach((item, index) => {
    if (isDefaultSelected(item, now)) selected.add(index);
  });
  return selected;
}

/** "12월 6일 (일) 23:59", 날짜만이면 "12월 11일 (금)" */
export function formatDue(item: ImportItem): string {
  return item.allDay ? formatDateKey(item.dueAt.slice(0, 10)) : formatDateTime(item.dueAt);
}

/** source: 가져온 곳(어댑터 id, 예: 'syu-eclass') */
export function toImportRequest(items: ImportItem[], source?: string): AssignmentImportRequest {
  return {
    items: items.map((item) => {
      const row: AssignmentImportRequest['items'][number] = {
        title: item.title,
        course_name: item.courseName ?? null,
        section: item.section ?? null,
        due_at: deadlineOf(item),
        done: item.status === '제출',
      };
      if (source) row.source = source;
      const detail = item.detail;
      if (detail) {
        row.kind = detail.kind;
        if (detail.description) row.description = detail.description;
        if (detail.fields.length > 0) row.fields = detail.fields;
        if (detail.attachments.length > 0) row.attachments = detail.attachments;
        if (detail.submittedAt) row.submitted_at = detail.submittedAt;
      }
      return row;
    }),
  };
}

/** 저장 결과 안내 */
export function savedMessage(created: number, skipped: number, updated = 0): string {
  const parts = [created > 0 ? `${created}개를 넣었어요` : '새로 넣은 과제가 없어요'];
  if (skipped > 0) parts.push(`이미 있는 ${skipped}개는 건너뛰었어요`);
  if (updated > 0) parts.push(`그중 ${updated}개는 과제 내용을 채웠어요`);
  return parts.join('. ');
}

const KIND_LABEL: Record<DetailKind, string> = {
  report: '과제',
  project: '팀 프로젝트',
  exam: '시험',
};

export function detailKindLabel(kind: string | null | undefined): string | null {
  return kind && kind in KIND_LABEL ? KIND_LABEL[kind as DetailKind] : null;
}

/** 화면에 보여 줄 항목. 제목은 위에 이미 있으므로 뺀다. */
export function visibleFields(fields: DetailField[] | null | undefined): DetailField[] {
  return (fields ?? []).filter((f) => f.label !== '제목' && f.value);
}

/** 미리보기에서 펼쳤을 때 보여 줄 핵심 항목(배점·제출방식) */
export function keyFields(detail: ImportDetail): DetailField[] {
  const order = ['배점', '제출방식', '시험형태', '시험시간'];
  return order
    .map((label) => detail.fields.find((f) => f.label === label))
    .filter((f): f is DetailField => !!f)
    .slice(0, 2);
}
