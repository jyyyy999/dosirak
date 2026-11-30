/**
 * 로컬 알림 동기화(W6 담당).
 *
 * 서버 GET /notifications/plan의 계획(plan_id 기준)과 폰에 예약된 로컬 알림을 맞춘다.
 * 새 plan_id는 예약하고, 사라진 plan_id는 취소한다.
 */
export async function syncNotifications(): Promise<void> {
  // TODO(w6): expo-notifications로 계획과 예약 알림 동기화 구현
}
