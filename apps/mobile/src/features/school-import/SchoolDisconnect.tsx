/**
 * "학교 연결 끊기": 보이지 않는 웹뷰로 학교 로그아웃 주소를 불러 학교 쪽 세션을 끝낸다.
 * Android는 incognito 웹뷰가 뜰 때 웹뷰 쿠키 전체를 지운다(react-native-webview 동작).
 * iOS는 로그아웃 응답이 학교 쿠키를 지우고, clearCache로 캐시·저장소를 비운다.
 * 쿠키 값은 읽지 않는다. Expo Go에서 쓸 수 있는 방법만 쓴다(쿠키 네이티브 모듈 없음).
 */
import { useEffect, useRef } from 'react';
import { Platform, View } from 'react-native';

import type { SchoolAdapter } from './types';
import { WebView, type WebViewRef } from './webview';

const GIVE_UP_MS = 10_000;

export function SchoolDisconnect({
  adapter,
  onDone,
}: {
  adapter: SchoolAdapter;
  onDone: () => void;
}) {
  const ref = useRef<WebViewRef>(null);
  const finished = useRef(false);
  const finish = useRef(() => {
    if (finished.current) return;
    finished.current = true;
    ref.current?.clearCache?.(true);
    onDone();
  });

  useEffect(() => {
    const timer = setTimeout(() => finish.current(), GIVE_UP_MS);
    return () => clearTimeout(timer);
  }, []);

  return (
    <View style={{ width: 0, height: 0, overflow: 'hidden' }} testID="school-disconnect">
      <WebView
        ref={ref}
        source={{ uri: adapter.logoutUrl ?? adapter.startUrl }}
        incognito={Platform.OS === 'android'}
        onLoadEnd={() => finish.current()}
        onError={() => finish.current()}
      />
    </View>
  );
}
