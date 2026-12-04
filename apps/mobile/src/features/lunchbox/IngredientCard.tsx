import { useState, type ReactNode } from 'react';
import { Pressable, Text, View } from 'react-native';
import { Card } from '@/components/ui';
import { CategoryIcon } from './FriendlyControls';

/** 조립 화면과 말로 만들기 미리보기가 함께 쓰는 재료 카드. */
export function IngredientCard({
  iconKey,
  category,
  displayName,
  summary,
  errors = [],
}: {
  iconKey?: string;
  category?: string;
  displayName?: string;
  summary: string;
  errors?: string[];
}) {
  const [showSummary, setShowSummary] = useState(false);
  return (
    <Card>
      <View className="mb-2 flex-row items-center gap-2">
        <CategoryIcon category={category} iconKey={iconKey} />
        <Text className="text-lg font-bold">{displayName}</Text>
      </View>
      <Text
        className="text-base leading-6 text-gray-700"
        numberOfLines={showSummary ? undefined : 2}
      >
        {summary}
      </Text>
      {Array.from(summary).length > 55 && (
        <Text
          accessibilityRole="button"
          accessibilityState={{ expanded: showSummary }}
          className="text-sm text-blue-700"
          onPress={(event) => {
            event.stopPropagation();
            setShowSummary(!showSummary);
          }}
        >
          {showSummary ? '요약 접기' : '요약 전체 보기'}
        </Text>
      )}
      {errors.map((e, i) => (
        <Text key={i} style={{ color: 'red' }}>
          {e}
        </Text>
      ))}
    </Card>
  );
}

export function IngredientGroup({ card, children }: { card: ReactNode; children: ReactNode }) {
  const [expanded, setExpanded] = useState(false);
  return (
    <View>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded }}
        onPress={() => setExpanded(!expanded)}
      >
        {card}
        <Text className="text-sm text-blue-700">{expanded ? '재료 접기' : '재료 3개 펼치기'}</Text>
      </Pressable>
      {expanded && <View className="pl-4">{children}</View>}
    </View>
  );
}
