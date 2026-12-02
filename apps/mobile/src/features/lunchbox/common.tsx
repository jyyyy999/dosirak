import { useQuery } from '@tanstack/react-query';
import { Pressable, Text } from 'react-native';
import { ApiError, apiFetch } from '@/api/client';
import { errorMessage } from '../api';
import type { Box } from './catalog';

// TODO(c0a): 배포 전에는 누락된 경로와 이전 재료 메타데이터를 준비 중으로 표시한다.
export const message = (e: unknown) =>
  e instanceof ApiError && [404, 405, 501].includes(e.status) ? '준비 중' : errorMessage(e);
export function useBoxes() {
  return useQuery({
    queryKey: ['lunchboxes'],
    queryFn: () => apiFetch<Box[]>('/lunchboxes'),
    retry: false,
  });
}
export function Action({
  label,
  onPress,
  onLongPress,
  disabled,
}: {
  label: string;
  onPress: () => void;
  onLongPress?: () => void;
  disabled?: boolean;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      disabled={disabled}
      onPress={onPress}
      onLongPress={onLongPress}
      className="p-3"
    >
      <Text className={disabled ? 'text-gray-400' : 'font-semibold text-blue-700'}>{label}</Text>
    </Pressable>
  );
}
