import { apiFetch } from '@/api/client';
import { queryClient } from '@/api/queryClient';

import { cancelScheduledForRecord, parseRecordPlanId } from './recordPlan';
import { syncNotifications } from './sync';

/**
 * record_reminder 버튼이 서버에 반영되면 서버가 그 기록의 계획을 다시 만든다.
 * 오프라인 때 폰이 대신 예약한 미루기 알림을 지우고 새 계획을 받아 온다(큐 전송 결과를 기다리지 않는다).
 */
function refreshRecordPlan(planId: string): void {
  const ref = parseRecordPlanId(planId);
  if (!ref) {
    return;
  }
  void cancelScheduledForRecord(ref, { snoozesOnly: true })
    .then(() => syncNotifications())
    .catch((error: unknown) => {
      console.warn('알림 계획을 다시 맞추지 못했습니다.', error);
    });
}

/** POST /notifications/actions 응답. duplicate면 이미 기록된 버튼이다(다시 눌러도 기록은 하나). */
export interface ActionResult {
  plan_id: string;
  action_id: string;
  status: 'recorded' | 'duplicate' | 'noop';
  record_id?: number | null;
}

/**
 * 알림 버튼을 서버에 알린다. 서버가 버튼의 기록을 컬렉션에 저장하고, 같은 (알림, 버튼)은 한 번만 저장한다.
 * actedAt은 버튼을 누른 시각이다. 오프라인 큐로 늦게 도착해도 기록 시각이 맞는다.
 */
export async function sendNotificationAction(
  planId: string,
  actionId: string,
  actedAt: string,
): Promise<ActionResult> {
  const result = await apiFetch<ActionResult>('/notifications/actions', {
    method: 'POST',
    json: { plan_id: planId, action_id: actionId, acted_at: actedAt },
  });
  if (result.status === 'recorded') {
    void queryClient.invalidateQueries({ queryKey: ['collections'] });
  }
  refreshRecordPlan(planId);
  return result;
}
