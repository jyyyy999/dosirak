/**
 * 오늘 화면 "내 기록": 기록(컬렉션)마다 오늘·이번 주 요약 한 줄. 없으면 오늘 기록 수.
 * 요약 규칙·조회는 기록 기능(collections)의 것을 그대로 쓰고 모양만 그룹 목록으로 바꾼다.
 * 기록이 없거나 불러오지 못하면 아무것도 그리지 않는다(기록을 안 쓰는 사용자의 오늘을 어지럽히지 않는다).
 */
import { useRouter } from 'expo-router';

import { ListRow, Section } from '@/components/ios';
import { useCollections, useSummary, useTodayCount } from '@/features/collections/queries';
import { briefSummaryLine, hasBriefSummary } from '@/features/collections/schema';
import type { Collection } from '@/features/collections/types';

function RecordBriefRow({ collection }: { collection: Collection }) {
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
    <ListRow
      testID={`collection-brief-${collection.id}`}
      title={collection.name}
      subtitle={line ?? (loading ? '불러오는 중' : '요약을 불러오지 못했어요')}
      onPress={() => router.push(`/collections/${collection.id}`)}
    />
  );
}

export function MyRecords() {
  const collections = useCollections();
  if (!collections.data?.length) return null;
  return (
    <Section testID="home-my-records" header="내 기록">
      {collections.data.map((c) => (
        <RecordBriefRow key={c.id} collection={c} />
      ))}
    </Section>
  );
}
