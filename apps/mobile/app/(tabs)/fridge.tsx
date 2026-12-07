import { useRouter } from 'expo-router';
import { View } from 'react-native';

import { GroupedScroll, LargeTitle, ListRow, Section } from '@/components/ios';
import { useCollections } from '@/features/collections/queries';
import { message } from '@/features/lunchbox/common';
import { useAgents } from '@/features/queries';

/** 기록 탭: 냉장고(반찬이 쌓는 기록) + 가계부·시간표. */
export default function Fridge() {
  const records = useCollections();
  const agents = useAgents();
  const router = useRouter();
  const error = records.error ?? agents.error;
  return (
    <View className="flex-1 bg-grouped">
      <GroupedScroll
        refreshing={records.isRefetching}
        onRefresh={() => {
          void records.refetch();
          void agents.refetch();
        }}
      >
        <LargeTitle title="기록" />
        <Section
          header="냉장고"
          footer={
            error
              ? message(error)
              : records.data?.length === 0
                ? '반찬이 기록을 만들면 여기에 쌓여요'
                : undefined
          }
        >
          {records.data?.map((c) => {
            const owner = agents.data?.find((a) => a.id === c.agent_id);
            return (
              <ListRow
                key={c.id}
                title={c.name}
                subtitle={owner ? `${owner.name}에서 사용` : null}
                onPress={() => router.push(`/collections/${c.id}`)}
              />
            );
          })}
        </Section>
        <Section>
          <ListRow testID="open-ledger" title="가계부" onPress={() => router.push('/ledger')} />
          <ListRow
            testID="open-timetable"
            title="시간표"
            onPress={() => router.push('/timetable')}
          />
        </Section>
      </GroupedScroll>
    </View>
  );
}
