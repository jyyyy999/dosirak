/** 컬렉션 한 줄 요약(홈 "내 기록", 컬렉션 목록). 오늘·이번 주 요약, 없으면 오늘 기록 수. */
import { useRouter } from 'expo-router';
import { Text } from 'react-native';

import { Card, CardTitle, IconCircle, LinkText, Row } from '@/components/ui';

import { useCollections, useSummary, useTodayCount } from '../queries';
import { briefSummaryLine, hasBriefSummary } from '../schema';
import type { Collection } from '../types';

export function CollectionBriefRow({ collection }: { collection: Collection }) {
  const router = useRouter();
  const useApi = hasBriefSummary(collection.spec);
  const summary = useSummary(collection.id, null, useApi);
  const today = useTodayCount(collection.id, !useApi);

  let line: string | null = null;
  if (useApi && summary.data) line = briefSummaryLine(collection.spec, summary.data.items);
  else if (!useApi && today.data !== undefined)
    line = today.data ? `오늘 ${today.data}건 기록` : '오늘은 아직 기록이 없어요';
  const loading = useApi ? summary.isPending : today.isPending;

  return (
    <Row
      testID={`collection-brief-${collection.id}`}
      left={<IconCircle emoji="📒" tone="blue" />}
      title={collection.name}
      subtitle={line ?? (loading ? '불러오는 중' : '요약을 불러오지 못했어요')}
      onPress={() => router.push(`/collections/${collection.id}`)}
      right={<Text className="text-base text-gray-300">›</Text>}
    />
  );
}

/**
 * 홈 "내 기록" 섹션. 컬렉션이 없거나 불러오지 못하면 아무것도 그리지 않는다
 * (기록 기능을 안 쓰는 사용자의 홈을 어지럽히지 않는다).
 */
export function MyRecordsSection() {
  const router = useRouter();
  const collections = useCollections();
  if (!collections.data?.length) return null;
  return (
    <Card testID="home-my-records">
      <CardTitle
        title="내 기록"
        action={<LinkText label="전체" onPress={() => router.push('/collections')} />}
      />
      {collections.data.map((c) => (
        <CollectionBriefRow key={c.id} collection={c} />
      ))}
    </Card>
  );
}
