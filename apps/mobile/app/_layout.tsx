import '../global.css';

import { QueryClientProvider, useQuery } from '@tanstack/react-query';
import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { ensureDeviceToken } from '@/api/client';
import { queryClient } from '@/api/queryClient';

function DeviceAuth() {
  // 첫 실행 시 익명 토큰을 발급받아 SecureStore에 저장한다.
  useQuery({ queryKey: ['auth', 'device'], queryFn: ensureDeviceToken, staleTime: Infinity });
  return null;
}

export default function RootLayout() {
  return (
    <QueryClientProvider client={queryClient}>
      <DeviceAuth />
      <Stack screenOptions={{ headerShown: false }}>
        <Stack.Screen name="(tabs)" />
      </Stack>
      <StatusBar style="auto" />
    </QueryClientProvider>
  );
}
