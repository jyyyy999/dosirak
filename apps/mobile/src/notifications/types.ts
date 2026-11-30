import type { Schemas } from '@/api/client';

/** 서버가 만든 알림 계획 한 건(GET /notifications/plan). */
export type PlanItem = Schemas['NotificationPlanItem'];

/**
 * 알림 종류. 서버 NotificationKind에는 아직 briefing이 없어서 브리핑은 'other'로 온다
 * (인터페이스 변경 요청 중). 'briefing'이 생겨도 그대로 동작하도록 함께 받는다.
 */
export type PlanKind = PlanItem['kind'] | 'briefing';

/** 폰에 예약돼 있는 로컬 알림 중 동기화에 필요한 부분. */
export interface ScheduledEntry {
  id: string;
  /** 이 모듈이 예약한 알림인지. 아니면 취소하지 않고, 개수 제한 계산에만 센다. */
  managed: boolean;
}

export interface PlanDiff {
  /** 새로 예약할 항목(가까운 순). */
  toAdd: PlanItem[];
  /** 취소할 예약 id. */
  toCancel: string[];
}
