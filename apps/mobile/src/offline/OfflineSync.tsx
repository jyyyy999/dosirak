import NetInfo from '@react-native-community/netinfo';
import { onlineManager, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { AppState } from 'react-native';

import * as api from '@/features/api';
import { addPendingBatch, batchFromRun } from '@/features/pendingStore';
import { sendNotificationAction } from '@/notifications/sendAction';

import { flushQueue, loadQueue, type QueuedOp } from './queue';

/** 큐 항목 하나를 실제 API로 보낸다. 실행 결과의 확인 대기 후보는 pending 저장소로 보낸다. */
export async function executeQueuedOp(op: QueuedOp): Promise<unknown> {
  switch (op.type) {
    case 'createTransaction':
      return api.createTransaction(op.body);
    case 'runAgent': {
      const run = await api.runAgent(op.agentId, op.input);
      const batch = batchFromRun(run);
      if (batch.candidates.length > 0 || batch.failures.length > 0) {
        addPendingBatch(batch);
      }
      return run;
    }
    case 'notificationAction':
      return sendNotificationAction(op.planId, op.actionId, op.actedAt);
  }
}

/**
 * 루트 레이아웃에 한 번 둔다. 온라인 복귀·앱 복귀 때 큐를 비우고 관련 쿼리를 갱신한다.
 * TanStack Query의 onlineManager도 NetInfo에 연결해 오프라인 동안 재요청을 멈춘다.
 */
export function OfflineSync() {
  const qc = useQueryClient();

  useEffect(() => {
    let wasOnline = true;
    const flush = async () => {
      const result = await flushQueue(executeQueuedOp);
      if (result.sent > 0 || result.dropped.length > 0) {
        void qc.invalidateQueries({ queryKey: ['transactions'] });
        void qc.invalidateQueries({ queryKey: ['reports'] });
        void qc.invalidateQueries({ queryKey: ['runs'] });
        void qc.invalidateQueries({ queryKey: ['collections'] });
      }
    };
    void loadQueue().then(flush);

    const unsubscribeNet = NetInfo.addEventListener((state) => {
      const online = state.isConnected !== false && state.isInternetReachable !== false;
      onlineManager.setOnline(online);
      if (online && !wasOnline) {
        void flush();
      }
      wasOnline = online;
    });
    const appState = AppState.addEventListener('change', (next) => {
      if (next === 'active') {
        void flush();
      }
    });
    return () => {
      unsubscribeNet();
      appState.remove();
    };
  }, [qc]);

  return null;
}
