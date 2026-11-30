import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';

import { apiFetch, type Schemas } from '@/api/client';

import { channelForKind } from './channels';
import { ANDROID_SCHEDULE_LIMIT, diffPlan, IOS_SCHEDULE_LIMIT } from './diff';
import { ensureNotificationChannels } from './setup';
import type { PlanItem, ScheduledEntry } from './types';

/** 예약한 알림에 붙이는 표식. 이 표식이 있는 것만 우리가 만든 알림으로 보고 취소한다. */
export const MANAGED_SOURCE = 'dosirak-plan';
/** 계획을 얼마나 먼 미래까지 받아올지(서버 days_ahead 상한과 같다). */
const FETCH_DAYS_AHEAD = 30;
const DAY_MS = 24 * 60 * 60 * 1000;

export type SyncResult =
  | { status: 'no-permission' }
  | { status: 'synced'; added: number; cancelled: number; failed: number };

function scheduleLimit(): number {
  return Platform.OS === 'ios' ? IOS_SCHEDULE_LIMIT : ANDROID_SCHEDULE_LIMIT;
}

export async function fetchPlan(now: Date): Promise<PlanItem[]> {
  const query = new URLSearchParams({
    from: now.toISOString(),
    to: new Date(now.getTime() + FETCH_DAYS_AHEAD * DAY_MS).toISOString(),
  });
  const plan = await apiFetch<Schemas['NotificationPlanOut']>(`/notifications/plan?${query}`);
  return plan.items;
}

async function listScheduled(): Promise<ScheduledEntry[]> {
  const requests = await Notifications.getAllScheduledNotificationsAsync();
  return requests.map((request) => ({
    id: request.identifier,
    managed: request.content.data?.source === MANAGED_SOURCE,
  }));
}

async function schedule(item: PlanItem): Promise<void> {
  await Notifications.scheduleNotificationAsync({
    identifier: item.plan_id,
    content: {
      title: item.title,
      body: item.body,
      sound: true,
      data: {
        source: MANAGED_SOURCE,
        planId: item.plan_id,
        kind: item.kind,
        deeplink: item.deeplink,
      },
    },
    trigger: {
      type: Notifications.SchedulableTriggerInputTypes.DATE,
      date: new Date(item.fire_at),
      channelId: channelForKind(item.kind),
    },
  });
}

async function runSync(): Promise<SyncResult> {
  const permission = await Notifications.getPermissionsAsync();
  if (!permission.granted) {
    return { status: 'no-permission' };
  }
  await ensureNotificationChannels();

  const now = new Date();
  const [plan, scheduled] = await Promise.all([fetchPlan(now), listScheduled()]);
  const { toAdd, toCancel } = diffPlan({ plan, scheduled, now, limit: scheduleLimit() });

  // 제한을 넘지 않도록 취소를 먼저 한다.
  await Promise.all(toCancel.map((id) => Notifications.cancelScheduledNotificationAsync(id)));
  const results = await Promise.allSettled(toAdd.map(schedule));
  return {
    status: 'synced',
    added: results.filter((r) => r.status === 'fulfilled').length,
    cancelled: toCancel.length,
    failed: results.filter((r) => r.status === 'rejected').length,
  };
}

let running: Promise<SyncResult> | null = null;
let queued: Promise<SyncResult> | null = null;

/**
 * 서버의 알림 계획(GET /notifications/plan)에 맞춰 폰의 로컬 알림을 추가·취소한다.
 * plan_id가 같은 알림은 건드리지 않는다. 권한이 없으면 아무것도 하지 않고 'no-permission'을 돌려준다.
 *
 * 동시에 여러 번 불려도(앱 시작 직후 포그라운드 복귀 등) 한 번에 하나씩만 돌고,
 * 실행 중에 들어온 요청은 끝난 뒤 한 번만 더 실행한다.
 */
export function syncNotifications(): Promise<SyncResult> {
  if (running === null) {
    running = runSync().finally(() => {
      running = null;
    });
    return running;
  }
  queued ??= running
    .catch(() => undefined)
    .then(() => {
      queued = null;
      return syncNotifications();
    });
  return queued;
}
