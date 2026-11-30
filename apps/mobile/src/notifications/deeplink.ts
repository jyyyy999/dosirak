const APP_SCHEME = 'dosirak://';

/**
 * 알림의 deeplink("dosirak://timetable?course=3")를 expo-router 경로("/timetable?course=3")로 바꾼다.
 * 우리 앱 스킴이나 앱 내부 경로("/...")가 아니면 null(다른 앱·외부 URL로 보내지 않는다).
 */
export function deeplinkToHref(deeplink: unknown): string | null {
  if (typeof deeplink !== 'string') {
    return null;
  }
  const value = deeplink.trim();
  let path: string;
  if (value.toLowerCase().startsWith(APP_SCHEME)) {
    path = value.slice(APP_SCHEME.length).replace(/^\/+/, '');
  } else if (value.startsWith('/') && !value.startsWith('//')) {
    path = value.slice(1);
  } else {
    return null;
  }
  return `/${path}`;
}

/** 알림 응답(탭)의 data에서 이동할 경로를 꺼낸다. */
export function hrefFromNotificationData(data: unknown): string | null {
  if (typeof data !== 'object' || data === null) {
    return null;
  }
  return deeplinkToHref((data as { deeplink?: unknown }).deeplink);
}
