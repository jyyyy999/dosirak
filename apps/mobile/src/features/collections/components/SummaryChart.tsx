/** 요약 시계열 차트. 요약 항목마다 최근 구간 추이를 막대·라인 중 자동으로 골라 그린다. */
import { Text, useWindowDimensions, View } from 'react-native';
import { BarChart, LineChart } from 'react-native-gifted-charts';

import { colors } from '@/components/theme';
import { Card, CardTitle, Empty, ErrorView, Loading } from '@/components/ui';

import { buildChartSeries, type ChartSeries } from '../chart';
import { useSummarySeries } from '../queries';
import { formatShortValue, PERIOD_TAB_LABEL } from '../schema';
import type { CollectionSpec, SummaryPeriod } from '../types';

function SeriesChart({ series, spec }: { series: ChartSeries; spec: CollectionSpec }) {
  const { width } = useWindowDimensions();
  // 화면 여백(32) + 카드 패딩(40) + y축 라벨(40)
  const chartWidth = Math.max(200, width - 32 - 40 - 40);
  const field = series.field ? spec.fields.find((f) => f.key === series.field) : undefined;
  const format = (v: string) => formatShortValue(Number(v), series.agg, field);
  const n = series.points.length;
  const common = {
    width: chartWidth,
    height: 140,
    noOfSections: 3,
    yAxisThickness: 0,
    xAxisColor: colors.border,
    rulesColor: colors.border,
    yAxisTextStyle: { color: colors.muted, fontSize: 10 },
    xAxisLabelTextStyle: { color: colors.muted, fontSize: 10 },
    formatYLabel: format,
  };

  return (
    <View testID={`chart-${series.kind}`} className="mt-1">
      <Text className="mb-2 text-sm font-medium text-gray-700">{series.label}</Text>
      {series.kind === 'bar' ? (
        <BarChart
          {...common}
          data={series.points.map((p, i) => ({
            value: p.value,
            label: p.label,
            frontColor: i === n - 1 ? colors.primary : '#B3D4FC',
          }))}
          barWidth={Math.max(8, Math.min(28, chartWidth / n - 12))}
          spacing={Math.max(6, chartWidth / n - Math.min(28, chartWidth / n - 12))}
          initialSpacing={8}
          barBorderTopLeftRadius={6}
          barBorderTopRightRadius={6}
        />
      ) : (
        <LineChart
          {...common}
          data={series.points.map((p) => ({
            value: p.value,
            label: p.label,
            hideDataPoint: p.empty,
          }))}
          spacing={n > 1 ? (chartWidth - 16) / (n - 1) : chartWidth}
          initialSpacing={8}
          endSpacing={8}
          color={colors.primary}
          thickness={2}
          dataPointsColor={colors.primary}
          curved
        />
      )}
    </View>
  );
}

export function SummaryChart({
  collectionId,
  spec,
  period,
}: {
  collectionId: number;
  spec: CollectionSpec;
  period: SummaryPeriod;
}) {
  const { buckets, responses, isPending, error } = useSummarySeries(collectionId, period);
  const series = buildChartSeries(spec, period, buckets, responses);
  if (series.length === 0) return null;
  const allEmpty = !isPending && series.every((s) => s.points.every((p) => p.empty));

  return (
    <Card testID="summary-chart">
      <CardTitle title={`${PERIOD_TAB_LABEL[period]} 추이`} />
      {isPending ? (
        <Loading />
      ) : error ? (
        <ErrorView error={error} />
      ) : allEmpty ? (
        <Empty title="아직 그릴 기록이 없어요" />
      ) : (
        <View className="gap-5">
          {series.map((s) => (
            <SeriesChart key={s.key} series={s} spec={spec} />
          ))}
        </View>
      )}
    </Card>
  );
}
