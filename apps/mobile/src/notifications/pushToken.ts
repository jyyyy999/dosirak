import Constants from 'expo-constants';
import * as Device from 'expo-device';
import * as Notifications from 'expo-notifications';

import { apiFetch } from '@/api/client';

let registeredToken: string | null = null;

function easProjectId(): string | undefined {
  const extra = Constants.expoConfig?.extra as { eas?: { projectId?: string } } | undefined;
  return extra?.eas?.projectId ?? Constants.easConfig?.projectId;
}

/**
 * Expo 푸시 토큰을 발급받아 서버(PUT /auth/push-token)에 등록한다.
 * 알림 권한이 있고 실기기일 때만 동작하고, 아니면 null을 돌려준다(예외를 던지지 않는다).
 * 같은 토큰은 앱이 켜져 있는 동안 한 번만 보낸다.
 */
export async function registerPushToken(): Promise<string | null> {
  try {
    if (!Device.isDevice) {
      return null; // 에뮬레이터·시뮬레이터는 푸시 토큰을 받을 수 없다.
    }
    const permission = await Notifications.getPermissionsAsync();
    if (!permission.granted) {
      return null;
    }
    const projectId = easProjectId();
    const { data: token } = await Notifications.getExpoPushTokenAsync(
      projectId ? { projectId } : undefined,
    );
    if (token !== registeredToken) {
      await apiFetch('/auth/push-token', { method: 'PUT', json: { expo_push_token: token } });
      registeredToken = token;
    }
    return token;
  } catch (error) {
    // 토큰이 없어도 로컬 알림은 동작한다. 푸시(리포트·예산 알림)만 못 받는다.
    console.warn('푸시 토큰 등록에 실패했습니다.', error);
    return null;
  }
}

/** 다른 사용자로 다시 연결된 뒤에는 같은 푸시 토큰이라도 다시 보내야 한다. */
export function forgetRegisteredPushToken(): void {
  registeredToken = null;
}
