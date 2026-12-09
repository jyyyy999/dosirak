import type { ReactNode } from 'react';
import { Text, View } from 'react-native';

import { useInsets } from '@/theme';

/**
 * 화면 맨 위 큰 제목(34 bold). 위 여백은 안전 영역 + 8.
 * belowHeader: 스택 헤더(뒤로 버튼) 아래에 놓일 때 — 헤더가 안전 영역을 이미 차지하므로 8만.
 */
export function LargeTitle({
  title,
  subtitle,
  right,
  belowHeader = false,
}: {
  title: string;
  belowHeader?: boolean;
  subtitle?: string;
  right?: ReactNode;
}) {
  const insets = useInsets();
  return (
    <View className="px-5 pb-4" style={{ paddingTop: belowHeader ? 8 : insets.top + 8 }}>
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
