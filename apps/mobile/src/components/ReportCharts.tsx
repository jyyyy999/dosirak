import { Text, useWindowDimensions, View } from 'react-native';
import { LineChart, PieChart } from 'react-native-gifted-charts';

import type { CategoryAmount, DailyAmount } from '@/features/types';
import { formatWon } from '@/lib/format';
import { donutSlices, linePoints } from '@/lib/reportView';

import { colors } from './theme';
import { Card, CardTitle, Empty } from './ui';

export function CategoryDonut({ data, total }: { data: CategoryAmount[]; total: number }) {
  const slices = donutSlices(data);
  return (
    <Card testID="category-donut">
      <CardTitle title="카테고리별" />
      {slices.length === 0 ? (
        <Empty title="지출이 없어요" />
      ) : (
        <>
          <View className="items-center py-2">
            <PieChart
              data={slices.map((s) => ({ value: s.value, color: s.color }))}
              donut
              radius={90}
              innerRadius={60}
              centerLabelComponent={() => (
                <View className="items-center">
                  <Text className="text-xs text-gray-500">합계</Text>
                  <Text className="text-sm font-bold text-gray-900">{formatWon(total)}</Text>
                </View>
              )}
            />
          </View>
          <View className="mt-3 gap-2">
            {slices.map((s) => (
              <View key={s.category} className="flex-row items-center">
                <View className="mr-2 h-3 w-3 rounded-full" style={{ backgroundColor: s.color }} />
                <Text className="flex-1 text-sm text-gray-700">
                  {s.category} <Text className="text-gray-400">{s.percent}%</Text>
                </Text>
                <Text className="text-sm font-medium text-gray-900">{formatWon(s.value)}</Text>
              </View>
            ))}
          </View>
        </>
      )}
    </Card>
  );
}

export function DailyLine({ data }: { data: DailyAmount[] }) {
  const { width } = useWindowDimensions();
  const points = linePoints(data);
  const chartWidth = Math.max(200, width - 32 - 40 - 40);
  return (
    <Card testID="daily-line">
      <CardTitle title="일별 지출" />
      {points.every((p) => p.value === 0) ? (
        <Empty title="지출이 없어요" />
      ) : (
        <LineChart
          data={points}
          width={chartWidth}
          height={160}
          spacing={points.length > 1 ? chartWidth / (points.length - 1) : chartWidth}
          initialSpacing={8}
          endSpacing={8}
          color={colors.primary}
          thickness={2}
          areaChart
          startFillColor={colors.primary}
          endFillColor={colors.white}
          startOpacity={0.2}
          endOpacity={0}
          hideDataPoints={points.length > 10}
          dataPointsColor={colors.primary}
          yAxisThickness={0}
          xAxisColor={colors.border}
          rulesColor={colors.border}
          yAxisTextStyle={{ color: colors.muted, fontSize: 10 }}
          xAxisLabelTextStyle={{ color: colors.muted, fontSize: 10 }}
          formatYLabel={(v) => (Number(v) >= 10000 ? `${Math.round(Number(v) / 10000)}만` : v)}
          noOfSections={3}
          curved
        />
      )}
    </Card>
  );
}

/** AI 코멘트 카드. 코멘트가 없으면(null·빈 값) 아무것도 그리지 않는다. */
export function CommentCard({ comment }: { comment: string | null | undefined }) {
  if (!comment?.trim()) {
    return null;
  }
  return (
    <Card testID="ai-comment">
      <Text className="mb-2 text-sm font-semibold text-blue-500">✨ AI 코멘트</Text>
      <Text className="text-base leading-6 text-gray-800">{comment}</Text>
    </Card>
  );
}
