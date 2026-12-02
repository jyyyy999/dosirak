import { useRouter } from 'expo-router';
import { Text } from 'react-native';
import { Header, Screen, Card } from '@/components/ui';
import { useCollections } from '@/features/collections/queries';
import { useAgents } from '@/features/queries';
import { Action, message } from '@/features/lunchbox/common';
export default function Fridge() {
  const records = useCollections(),
    agents = useAgents(),
    router = useRouter();
  return (
    <Screen>
      <Header title="냉장고" />
      <Card>
        <Text>내 기록</Text>
        {(records.error || agents.error) && <Text>{message(records.error || agents.error)}</Text>}
        {records.data?.map((c) => {
          const owner = agents.data?.find((a) => a.id === c.agent_id);
          // TODO(c0a): 공유 기록의 전체 사용처는 관계 목록이 배포되면 표시한다.
          const usage = (c as typeof c & { used_by?: { id: number; name: string }[] }).used_by;
          const names = usage?.map((a) => a.name) ?? (owner ? [owner.name] : []);
          return (
            <Action
              key={c.id}
              label={c.name + (names.length ? ' — ' + names.join(', ') + '에서 사용' : '')}
              onPress={() => router.push(`/collections/${c.id}`)}
            />
          );
        })}
        {records.data?.some((c) => !('used_by' in c)) && <Text>공유 기록 사용처 준비 중</Text>}
      </Card>
      <Action label="가계부" onPress={() => router.push('/ledger')} />
      <Action label="시간표" onPress={() => router.push('/timetable')} />
    </Screen>
  );
}
