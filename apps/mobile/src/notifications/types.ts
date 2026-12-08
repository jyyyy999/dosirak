import type { Schemas } from '@/api/client';

export type PlanItem = Schemas['NotificationPlanItem'];
export type PlanKind = PlanItem['kind'];
export type PlanAction = Schemas['NotificationAction'];

/** 폰에 예약돼 있는 로컬 알림 중 동기화에 필요한 부분. */
export interface ScheduledEntry {
  id: string;
  /** 이 모듈이 예약한 알림인지. 아니면 취소하지 않고, 개수 제한 계산에만 센다. */
  managed: boolean;
  /** 예약한 시각(ms). 예약할 때 data.fireAt에 남긴 값이 있을 때만. */
  fireAt?: number;
}

export interface PlanDiff {
  /** 새로 예약할 항목(가까운 순). */
  toAdd: PlanItem[];
  /** 취소할 예약 id. */
  toCancel: string[];
}
