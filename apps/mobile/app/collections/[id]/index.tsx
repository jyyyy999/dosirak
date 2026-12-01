import { Stack, useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { Text, View } from 'react-native';

import { Banner, Button, ErrorView, Loading, Screen } from '@/components/ui';
import { QuickInput } from '@/features/collections/components/QuickInput';
import { RecordList } from '@/features/collections/components/RecordList';
import { SummaryCard } from '@/features/collections/components/SummaryCard';
import { SummaryChart } from '@/features/collections/components/SummaryChart';
import { acceptsText } from '@/features/collections/pending';
import { useCollection, useRecords } from '@/features/collections/queries';
import { defaultPeriod, summaryPeriods } from '@/features/collections/schema';
import type { SummaryPeriod } from '@/features/collections/types';
import { useAgent } from '@/features/queries';

/** 컬렉션 화면: 요약 카드 → 추이 차트 → 빠른 입력 → 날짜별 기록. 모두 스키마로 그린다. */
export default function CollectionScreen() {
  const router = useRouter();
  const { id: rawId } = useLocalSearchParams<{ id: string }>();
  const id = Number(rawId);
  const collection = useCollection(id);
  const agentId = collection.data?.agent_id ?? 0;
  const agent = useAgent(agentId);
  const records = useRecords(id);
  const [period, setPeriod] = useState<SummaryPeriod | null>(null);

  if (collection.isPending) {
    return (
      <Screen edges={[]}>
        <Loading />
      </Screen>
    );
  }
  if (collection.isError) {
    return (
      <Screen edges={[]}>
        <ErrorView error={collection.error} onRetry={() => void collection.refetch()} />
      </Screen>
    );
  }

  const data = collection.data;
  const spec = data.spec;
  // 말로 바꾸기로 요약 기간이 빠졌을 수 있으니 고른 기간이 아직 있는지 확인한다.
  const activePeriod =
    period && summaryPeriods(spec).includes(period) ? period : defaultPeriod(spec);
  const writable = !data.archived;
  const quick = writable && agentId > 0 && acceptsText(agent.data?.config);
  const items = records.data?.pages.flatMap((p) => p.items) ?? [];
  const total = records.data?.pages[0]?.total;

  return (
    <Screen
      edges={[]}
      refreshing={collection.isRefetching || records.isRefetching}
      onRefresh={() => {
        void collection.refetch();
        void records.refetch();
      }}
    >
      <Stack.Screen options={{ title: data.name }} />

      {data.archived ? (
        <Banner
          tone="gray"
          title="보관된 기록이에요"
          description="에이전트 설정에서 빠져서 읽기와 삭제만 할 수 있어요"
        />
      ) : null}

      <SummaryCard
        collectionId={id}
        spec={spec}
        period={activePeriod}
        onPeriodChange={setPeriod}
        totalRecords={total}
      />
      {activePeriod ? <SummaryChart collectionId={id} spec={spec} period={activePeriod} /> : null}

      {quick ? <QuickInput agentId={agentId} collection={data} /> : null}

      <View className="mt-2 flex-row items-center justify-between px-1">
        <Text className="text-lg font-bold text-gray-900">
          기록{total !== undefined ? ` ${total}` : ''}
        </Text>
        {writable ? (
          <Button
            testID="open-new-record"
            label="+ 직접 추가"
            variant="ghost"
            small
            onPress={() =>
              router.push({ pathname: '/collections/[id]/new', params: { id, mode: 'manual' } })
            }
          />
        ) : null}
      </View>

      {records.isPending ? (
        <Loading />
      ) : records.isError ? (
        <ErrorView error={records.error} onRetry={() => void records.refetch()} />
      ) : (
        <RecordList
          spec={spec}
          records={items}
          onPressRecord={(recordId) =>
            router.push({
              pathname: '/collections/[id]/records/[recordId]',
              params: { id, recordId },
            })
          }
          hasMore={records.hasNextPage}
          loadingMore={records.isFetchingNextPage}
          onLoadMore={() => void records.fetchNextPage()}
        />
      )}
    </Screen>
  );
}
