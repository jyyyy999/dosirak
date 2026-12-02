import { useCallback, useEffect, useState } from 'react';
import { AppState, Linking } from 'react-native';

import { getDevicePermission, requestDevicePermission, type DevicePermission } from './device';
import type { DeviceTarget } from './types';

export type DevicePermissionState = DevicePermission | 'unknown';

export const DEVICE_PERMISSION_LABEL: Record<DevicePermissionState, string> = {
  granted: '허용됨',
  undetermined: '꺼짐',
  denied: '거부됨',
  unknown: '확인 중',
};

async function read(target: DeviceTarget): Promise<DevicePermissionState> {
  try {
    return await getDevicePermission(target);
  } catch {
    return 'unknown';
  }
}

/** 캘린더·미리알림 권한 상태. 거부된 상태에서 요청하면 시스템 설정을 연다. */
export function useDevicePermission(target: DeviceTarget) {
  const [state, setState] = useState<DevicePermissionState>('unknown');
  const refresh = useCallback(() => read(target).then(setState), [target]);

  useEffect(() => {
    void refresh();
    const sub = AppState.addEventListener('change', (next) => {
      if (next === 'active') {
        void refresh();
      }
    });
    return () => sub.remove();
  }, [refresh]);

  const request = useCallback(async (): Promise<DevicePermissionState> => {
    const current = await read(target);
    if (current === 'denied') {
      await Linking.openSettings();
      return current;
    }
    const next = await requestDevicePermission(target).catch(() => 'unknown' as const);
    setState(next);
    return next;
  }, [target]);

  return { state, request, refresh };
}
