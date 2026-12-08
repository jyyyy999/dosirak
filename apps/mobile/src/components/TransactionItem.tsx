import { Pressable, Text, View } from 'react-native';

import { ColorDot } from '@/components/ios';
import type { Transaction } from '@/features/types';
import { formatDateTime, formatWon } from '@/lib/format';
import { categoryColor } from '@/lib/ledger';
import { space } from '@/theme';

const SOURCE_LABEL: Record<Transaction['source'], string> = {
  sms: '문자',
  csv: '명세서',
  receipt: '영수증',
  manual: '직접 입력',
};

/**
 * 지출 한 줄: 왼쪽 분류 색 점(누르면 분류 바꾸기) · 가게 + "분류 · 시각 · 출처" · 오른쪽 금액.
 * 취소(음수)는 "+금액"으로 보여준다.
 */
export function TransactionItem({
  item,
  onPressCategory,
}: {
  item: Transaction;
  onPressCategory: () => void;
}) {
  return (
    <View className="flex-row items-center" style={{ minHeight: space.rowMin }}>
      <Pressable
        testID={`category-${item.id}`}
        accessibilityRole="button"
        accessibilityLabel={`카테고리 ${item.category ?? '미분류'} 바꾸기`}
        onPress={onPressCategory}
        hitSlop={10}
        className="items-center justify-center"
        style={{
          width: space.rowIconSize,
          marginLeft: space.rowLeftInset,
          marginRight: space.rowIconGap,
        }}
      >
        <ColorDot color={categoryColor(item.category)} />
      </Pressable>
      <View className="flex-1 py-3">
        <Text className="text-body text-label" numberOfLines={1}>
          {item.merchant}
        </Text>
        <Text className="mt-0.5 text-sub text-secondary" numberOfLines={1}>
          {item.category ?? '미분류'} · {formatDateTime(item.occurred_at)} ·{' '}
          {SOURCE_LABEL[item.source]}
        </Text>
      </View>
      <Text
        className={`text-body ${item.amount < 0 ? 'text-accent' : 'text-label'}`}
        style={{ fontVariant: ['tabular-nums'], paddingRight: space.rowInset, paddingLeft: 8 }}
      >
        {item.amount < 0 ? `+${formatWon(-item.amount)}` : formatWon(item.amount)}
      </Text>
    </View>
  );
}
