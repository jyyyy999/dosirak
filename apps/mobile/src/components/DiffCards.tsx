import { Text, View } from 'react-native';

import { parseDiffSummary } from '@/lib/diffSummary';

/** 편집기 diff_summary를 변경 전/후 카드로 보여준다. */
export function DiffCards({ lines }: { lines: string[] }) {
  const cards = parseDiffSummary(lines);
  return (
    <View className="gap-3">
      {cards.map((card) => (
        <View key={card.key} testID="diff-card" className="rounded-3xl bg-white p-5">
          {card.before === null && card.after === null ? (
            <Text className="text-base text-gray-900">{card.text}</Text>
          ) : (
            <>
              <Text className="mb-3 text-sm font-semibold text-gray-500">{card.label}</Text>
              <View className="flex-row items-stretch gap-2">
                <View className="flex-1 rounded-2xl bg-gray-50 p-3">
                  <Text className="text-xs text-gray-400">변경 전</Text>
                  <Text className="mt-1 text-base text-gray-500 line-through">
                    {card.before ?? '없음'}
                  </Text>
                </View>
                <View className="justify-center">
                  <Text className="text-gray-300">→</Text>
                </View>
                <View className="flex-1 rounded-2xl bg-blue-50 p-3">
                  <Text className="text-xs text-blue-400">변경 후</Text>
                  <Text className="mt-1 text-base font-semibold text-blue-700">
                    {card.after ?? '없음'}
                  </Text>
                </View>
              </View>
            </>
          )}
        </View>
      ))}
    </View>
  );
}
