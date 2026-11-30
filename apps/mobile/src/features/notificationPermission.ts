/**
 * 알림 권한 상태(설정 화면 표시용).
 * TODO(w8): W6 알림 모듈(src/notifications)이 권한 헬퍼를 내보내면 그것으로 바꾼다.
 */
import * as Notifications from 'expo-notifications';
import { useCallback, useEffect, useState } from 'react';
import { AppState, Linking } from 'react-native';

export type PermissionState = 'granted' | 'denied' | 'undetermined' | 'unknown';

export const PERMISSION_LABEL: Record<PermissionState, string> = {
  granted: '허용됨',
  denied: '거부됨',
  undetermined: '아직 묻지 않음',
  unknown: '확인 중',
};

async function readPermission(): Promise<PermissionState> {
  try {
    const result = await Notifications.getPermissionsAsync();
    if (result.granted) {
      return 'granted';
    }
    return result.status === 'denied' ? 'denied' : 'undetermined';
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
    if (state === 'denied') {
      await Linking.openSettings();
      return;
    }
    try {
      await Notifications.requestPermissionsAsync();
    } finally {
      await refresh();
    }
  }, [state, refresh]);

  return { state, request, refresh };
}
