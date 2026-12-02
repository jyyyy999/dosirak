import { type Href, useRouter } from 'expo-router';
import * as Notifications from 'expo-notifications';
import { useEffect } from 'react';
import { AppState } from 'react-native';

import { decideResponse } from './actions';
import { handleActionPress } from './handleAction';
import { registerPushToken } from './pushToken';
import { configureNotificationHandler, ensureNotificationChannels } from './setup';
import { refreshRecordNotifications } from './refreshRecords';

async function syncAndRegister(): Promise<void> {
  try {
    refreshRecordNotifications();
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
 * 알림 응답을 처리한다(앱이 꺼져 있다가 알림으로 열린 경우 포함).
 * - 본문을 탭하면 알림의 deeplink 화면으로 이동한다.
 * - 알림 버튼을 누르면 서버에 알린다(오프라인이면 오프라인 큐). 화면은 옮기지 않는다.
 * 내비게이터가 마운트된 컴포넌트(루트 레이아웃)에서 한 번 부른다.
 */
export function useNotificationTapRouting(): void {
  const router = useRouter();
  const response = Notifications.useLastNotificationResponse();

  useEffect(() => {
    if (!response) {
      return;
    }
    const decision = decideResponse({
      isDefaultAction: response.actionIdentifier === Notifications.DEFAULT_ACTION_IDENTIFIER,
      actionIdentifier: response.actionIdentifier,
      data: response.notification.request.content.data,
    });
    if (decision.type === 'navigate') {
      router.push(decision.href as Href);
    } else if (decision.type === 'action') {
      handleActionPress(decision.planId, decision.actionId, decision.label).catch(
        (error: unknown) => {
          console.warn('알림 버튼 처리에 실패했습니다.', error);
        },
      );
    }
    Notifications.clearLastNotificationResponse();
  }, [response, router]);
}
