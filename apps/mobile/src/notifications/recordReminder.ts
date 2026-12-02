/**
 * record_reminder 알림의 버튼(완료/미루기) 처리. 계획 형식은 recordPlan.ts.
 *
 * - 두 버튼 모두 서버(POST /notifications/actions)에 보낸다. 오프라인이면 오프라인 큐에 넣는다.
 *   서버가 기록을 고치고(완료: until_field=true, 미루기: when_field + minutes) 남은 계획을 다시 만든다.
 * - 완료: 띄워진 알림을 닫고 같은 기록의 남은 예약을 바로 취소한다(오프라인이어도 더 울리지 않게).
 * - 미루기: 띄워진 알림을 닫는다. 바로 보냈으면 새 계획을 받아 오고, 큐에 들어갔으면 폰이 서버 기본값
 *   (10분) 뒤에 같은 알림을 대신 예약한다. 큐가 나중에 보내지면 sendAction.ts가 이 대신 예약을 지우고
 *   서버 계획으로 맞춘다.
 */
import * as Notifications from 'expo-notifications';

import { channelForKind } from './channels';
import { handleActionPress } from './handleAction';
import {
  cancelScheduledForRecord,
  parseRecordPlanId,
  SERVER_SNOOZE_MINUTES,
  SNOOZE_SOURCE,
  type RecordPlanRef,
} from './recordPlan';

export type RecordReminderIntent = { type: 'done' } | { type: 'snooze'; minutes: number };

/** record_reminder 알림의 완료·미루기 버튼이면 할 일, 아니면 null(일반 버튼 처리). */
export function recordReminderIntent(data: unknown, actionId: string): RecordReminderIntent | null {
  const planId =
    typeof data === 'object' && data !== null ? (data as { planId?: unknown }).planId : null;
  if (!parseRecordPlanId(planId)) {
    return null;
  }
  if (actionId === 'done') {
    return { type: 'done' };
  }
  return actionId === 'snooze' ? { type: 'snooze', minutes: SERVER_SNOOZE_MINUTES } : null;
}

export interface NotificationContentLike {
  title?: string | null;
  body?: string | null;
  data?: unknown;
  categoryIdentifier?: string | null;
}

/** 오프라인 미루기 예약 내용(순수). 버튼·딥링크는 그대로, source만 바꾼다. */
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
  const data =
    typeof content.data === 'object' && content.data !== null
      ? (content.data as Record<string, unknown>)
      : {};
  return {
    identifier: `snooze:${planId}`,
    fireAt,
    content: {
      title: content.title ?? '',
      body: content.body ?? '',
      categoryIdentifier: content.categoryIdentifier ?? null,
      data: { ...data, source: SNOOZE_SOURCE, planId },
    },
  };
}

async function scheduleLocalSnooze(
  planId: string,
  content: NotificationContentLike,
  now: Date,
  minutes: number,
): Promise<void> {
  const request = snoozeRequest(planId, content, now, minutes);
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
  const ref = parseRecordPlanId(planId) as RecordPlanRef;
  await Notifications.dismissNotificationAsync(notificationId).catch(() => undefined);
  if (intent.type === 'done') {
    await cancelScheduledForRecord(ref);
  }
  // 바로 보내지면 sendAction.ts가 서버의 새 계획을 받아 온다.
  const result = await handleActionPress(planId, actionId, label, now);
  if (result.status === 'queued' && intent.type === 'snooze') {
    await scheduleLocalSnooze(planId, content, now, intent.minutes);
  }
}
