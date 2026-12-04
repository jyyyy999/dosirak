import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { Pressable, Text } from 'react-native';
import { apiFetch } from '@/api/client';
import type { Box } from './catalog';
export { errorMessage as message } from '../api';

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
  icon,
}: {
  label: string;
  /** 문구 앞에 둘 앱 아이콘 */
  icon?: ReactNode;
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
      className="flex-row items-center gap-2 p-3"
    >
      {icon}
      <Text className={disabled ? 'text-gray-400' : 'font-semibold text-blue-700'}>{label}</Text>
    </Pressable>
  );
}
