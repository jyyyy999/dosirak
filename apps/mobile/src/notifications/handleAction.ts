import { submitOrQueue, type SubmitResult } from '@/offline/queue';

import { sendNotificationAction, type ActionResult } from './sendAction';

/**
 * 알림 버튼을 눌렀을 때 서버에 보낸다. 오프라인이면 오프라인 큐에 넣어 두었다가 온라인이 되면
 * 큐가 보낸다(OfflineSync). 서버가 같은 버튼을 한 번만 기록하므로 재전송해도 안전하다.
 */
export function handleActionPress(
  planId: string,
  actionId: string,
  label: string,
  pressedAt: Date = new Date(),
): Promise<SubmitResult<ActionResult>> {
  const actedAt = pressedAt.toISOString();
  return submitOrQueue(
    { type: 'notificationAction', planId, actionId, actedAt },
    `알림 버튼: ${label}`,
    () => sendNotificationAction(planId, actionId, actedAt),
  );
}
