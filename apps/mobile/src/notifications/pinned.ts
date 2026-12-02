/**
 * 안드로이드 고정 알림: pin=true 보기를 사용자가 지울 수 없는 알림(ongoing) 하나로 보여 준다.
 *
 * - 보기가 여러 개면 알림 하나로 합친다(pinnedContent.ts). 항목이 0개면 알림을 없앤다.
 * - 기록 변경·포그라운드 복귀·알림 수신 때 refreshPinnedNotification()으로 다시 그린다(hooks.ts).
 * - 소리·배너 없는 '고정 알림' 채널을 쓴다. 사용자는 시스템 설정에서 채널을 끌 수 있다.
 * - iOS는 지울 수 없는 알림을 지원하지 않는다. 같은 pin 보기를 B3의 Live Activity·위젯이 쓴다.
 */
import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';
import { useSyncExternalStore } from 'react';

import { PINNED_CHANNEL } from './channels';
import { buildPinnedContent, PINNED_SOURCE } from './pinnedContent';
import { loadPinnedViews } from './pinnedViews';

export const PINNED_NOTIFICATION_ID = 'dosirak.pinned';
export { PINNED_SOURCE };

export type PinnedResult =
  | { status: 'unsupported' }
  | { status: 'no-permission' }
  | { status: 'removed' }
  | { status: 'shown'; views: number; changed: boolean };

let lastHash: string | null = null;

async function isPresented(): Promise<boolean> {
  const presented = await Notifications.getPresentedNotificationsAsync();
  return presented.some((n) => n.request.identifier === PINNED_NOTIFICATION_ID);
}

async function remove(): Promise<void> {
  lastHash = null;
  await Notifications.dismissNotificationAsync(PINNED_NOTIFICATION_ID);
}

async function runRefresh(): Promise<PinnedResult> {
  if (Platform.OS !== 'android') {
    return { status: 'unsupported' };
  }
  const permission = await Notifications.getPermissionsAsync();
  if (!permission.granted) {
    return { status: 'no-permission' };
  }
  const views = await loadPinnedViews();
  const content = buildPinnedContent(views);
  if (!content) {
    await remove();
    return { status: 'removed' };
  }
  const shownViews = views.filter((v) => v.total > 0 || v.items.length > 0).length;
  if (content.hash === lastHash && (await isPresented())) {
    return { status: 'shown', views: shownViews, changed: false };
  }
  // 같은 identifier로 다시 띄우면 기존 알림을 바꾼다(쌓이지 않는다).
  await Notifications.scheduleNotificationAsync({
    identifier: PINNED_NOTIFICATION_ID,
    content: {
      title: content.title,
      body: content.body,
      sticky: true,
      autoDismiss: false,
      sound: false,
      priority: Notifications.AndroidNotificationPriority.LOW,
      data: { source: PINNED_SOURCE, deeplink: content.deeplink },
    },
    trigger: { channelId: PINNED_CHANNEL },
  });
  lastHash = content.hash;
  return { status: 'shown', views: shownViews, changed: true };
}

// --- 직렬화·상태 ---------------------------------------------------------------

let running: Promise<PinnedResult> | null = null;
let again = false;
let lastResult: PinnedResult | null = null;
const listeners = new Set<() => void>();

/** 고정 알림을 지금 상태로 다시 그린다. 실행 중에 또 불리면 끝난 뒤 한 번 더 한다. */
export function refreshPinnedNotification(): Promise<PinnedResult> {
  if (running) {
    again = true;
    return running;
  }
  running = runRefresh()
    .then((result) => {
      lastResult = result;
      listeners.forEach((l) => l());
      return result;
    })
    .finally(() => {
      running = null;
      if (again) {
        again = false;
        void refreshPinnedNotification().catch(() => undefined);
      }
    });
  return running;
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};
const getLast = () => lastResult;

/** 설정 화면용: 마지막 고정 알림 결과. */
export function usePinnedStatus(): PinnedResult | null {
  return useSyncExternalStore(subscribe, getLast, getLast);
}

/** 테스트용 초기화 */
export function resetPinnedForTest(): void {
  lastHash = null;
  running = null;
  again = false;
  lastResult = null;
}
