import * as Notifications from 'expo-notifications';
import { AndroidImportance } from 'expo-notifications';
import { Platform } from 'react-native';

import { CHANNELS } from './channels';
import { PINNED_SOURCE } from './pinnedContent';

let handlerConfigured = false;

/** 앱이 켜져 있을 때 도착한 알림도 배너로 보여준다. 여러 번 불러도 한 번만 설정한다. */
export function configureNotificationHandler(): void {
  if (handlerConfigured) {
    return;
  }
  handlerConfigured = true;
  Notifications.setNotificationHandler({
    handleNotification: (notification) => {
      // 고정 알림은 다시 그릴 때마다 배너·소리가 나지 않게 목록에만 둔다.
      const pinned = notification.request.content.data?.source === PINNED_SOURCE;
      return Promise.resolve({
        shouldShowBanner: !pinned,
        shouldShowList: true,
        shouldPlaySound: !pinned,
        shouldSetBadge: false,
      });
    },
  });
}

/** 안드로이드 채널(수업/과제/브리핑/반복 알림/리포트/고정 알림)을 만든다. 이미 있으면 갱신한다. iOS에서는 아무 일도 안 한다. */
export async function ensureNotificationChannels(): Promise<void> {
  if (Platform.OS !== 'android') {
    return;
  }
  await Promise.all(
    CHANNELS.map((channel) =>
      Notifications.setNotificationChannelAsync(channel.id, {
        name: channel.name,
        description: channel.description,
        importance:
          channel.importance === 'HIGH'
            ? AndroidImportance.HIGH
            : channel.importance === 'LOW'
              ? AndroidImportance.LOW
              : AndroidImportance.DEFAULT,
      }),
    ),
  );
}
