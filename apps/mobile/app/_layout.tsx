import '../global.css';

import { QueryClientProvider, useQuery } from '@tanstack/react-query';
import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { ensureDeviceToken } from '@/api/client';
import { queryClient } from '@/api/queryClient';
import { colors } from '@/components/theme';
import { useDeviceSync } from '@/features/device-sync';
import { useNotificationSync, useNotificationTapRouting } from '@/notifications';
import { OfflineSync } from '@/offline/OfflineSync';
import { ShareIntentRoot } from '@/share/ShareIntent';

function DeviceAuth() {
  // 첫 실행 시 익명 토큰을 발급받아 SecureStore에 저장한다.
  useQuery({ queryKey: ['auth', 'device'], queryFn: ensureDeviceToken, staleTime: Infinity });
  return null;
}

/** W6 알림 모듈: 앱 시작·복귀 때 로컬 알림을 서버 계획에 맞추고, 알림을 탭하면 해당 화면으로 간다. */
function NotificationBridge() {
  useNotificationSync();
  useNotificationTapRouting();
  // B1b: 기록을 폰 캘린더·미리알림으로 내보내는 매핑 동기화.
  useDeviceSync();
  return null;
}

export default function RootLayout() {
  return (
    <ShareIntentRoot>
      <QueryClientProvider client={queryClient}>
        <DeviceAuth />
        <OfflineSync />
        <NotificationBridge />
        <Stack
          screenOptions={{
            headerShadowVisible: false,
            headerStyle: { backgroundColor: colors.background },
            headerTintColor: colors.text,
            headerTitleStyle: { fontWeight: '700' },
            headerBackButtonDisplayMode: 'minimal',
            contentStyle: { backgroundColor: colors.background },
          }}
        >
          <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
          <Stack.Screen name="agents/[id]/index" options={{ title: '' }} />
          <Stack.Screen
            name="agents/[id]/edit"
            options={{ title: '말로 바꾸기', presentation: 'modal' }}
          />
          <Stack.Screen name="ledger/add" options={{ title: '거래 추가', presentation: 'modal' }} />
          <Stack.Screen name="ledger/manual" options={{ title: '직접 입력' }} />
          <Stack.Screen name="ledger/paste" options={{ title: '결제 문자 붙여넣기' }} />
          <Stack.Screen name="ledger/pending" options={{ title: '확인하고 저장하기' }} />
          <Stack.Screen name="ledger/report/index" options={{ title: '리포트' }} />
          <Stack.Screen name="ledger/report/[period]" options={{ title: '리포트' }} />
          <Stack.Screen
            name="timetable/course"
            options={{ title: '수업', presentation: 'modal' }}
          />
          <Stack.Screen
            name="timetable/assignment"
            options={{ title: '과제', presentation: 'modal' }}
          />
          <Stack.Screen name="settings/shortcuts" options={{ title: 'iOS 단축어 자동화' }} />
        </Stack>
        <StatusBar style="dark" />
      </QueryClientProvider>
    </ShareIntentRoot>
  );
}
