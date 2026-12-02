/**
 * record_reminder 알림의 버튼(완료/미루기) 처리.
 *
 * TODO(b1a): record_reminder 블록·알림 계획은 B1a가 만든다. 지금 가정한 계약:
 * - 계획 kind = 'record_reminder', 계획에 record_id(기록 id)가 있으면 sync.ts가 data.recordId로 넣는다.
 * - 버튼 id: 'done'(완료), 'snooze' 또는 'snooze_{분}'(미루기, 기본 30분).
 * - 서버: POST /notifications/actions에 action_id='done'이 오면 그 기록의 done_field를 true로 바꾸고
 *   남은 알림 계획에서 뺀다. 'snooze'는 서버가 기록만 하거나 무시해도 된다(폰이 다시 울린다).
 *
 * 처리
 * - 두 버튼 모두 서버에 보낸다. 오프라인이면 오프라인 큐에 넣는다(handleActionPress).
 * - 완료: 띄워진 알림을 닫고, 같은 기록의 남은 예약(미루기 포함)을 바로 취소한다.
 * - 미루기: 띄워진 알림을 닫고, 같은 내용·버튼으로 N분 뒤 로컬 알림을 예약한다(오프라인에서도 동작).
 *   미루기 알림은 data.source가 달라 알림 계획 동기화가 취소하지 않는다.
 */
import * as Notifications from 'expo-notifications';

import { channelForKind } from './channels';
import { handleActionPress } from './handleAction';

export const RECORD_REMINDER_KIND = 'record_reminder';
export const SNOOZE_SOURCE = 'dosirak-snooze';
export const DEFAULT_SNOOZE_MINUTES = 30;
const MAX_SNOOZE_MINUTES = 24 * 60;

export type RecordReminderIntent = { type: 'done' } | { type: 'snooze'; minutes: number };

const SNOOZE_RE = /^snooze(?:_(\d{1,4}))?$/;

function asRecord(data: unknown): Record<string, unknown> | null {
  return typeof data === 'object' && data !== null ? (data as Record<string, unknown>) : null;
}

export function isRecordReminderData(data: unknown): boolean {
  return asRecord(data)?.kind === RECORD_REMINDER_KIND;
}

/** record_reminder 알림의 버튼이면 무엇을 할지, 아니면 null(일반 버튼 처리). */
export function recordReminderIntent(data: unknown, actionId: string): RecordReminderIntent | null {
  if (!isRecordReminderData(data)) {
    return null;
  }
  if (actionId === 'done') {
    return { type: 'done' };
  }
  const match = SNOOZE_RE.exec(actionId);
  if (!match) {
    return null;
  }
  const minutes = match[1] ? Number(match[1]) : DEFAULT_SNOOZE_MINUTES;
  return { type: 'snooze', minutes: Math.min(Math.max(minutes, 1), MAX_SNOOZE_MINUTES) };
}

export interface ScheduledLike {
  id: string;
  data: unknown;
}

/** 완료한 기록과 관련된 예약 id: 같은 recordId의 알림, 이 계획의 미루기 알림. */
export function relatedScheduledIds(
  scheduled: readonly ScheduledLike[],
  planId: string,
  recordId: number | null,
): string[] {
  return scheduled
    .filter(({ data }) => {
      const value = asRecord(data);
      if (!value) {
        return false;
      }
      if (recordId !== null && value.recordId === recordId) {
        return true;
      }
      return value.source === SNOOZE_SOURCE && value.planId === planId;
    })
    .map((s) => s.id);
}

export interface NotificationContentLike {
  title?: string | null;
  body?: string | null;
  data?: unknown;
  categoryIdentifier?: string | null;
}

/** 미루기 알림 예약 내용(순수). 버튼·딥링크는 그대로, source만 바꾼다. */
export function snoozeRequest(
  planId: string,
  content: NotificationContentLike,
  now: Date,
  minutes: number,
): {
  identifier: string;
  fireAt: Date;
  content: NotificationContentLike & { data: Record<string, unknown> };
} {
  const fireAt = new Date(now.getTime() + minutes * 60 * 1000);
  return {
    identifier: `${planId}:snooze:${fireAt.getTime()}`,
    fireAt,
    content: {
      title: content.title ?? '',
      body: content.body ?? '',
      categoryIdentifier: content.categoryIdentifier ?? null,
      data: { ...(asRecord(content.data) ?? {}), source: SNOOZE_SOURCE, planId },
    },
  };
}

function recordIdOf(data: unknown): number | null {
  const value = asRecord(data)?.recordId;
  return typeof value === 'number' ? value : null;
}

export interface RecordReminderPress {
  planId: string;
  actionId: string;
  label: string;
  intent: RecordReminderIntent;
  notificationId: string;
  content: NotificationContentLike;
}

export async function handleRecordReminderAction(
  press: RecordReminderPress,
  now: Date = new Date(),
): Promise<void> {
  const { planId, actionId, label, intent, notificationId, content } = press;
  await Notifications.dismissNotificationAsync(notificationId).catch(() => undefined);

  if (intent.type === 'done') {
    const scheduled = await Notifications.getAllScheduledNotificationsAsync();
    const ids = relatedScheduledIds(
      scheduled.map((r) => ({ id: r.identifier, data: r.content.data })),
      planId,
      recordIdOf(content.data),
    );
    await Promise.all(ids.map((id) => Notifications.cancelScheduledNotificationAsync(id)));
  } else {
    const request = snoozeRequest(planId, content, now, intent.minutes);
    await Notifications.scheduleNotificationAsync({
      identifier: request.identifier,
      content: {
        title: request.content.title ?? '',
        body: request.content.body ?? '',
        sound: true,
        ...(request.content.categoryIdentifier
          ? { categoryIdentifier: request.content.categoryIdentifier }
          : {}),
        data: request.content.data,
      },
      trigger: {
        type: Notifications.SchedulableTriggerInputTypes.DATE,
        date: request.fireAt,
        channelId: channelForKind('reminder'),
      },
    });
  }
  // 서버 반영(오프라인이면 큐). 로컬 처리는 이미 끝났으므로 실패해도 사용자 동작은 유지된다.
  await handleActionPress(planId, actionId, label, now);
}
