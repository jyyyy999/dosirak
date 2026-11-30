/**
 * 다른 앱의 "공유하기"로 들어온 텍스트(결제 문자)를 결제 문자 붙여넣기 화면으로 연다.
 *
 * - Android: expo-share-intent가 text/* 공유를 받는다(개발 빌드 필요, Expo Go에서는 꺼짐).
 * - iOS: 공유 확장은 쓰지 않고, 단축어 자동화가 dosirak://ledger/paste?text=... 를 연다
 *   (Expo Router 딥링크라 별도 처리 없음). 안내: app/settings/shortcuts.tsx
 */
import Constants, { ExecutionEnvironment } from 'expo-constants';
import { useRouter } from 'expo-router';
import { ShareIntentProvider, useShareIntentContext } from 'expo-share-intent';
import { useEffect, type ReactNode } from 'react';
import { Platform } from 'react-native';

export const shareIntentDisabled =
  Platform.OS !== 'android' || Constants.executionEnvironment === ExecutionEnvironment.StoreClient;

/** 공유 텍스트에서 결제 문자로 쓸 부분만 남긴다(앞뒤 공백, 3줄 이상 빈 줄 정리). */
export function normalizeSharedText(text: string | null | undefined): string {
  return (text ?? '')
    .replace(/\r\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

function ShareIntentRedirect() {
  const router = useRouter();
  const { hasShareIntent, shareIntent, resetShareIntent } = useShareIntentContext();

  useEffect(() => {
    if (!hasShareIntent) {
      return;
    }
    const text = normalizeSharedText(shareIntent.text);
    resetShareIntent();
    if (text) {
      router.push({ pathname: '/ledger/paste', params: { text } });
    }
  }, [hasShareIntent, shareIntent.text, resetShareIntent, router]);

  return null;
}

export function ShareIntentRoot({ children }: { children: ReactNode }) {
  return (
    <ShareIntentProvider options={{ disabled: shareIntentDisabled, resetOnBackground: true }}>
      {children}
      {shareIntentDisabled ? null : <ShareIntentRedirect />}
    </ShareIntentProvider>
  );
}
