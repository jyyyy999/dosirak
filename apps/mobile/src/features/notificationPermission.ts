/**
 * 알림 권한 상태(설정 화면 표시용). 요청·설정 안내는 W6 알림 모듈의 requestNotificationPermission을 쓴다.
 */
import * as Notifications from 'expo-notifications';
import { useCallback, useEffect, useState } from 'react';
import { AppState } from 'react-native';

import { decidePermissionAction, requestNotificationPermission } from '@/notifications';

export type PermissionState = 'granted' | 'ask' | 'open-settings' | 'unknown';

export const PERMISSION_LABEL: Record<PermissionState, string> = {
  granted: '허용됨',
  ask: '꺼짐',
  'open-settings': '거부됨',
  unknown: '확인 중',
};

async function readPermission(): Promise<PermissionState> {
  try {
    return decidePermissionAction(await Notifications.getPermissionsAsync());
  } catch {
    return 'unknown';
  }
}

export function useNotificationPermission() {
  const [state, setState] = useState<PermissionState>('unknown');

  const refresh = useCallback(() => readPermission().then(setState), []);

  useEffect(() => {
    void readPermission().then(setState);
    // 시스템 설정에서 바꾸고 돌아오면 다시 읽는다.
    const sub = AppState.addEventListener('change', (next) => {
      if (next === 'active') {
        void refresh();
      }
    });
    return () => sub.remove();
  }, [refresh]);

  const request = useCallback(async () => {
    try {
      await requestNotificationPermission();
    } finally {
      await refresh();
    }
  }, [refresh]);

  return { state, request, refresh };
}
