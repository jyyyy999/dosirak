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
export { registerPushToken } from './pushToken';
export { hasNotificationPermission, requestNotificationPermission } from './requestPermission';
export { configureNotificationHandler, ensureNotificationChannels } from './setup';
export { sendNotificationAction } from './sendAction';
export type { ActionResult } from './sendAction';
export { syncNotifications } from './sync';
export type { SyncResult } from './sync';
export type { PlanAction, PlanDiff, PlanItem, PlanKind, ScheduledEntry } from './types';
