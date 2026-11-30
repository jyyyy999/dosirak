import * as Notifications from 'expo-notifications';
import { Alert, Linking } from 'react-native';

import { decidePermissionAction } from './permission';

export async function hasNotificationPermission(): Promise<boolean> {
  const status = await Notifications.getPermissionsAsync();
  return status.granted;
}

function offerSettings(): void {
  Alert.alert('알림이 꺼져 있어요', '수업·과제 알림을 받으려면 설정에서 알림을 켜 주세요.', [
    { text: '나중에', style: 'cancel' },
    { text: '설정 열기', onPress: () => void Linking.openSettings() },
  ]);
}

/**
 * 알림 권한을 확인하고 필요하면 요청한다. 허용됐으면 true.
 * 이미 거절해서 다시 물을 수 없으면 설정 앱으로 가는 안내창을 띄운다.
 * 앱 시작마다 부르지 말고, 사용자가 알림을 켜려는 순간(온보딩, 설정 화면)에 부른다.
 */
export async function requestNotificationPermission(): Promise<boolean> {
  const current = await Notifications.getPermissionsAsync();
  const action = decidePermissionAction(current);
  if (action === 'granted') {
    return true;
  }
  if (action === 'ask') {
    const result = await Notifications.requestPermissionsAsync();
    if (result.granted) {
      return true;
    }
    // iOS는 한 번 거절하면 다시 못 묻는다. 방금 거절했으면 바로 설정 안내를 한다.
    if (!result.canAskAgain) {
      offerSettings();
    }
    return false;
  }
  offerSettings();
  return false;
}
