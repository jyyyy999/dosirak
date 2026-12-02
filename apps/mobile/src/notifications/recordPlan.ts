/**
 * record_reminder(B1a, backend/app/blocks/reminder/record_reminder.py) 알림 계획 식별.
 *
 * 계획 id: `record:{collection_id}:{record_id}:{규칙 digest}:{내용 version}:{시각}`.
 * 한 기록의 알림은 모두 `record:{cid}:{rid}:`로 시작한다. kind는 일반 반복 알림과 같은 'reminder'다.
 * 버튼은 'done'(완료 → until_field=true)과 'snooze'(미루기 → when_field를 버튼 minutes만큼 뒤로)이고,
 * 서버가 POST /notifications/actions를 받으면 그 기록의 남은 계획을 다시 만든다.
 */
import * as Notifications from 'expo-notifications';

/** 미루기 버튼의 서버 기본값(record_reminder Button.minutes). 계획에는 분이 실려 오지 않는다. */
export const SERVER_SNOOZE_MINUTES = 10;
/** 오프라인일 때 폰이 대신 예약한 미루기 알림. 알림 계획 동기화가 지우지 않는다. */
export const SNOOZE_SOURCE = 'dosirak-snooze';

const RECORD_PLAN_RE = /^record:(\d+):(\d+):/;

export interface RecordPlanRef {
  collectionId: number;
  recordId: number;
  /** 같은 기록의 모든 알림 계획 id가 공유하는 접두어. */
  prefix: string;
}

export function parseRecordPlanId(planId: unknown): RecordPlanRef | null {
  if (typeof planId !== 'string') {
    return null;
  }
  const match = RECORD_PLAN_RE.exec(planId);
  if (!match) {
    return null;
  }
  return { collectionId: Number(match[1]), recordId: Number(match[2]), prefix: match[0] };
}

export interface ScheduledLike {
  id: string;
  data: unknown;
}

/**
 * 같은 기록의 예약 id. 서버 계획 알림은 identifier가 plan_id라 접두어로 찾고,
 * 폰이 만든 미루기 알림은 data.planId로 찾는다.
 */
export function scheduledForRecord(
  scheduled: readonly ScheduledLike[],
  ref: RecordPlanRef,
  options: { snoozesOnly?: boolean } = {},
): string[] {
  return scheduled
    .filter(({ id, data }) => {
      const value =
        typeof data === 'object' && data !== null ? (data as Record<string, unknown>) : {};
      const isSnooze =
        value.source === SNOOZE_SOURCE && parseRecordPlanId(value.planId)?.prefix === ref.prefix;
      if (options.snoozesOnly) {
        return isSnooze;
      }
      return isSnooze || id.startsWith(ref.prefix);
    })
    .map((s) => s.id);
}

/** 같은 기록의 예약 알림을 취소한다(snoozesOnly면 폰이 만든 미루기 알림만). */
export async function cancelScheduledForRecord(
  ref: RecordPlanRef,
  options: { snoozesOnly?: boolean } = {},
): Promise<void> {
  const scheduled = await Notifications.getAllScheduledNotificationsAsync();
  const ids = scheduledForRecord(
    scheduled.map((r) => ({ id: r.identifier, data: r.content.data })),
    ref,
    options,
  );
  await Promise.all(ids.map((id) => Notifications.cancelScheduledNotificationAsync(id)));
}
