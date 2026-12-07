/**
 * 로컬 알림 동기화(W6 담당).
 *
 * 언제 무엇을 알릴지는 서버가 계산하고(GET /notifications/plan), 이 모듈은 그 계획대로
 * 폰의 로컬 알림을 예약·취소한다. 화면 연결은 W7:
 *
 * - app/_layout.tsx: `useNotificationSync()`, `useNotificationTapRouting()` 호출
 * - 설정·온보딩 화면: `requestNotificationPermission()`으로 알림 켜기
 *
 * 에이전트의 반복 알림(kind=reminder)은 같은 계획에 실려 온다. 계획의 actions는 알림 버튼으로
 * 등록되고(categories.ts), 누르면 POST /notifications/actions로 기록한다(handleAction.ts).
 * 본문을 탭하면 deeplink 화면으로 이동한다.
 *
 * B1b
 * - record_reminder 알림(계획 id `record:{cid}:{rid}:…`)의 완료/미루기(recordReminder.ts): 서버에
 *   POST /notifications/actions로 보내고(오프라인 큐) 서버가 다시 만든 계획을 받아 온다. 완료는 남은 예약을
 *   바로 취소하고, 오프라인 미루기는 폰이 10분 뒤에 대신 울린다.
 * - 안드로이드 고정 알림(pinned.ts): 컬렉션 보기 중 pin=true인 것을 지울 수 없는 알림 하나로 합쳐
 *   보여 준다. 항목이 0개면 없앤다. 기록 변경·포그라운드·알림 수신 때 갱신한다.
 * - iOS는 지울 수 없는 알림이 없다. 잠금화면 Live Activity·위젯은 B3에서 같은 pin 보기
 *   (pinnedViews.ts의 loadPinnedViews)를 그대로 쓴다.
 */
export { categoriesForPlan, categoryIdForActions, decideResponse } from './actions';
export type { ActionButton, ResponseDecision } from './actions';
export { deeplinkToHref, hrefFromNotificationData } from './deeplink';
export { channelForKind, CHANNELS, REPORT_CHANNEL } from './channels';
export type { ChannelId } from './channels';
export { diffPlan } from './diff';
export { handleActionPress } from './handleAction';
export { useNotificationSync, useNotificationTapRouting } from './hooks';
export { decidePermissionAction } from './permission';
export { forgetRegisteredPushToken, registerPushToken } from './pushToken';
export { hasNotificationPermission, requestNotificationPermission } from './requestPermission';
export { configureNotificationHandler, ensureNotificationChannels } from './setup';
export { sendNotificationAction } from './sendAction';
export type { ActionResult } from './sendAction';
export { syncNotifications } from './sync';
export { buildPinnedContent, PINNED_SOURCE } from './pinnedContent';
export type { PinnedContent, PinnedViewData } from './pinnedContent';
export { loadPinnedViews, pinnedViewsOf } from './pinnedViews';
export type { CollectionViewSpec } from './pinnedViews';
export { refreshPinnedNotification, usePinnedStatus } from './pinned';
export type { PinnedResult } from './pinned';
export { recordReminderIntent, handleRecordReminderAction } from './recordReminder';
export { parseRecordPlanId } from './recordPlan';
export type { RecordReminderIntent } from './recordReminder';
export { subscribeDataChanges } from './dataChanges';
export type { SyncResult } from './sync';
export type { PlanAction, PlanDiff, PlanItem, PlanKind, ScheduledEntry } from './types';
