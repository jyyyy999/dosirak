import { type Href, useRouter } from 'expo-router';
import * as Notifications from 'expo-notifications';
import { useEffect } from 'react';
import { AppState } from 'react-native';

import { hrefFromNotificationData } from './deeplink';
import { registerPushToken } from './pushToken';
import { configureNotificationHandler, ensureNotificationChannels } from './setup';
import { syncNotifications } from './sync';

async function syncAndRegister(): Promise<void> {
  try {
    await syncNotifications();
    await registerPushToken();
  } catch (error) {
    // 서버에 닿지 않는 등의 실패는 다음 포그라운드 복귀 때 다시 맞춘다.
    console.warn('알림 동기화에 실패했습니다.', error);
  }
}

/**
 * 앱 시작과 포그라운드 복귀 때 로컬 알림을 서버 계획에 맞추고 푸시 토큰을 등록한다.
 * 루트 레이아웃(app/_layout.tsx)에서 한 번 부른다. 권한 요청은 하지 않는다(requestNotificationPermission).
 */
export function useNotificationSync(): void {
  useEffect(() => {
    configureNotificationHandler();
    void ensureNotificationChannels().catch((error: unknown) => {
      console.warn('알림 채널 생성에 실패했습니다.', error);
    });
    void syncAndRegister();
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'active') {
        void syncAndRegister();
      }
    });
    return () => subscription.remove();
  }, []);
}

/**
 * 알림을 탭하면 알림의 deeplink 화면으로 이동한다(앱이 꺼져 있다가 알림으로 열린 경우 포함).
 * 내비게이터가 마운트된 컴포넌트(루트 레이아웃)에서 한 번 부른다.
 */
export function useNotificationTapRouting(): void {
  const router = useRouter();
  const response = Notifications.useLastNotificationResponse();

  useEffect(() => {
    if (!response) {
      return;
    }
    if (response.actionIdentifier === Notifications.DEFAULT_ACTION_IDENTIFIER) {
      const href = hrefFromNotificationData(response.notification.request.content.data);
      if (href) {
        router.push(href as Href);
      }
    }
    Notifications.clearLastNotificationResponse();
  }, [response, router]);
}
