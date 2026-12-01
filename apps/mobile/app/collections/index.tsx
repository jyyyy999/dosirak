import { Stack } from 'expo-router';

import { Card, Empty, ErrorView, Loading, Screen } from '@/components/ui';
import { CollectionBriefRow } from '@/features/collections/components/CollectionBrief';
import { useCollections } from '@/features/collections/queries';

/** 모든 컬렉션 목록. 컬렉션은 에이전트 설정(collections)에서 만들어진다. */
export default function CollectionListScreen() {
  const collections = useCollections();
  return (
    <Screen
      edges={[]}
      refreshing={collections.isRefetching}
      onRefresh={() => void collections.refetch()}
    >
      <Stack.Screen options={{ title: '내 기록' }} />
      <Card>
        {collections.isPending ? (
          <Loading />
        ) : collections.isError ? (
          <ErrorView error={collections.error} onRetry={() => void collections.refetch()} />
        ) : collections.data.length === 0 ? (
          <Empty
            title="아직 기록하는 에이전트가 없어요"
            description="에이전트에게 무엇을 기록할지 말로 알려 주세요"
          />
        ) : (
          collections.data.map((c) => <CollectionBriefRow key={c.id} collection={c} />)
        )}
      </Card>
    </Screen>
  );
}
