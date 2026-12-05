import '../global.css';

import { QueryClientProvider, useMutation, useQuery } from '@tanstack/react-query';
import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useState, type ReactNode } from 'react';
import { Text, TextInput, View } from 'react-native';

import { ApiError, ensureDeviceToken } from '@/api/client';
import { deviceAuthKey, queryClient } from '@/api/queryClient';
import { colors } from '@/components/theme';
import { Button, Card, Header, Loading, Screen } from '@/components/ui';
import { useDeviceSync } from '@/features/device-sync';
import { useNotificationSync, useNotificationTapRouting } from '@/notifications';
import { OfflineSync } from '@/offline/OfflineSync';
import { ShareIntentRoot } from '@/share/ShareIntent';

function DeviceAuth({ children }: { children: ReactNode }) {
  const [inviteCode, setInviteCode] = useState('');
  const auth = useQuery<string | null>({
    queryKey: deviceAuthKey,
    queryFn: () => ensureDeviceToken(),
    retry: false,
    staleTime: Infinity,
  });
  const registration = useMutation({
    mutationFn: () => ensureDeviceToken(inviteCode.trim()),
    onSuccess: (token) => {
      setInviteCode('');
      queryClient.setQueryData(deviceAuthKey, token);
    },
  });
  if (auth.data) return children;
  if (auth.isPending) return <Loading />;

  const error = registration.error ?? auth.error;
  const inviteRequired = auth.data === null || (error instanceof ApiError && error.status === 403);
  const message = registration.error ?? (inviteRequired ? null : error);
  return (
    <Screen>
      <Header title="도시락 시작하기" />
      <Card>
        <View className="gap-3">
          <TextInput
            accessibilityLabel="초대 코드"
            autoCapitalize="none"
            autoCorrect={false}
            className="rounded-xl border border-gray-200 px-4 py-3 text-gray-900"
            maxLength={256}
            onChangeText={setInviteCode}
            placeholder="초대 코드"
            secureTextEntry
            value={inviteCode}
          />
          {message ? (
            <Text accessibilityLiveRegion="polite" className="text-red-600">
              {message instanceof ApiError
                ? message.message
                : '연결을 확인하고 다시 시도해 주세요.'}
            </Text>
          ) : null}
          <Button
            label={registration.isPending ? '연결 중…' : '시작하기'}
            disabled={registration.isPending || (inviteRequired && !inviteCode.trim())}
            onPress={() => registration.mutate()}
          />
        </View>
      </Card>
    </Screen>
  );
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
    <QueryClientProvider client={queryClient}>
      <StatusBar style="dark" />
      <DeviceAuth>
        <ShareIntentRoot>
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
            <Stack.Screen
              name="ledger/add"
              options={{ title: '거래 추가', presentation: 'modal' }}
            />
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
            <Stack.Screen
              name="school-import/index"
              options={{ title: '학교에서 과제 가져오기' }}
            />
            <Stack.Screen name="school-import/[id]" options={{ title: '' }} />
          </Stack>
        </ShareIntentRoot>
      </DeviceAuth>
    </QueryClientProvider>
  );
}
