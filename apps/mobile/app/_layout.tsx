import '../global.css';

import IconPlugConnectedX from '@tabler/icons-react-native/IconPlugConnectedX';
import { QueryClientProvider, useMutation, useQuery } from '@tanstack/react-query';
import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useState, type ReactNode } from 'react';
import { Alert, Text, View } from 'react-native';

import {
  ApiError,
  DeviceLostError,
  ensureDeviceToken,
  restoreDevice,
  startFresh,
  type DeviceLostReason,
} from '@/api/client';
import { deviceAuthKey, deviceLostKey, queryClient } from '@/api/queryClient';
import { GroupedScroll, InputRow, LargeTitle, ListRow, Section } from '@/components/ios';
import { Loading } from '@/components/ui';
import { useDeviceSync } from '@/features/device-sync';
import {
  forgetRegisteredPushToken,
  useNotificationSync,
  useNotificationTapRouting,
} from '@/notifications';
import { OfflineSync } from '@/offline/OfflineSync';
import { ShareIntentRoot } from '@/share/ShareIntent';
import { palette, useInsets } from '@/theme';

/** 다시 연결된 뒤: 모든 화면 데이터를 새 사용자 기준으로 다시 불러오고, 푸시 토큰도 다시 보낸다. */
function onReconnected(token: string): void {
  forgetRegisteredPushToken();
  queryClient.setQueryData(deviceLostKey, null);
  queryClient.setQueryData(deviceAuthKey, token);
  void queryClient.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'auth' });
}

/** 가운데 선 아이콘 + 제목(22 semibold) + 설명. 연결 끊김·시작하기 화면 위쪽. */
function CenterHeader({ title, description }: { title: string; description: string }) {
  const insets = useInsets();
  return (
    <View className="items-center px-8 pb-6" style={{ paddingTop: insets.top + 48 }}>
      <IconPlugConnectedX size={44} color={palette.secondary} strokeWidth={1.7} />
      <Text accessibilityRole="header" className="mt-4 text-figure font-semibold text-label">
        {title}
      </Text>
      <Text className="mt-2 text-center text-sub text-secondary">{description}</Text>
    </View>
  );
}

/**
 * 이 폰과 서버의 사용자 연결이 끊겼을 때. 새 사용자를 몰래 만들지 않고 고르게 한다.
 * - 다시 시도: 잠깐 폰 저장소를 못 읽은 경우
 * - 기기 코드로 다시 연결: 서버에서 발급한 코드로 이전 기록에 연결
 * - 새로 시작: 이전 기록과 따로 새로 시작(서버의 이전 기록은 남는다)
 */
function DeviceLost({ reason }: { reason: DeviceLostReason }) {
  const [code, setCode] = useState('');
  const restore = useMutation({
    mutationFn: () => restoreDevice(code),
    onSuccess: (token) => {
      setCode('');
      onReconnected(token);
    },
  });
  const fresh = useMutation({
    mutationFn: () => startFresh(),
    onSuccess: onReconnected,
    onError: (error) => {
      if (error instanceof ApiError && error.status === 403) {
        // 초대 코드가 필요한 서버: 초대 코드 화면으로.
        queryClient.setQueryData(deviceLostKey, null);
        queryClient.setQueryData(deviceAuthKey, null);
      }
    },
  });
  const retry = () => {
    queryClient.setQueryData(deviceLostKey, null);
    void queryClient.resetQueries({ queryKey: deviceAuthKey });
  };
  const confirmFresh = () =>
    Alert.alert(
      '새로 시작할까요?',
      '이 폰은 빈 상태로 시작해요. 이전 기록은 서버에 남아 있어서 나중에 기기 코드로 다시 연결할 수 있어요.',
      [
        { text: '취소', style: 'cancel' },
        { text: '새로 시작', style: 'destructive', onPress: () => fresh.mutate() },
      ],
    );
  const error = restore.error ?? fresh.error;
  return (
    <GroupedScroll>
      <CenterHeader
        title="연결이 끊겼어요"
        description={`${
          reason === 'missing'
            ? '이 폰에 저장된 연결 정보를 읽지 못했어요.'
            : '서버가 이 폰을 알아보지 못했어요.'
        } 만든 기록은 서버에 그대로 있어요.`}
      />
      <Section>
        <ListRow testID="device-retry" title="다시 시도" tone="accent" onPress={retry} />
      </Section>
      <Section
        header="기기 코드로 다시 연결"
        footer={
          error
            ? error instanceof ApiError
              ? error.message
              : '연결을 확인하고 다시 시도해 주세요.'
            : '서버에서 받은 기기 코드를 넣으면 이전 기록에 다시 연결해요.'
        }
      >
        <InputRow
          accessibilityLabel="기기 코드"
          autoCapitalize="none"
          autoCorrect={false}
          maxLength={256}
          onChangeText={setCode}
          placeholder="기기 코드"
          secureTextEntry
          value={code}
        />
        <ListRow
          testID="device-restore"
          title={restore.isPending ? '연결 중…' : '연결'}
          tone="accent"
          disabled={restore.isPending || !code.trim()}
          onPress={() => restore.mutate()}
        />
      </Section>
      <Section footer="새로 시작해도 이전 기록은 서버에 남아요. 나중에 기기 코드로 다시 연결할 수 있어요.">
        <ListRow
          testID="device-fresh"
          title="새로 시작"
          tone="danger"
          disabled={fresh.isPending}
          onPress={confirmFresh}
        />
      </Section>
    </GroupedScroll>
  );
}

function DeviceAuth({ children }: { children: ReactNode }) {
  const [inviteCode, setInviteCode] = useState('');
  const auth = useQuery<string | null>({
    queryKey: deviceAuthKey,
    queryFn: () => ensureDeviceToken(),
    retry: false,
    staleTime: Infinity,
  });
  const lost = useQuery<DeviceLostReason | null>({
    queryKey: deviceLostKey,
    queryFn: () => null,
    initialData: null,
    staleTime: Infinity,
  });
  const registration = useMutation({
    mutationFn: () => ensureDeviceToken(inviteCode.trim()),
    onSuccess: (token) => {
      setInviteCode('');
      queryClient.setQueryData(deviceAuthKey, token);
    },
  });
  const lostReason =
    lost.data ?? (auth.error instanceof DeviceLostError ? auth.error.reason : null);
  if (lostReason) return <DeviceLost reason={lostReason} />;
  if (auth.data) return children;
  if (auth.isPending) return <Loading />;

  const error = registration.error ?? auth.error;
  const inviteRequired = auth.data === null || (error instanceof ApiError && error.status === 403);
  const message = registration.error ?? (inviteRequired ? null : error);
  return (
    <GroupedScroll>
      <LargeTitle title="도시락 시작하기" />
      <Section
        footer={
          message
            ? message instanceof ApiError
              ? message.message
              : '연결을 확인하고 다시 시도해 주세요.'
            : inviteRequired
              ? '받은 초대 코드를 넣어 주세요.'
              : undefined
        }
      >
        <InputRow
          accessibilityLabel="초대 코드"
          autoCapitalize="none"
          autoCorrect={false}
          maxLength={256}
          onChangeText={setInviteCode}
          placeholder="초대 코드"
          secureTextEntry
          value={inviteCode}
        />
        <ListRow
          title={registration.isPending ? '연결 중…' : '시작하기'}
          tone="accent"
          bold
          disabled={registration.isPending || (inviteRequired && !inviteCode.trim())}
          onPress={() => registration.mutate()}
        />
      </Section>
    </GroupedScroll>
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
              headerStyle: { backgroundColor: palette.grouped },
              headerTintColor: palette.accent,
              headerTitleStyle: { color: palette.label, fontWeight: '600' },
              headerBackButtonDisplayMode: 'default',
              contentStyle: { backgroundColor: palette.grouped },
            }}
          >
            <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
            {/* 기록·설정 목록에서 들어가는 화면. 탭으로 두면(href: null) 숨긴 탭으로 가는 길이 첫 탭으로 돌아가 버려서 스택에 둔다. */}
            <Stack.Screen name="assignments" options={{ title: '', headerBackTitle: '기록' }} />
            <Stack.Screen name="timetable/index" options={{ title: '', headerBackTitle: '기록' }} />
            <Stack.Screen name="ledger/index" options={{ title: '', headerBackTitle: '기록' }} />
            <Stack.Screen
              name="agents/index"
              options={{ title: '', headerBackTitle: '설정' }}
            />
            <Stack.Screen name="lunchboxes" options={{ title: '', headerBackTitle: '설정' }} />
            <Stack.Screen name="agents/[id]/index" options={{ title: '' }} />
            <Stack.Screen name="briefing" options={{ title: '', headerBackTitle: '오늘' }} />
            <Stack.Screen name="routines/[id]" options={{ title: '', headerBackTitle: '기록' }} />
            <Stack.Screen
              name="agents/[id]/edit"
              options={{ title: '말로 바꾸기', presentation: 'modal' }}
            />
            <Stack.Screen
              name="ledger/add"
              options={{ title: '거래 추가', presentation: 'modal' }}
            />
            <Stack.Screen name="ledger/manual" options={{ title: '직접 입력' }} />
            <Stack.Screen
              name="ledger/paste"
              options={{ headerShown: false, presentation: 'modal' }}
            />
            <Stack.Screen
              name="ledger/pending"
              options={{ headerShown: false, presentation: 'modal' }}
            />
            <Stack.Screen name="ledger/report/index" options={{ title: '리포트' }} />
            <Stack.Screen name="ledger/report/[period]" options={{ title: '리포트' }} />
            <Stack.Screen
              name="timetable/course"
              options={{ title: '수업', presentation: 'modal' }}
            />
            <Stack.Screen
              name="timetable/assignment"
              options={({ route }) => ({
                title: '',
                headerBackTitle: '과제',
                // 저장된 과제는 상세로 밀어 넣고(뒤로 "과제"), 새 과제는 아래에서 올라오는 시트로.
                presentation: (route.params as { id?: string } | undefined)?.id ? 'card' : 'modal',
              })}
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
