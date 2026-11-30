import { Pressable, Text, View } from 'react-native';

import type { Transaction } from '@/features/types';
import { formatTime, formatWon } from '@/lib/format';
import { categoryEmoji } from '@/lib/ledger';

import { IconCircle } from './ui';

const SOURCE_LABEL: Record<Transaction['source'], string> = {
  sms: '문자',
  csv: '명세서',
  receipt: '영수증',
  manual: '직접 입력',
};

export function TransactionItem({
  item,
  onPressCategory,
}: {
  item: Transaction;
  onPressCategory: () => void;
}) {
  return (
    <View className="flex-row items-center px-5 py-3">
      <Pressable
        testID={`category-${item.id}`}
        accessibilityLabel={`카테고리 ${item.category ?? '미분류'} 바꾸기`}
        onPress={onPressCategory}
        className="mr-3"
      >
        <IconCircle emoji={categoryEmoji(item.category)} />
      </Pressable>
      <View className="flex-1">
        <Text className="text-base font-medium text-gray-900" numberOfLines={1}>
          {item.merchant}
        </Text>
        <Text className="mt-0.5 text-sm text-gray-500">
          {formatTime(item.occurred_at)} · {item.category ?? '미분류'} · {SOURCE_LABEL[item.source]}
        </Text>
      </View>
      <Text
        className={`text-base font-semibold ${item.amount < 0 ? 'text-blue-500' : 'text-gray-900'}`}
      >
        {item.amount < 0 ? `+${formatWon(-item.amount)}` : `-${formatWon(item.amount)}`}
      </Text>
    </View>
  );
}
