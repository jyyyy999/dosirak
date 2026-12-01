/** 상단 요약 카드: display.summaries를 기간(일·주·월)별로 보여준다. */
import { Text, View } from 'react-native';

import { Card, ErrorView, Loading, Segmented } from '@/components/ui';

import { useSummary } from '../queries';
import { formatSummaryValue, PERIOD_LABEL, PERIOD_TAB_LABEL, summaryPeriods } from '../schema';
import type { CollectionSpec, SummaryPeriod } from '../types';

export function SummaryCard({
  collectionId,
  spec,
  period,
  onPeriodChange,
  totalRecords,
}: {
  collectionId: number;
  spec: CollectionSpec;
  period: SummaryPeriod | null;
  onPeriodChange: (period: SummaryPeriod) => void;
  /** 요약이 없는 컬렉션은 전체 기록 수를 보여준다. */
  totalRecords?: number;
}) {
  const periods = summaryPeriods(spec);
  const summary = useSummary(collectionId, period, period !== null);

  if (period === null) {
    return (
      <Card testID="summary-card">
        <Text className="text-sm font-medium text-gray-500">전체 기록</Text>
        <Text className="mt-1 text-3xl font-bold text-gray-900">{totalRecords ?? 0}개</Text>
      </Card>
    );
  }

  const items = summary.data?.items ?? [];
  const [first, ...rest] = items;
  return (
    <Card testID="summary-card">
      {periods.length > 1 ? (
        <View className="mb-4">
          <Segmented<SummaryPeriod>
            value={period}
            onChange={onPeriodChange}
            options={periods.map((p) => ({ value: p, label: PERIOD_TAB_LABEL[p] }))}
          />
        </View>
      ) : null}
      {summary.isPending ? (
        <Loading />
      ) : summary.isError ? (
        <ErrorView error={summary.error} onRetry={() => void summary.refetch()} />
      ) : !first ? (
        <Text className="text-sm text-gray-500">{PERIOD_LABEL[period]} 요약이 없어요</Text>
      ) : (
        <View className="gap-4">
          <View testID="summary-primary">
            <Text className="text-sm font-medium text-gray-500">{first.label}</Text>
            <Text className="mt-1 text-3xl font-bold text-gray-900">
              {formatSummaryValue(first, spec)}
            </Text>
          </View>
          {rest.length ? (
            <View className="flex-row flex-wrap gap-y-3">
              {rest.map((item, i) => (
                <View key={`${item.label}-${i}`} className="w-1/2 pr-2">
                  <Text className="text-xs font-medium text-gray-500">{item.label}</Text>
                  <Text className="mt-0.5 text-lg font-bold text-gray-900">
                    {formatSummaryValue(item, spec)}
                  </Text>
                </View>
              ))}
            </View>
          ) : null}
        </View>
      )}
    </Card>
  );
}
