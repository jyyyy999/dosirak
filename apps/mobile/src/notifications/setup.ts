import * as Notifications from 'expo-notifications';
import { AndroidImportance } from 'expo-notifications';
import { Platform } from 'react-native';

import { CHANNELS } from './channels';

let handlerConfigured = false;

/** 앱이 켜져 있을 때 도착한 알림도 배너로 보여준다. 여러 번 불러도 한 번만 설정한다. */
export function configureNotificationHandler(): void {
  if (handlerConfigured) {
    return;
  }
  handlerConfigured = true;
  Notifications.setNotificationHandler({
    handleNotification: () =>
      Promise.resolve({
        shouldShowBanner: true,
        shouldShowList: true,
        shouldPlaySound: true,
        shouldSetBadge: false,
      }),
  });
}

/** 안드로이드 채널(수업/과제/브리핑/리포트)을 만든다. 이미 있으면 갱신한다. iOS에서는 아무 일도 안 한다. */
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
          channel.importance === 'HIGH' ? AndroidImportance.HIGH : AndroidImportance.DEFAULT,
      }),
    ),
  );
}
