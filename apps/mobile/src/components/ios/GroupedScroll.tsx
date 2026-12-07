import type { ReactNode } from 'react';
import { RefreshControl, ScrollView } from 'react-native';

import { useTabBarInset } from '@/theme';

/**
 * 그룹 목록 화면의 스크롤 바탕(#F2F2F7). 좌우 여백은 Section이 맞추므로 여기서는 두지 않는다.
 * 탭 안이면 떠 있는 탭 바(+ bottomExtra: 그 위에 뜬 입력 알약 등)에 가리지 않게 아래 여백을 둔다.
 */
export function GroupedScroll({
  children,
  refreshing,
  onRefresh,
  bottomExtra = 0,
  testID,
}: {
  children: ReactNode;
  refreshing?: boolean;
  onRefresh?: () => void;
  bottomExtra?: number;
  testID?: string;
}) {
  const tabInset = useTabBarInset();
  return (
    <ScrollView
      testID={testID}
      className="flex-1 bg-grouped"
      contentContainerStyle={{ paddingBottom: tabInset + bottomExtra + 24 }}
      keyboardShouldPersistTaps="handled"
      refreshControl={
        onRefresh ? (
          <RefreshControl refreshing={refreshing ?? false} onRefresh={onRefresh} />
        ) : undefined
      }
    >
      {children}
    </ScrollView>
  );
}
