import type { ReactNode } from 'react';
import { Text, View } from 'react-native';

import { useInsets } from '@/theme';

/** 화면 맨 위 큰 제목(34 bold). 위 여백은 안전 영역 + 8. */
export function LargeTitle({
  title,
  subtitle,
  right,
}: {
  title: string;
  subtitle?: string;
  right?: ReactNode;
}) {
  const insets = useInsets();
  return (
    <View className="px-5 pb-4" style={{ paddingTop: insets.top + 8 }}>
      <View className="flex-row items-end justify-between">
        <Text accessibilityRole="header" className="flex-1 text-large-title font-bold text-label">
          {title}
        </Text>
        {right}
      </View>
      {subtitle ? <Text className="mt-0.5 text-sub text-secondary">{subtitle}</Text> : null}
    </View>
  );
}
