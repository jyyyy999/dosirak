import type { Schemas } from '@/api/client';

type ServerPlanItem = Schemas['NotificationPlanItem'];

/**
 * 알림 종류. 서버 NotificationKind에는 아직 briefing이 없어서 브리핑은 'other'로 온다
 * (인터페이스 변경 요청 중). 'briefing'이 생겨도 그대로 동작하도록 함께 받는다.
 * 'reminder'는 에이전트(recurring_reminder)가 만든 반복 알림이다.
 */
export type PlanKind = ServerPlanItem['kind'] | 'briefing' | 'reminder';

/** 알림 버튼 한 개. record가 있으면 눌렀을 때 서버가 그 컬렉션에 기록을 저장한다. */
export interface PlanAction {
  id: string;
  label: string;
  record?: { collection: string; data: Record<string, unknown> } | null;
}

/**
 * 서버가 만든 알림 계획 한 건(GET /notifications/plan).
 * agent_id·actions는 반복 알림(kind=reminder)에만 있다. api/schema.d.ts를 다시 만들면
 * (`npm run gen:api`) 같은 모양이 되어 이 정의를 생성 타입으로 되돌릴 수 있다.
 */
export type PlanItem = Omit<ServerPlanItem, 'kind'> & {
  kind: PlanKind;
  agent_id?: number | null;
  actions?: PlanAction[] | null;
};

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
