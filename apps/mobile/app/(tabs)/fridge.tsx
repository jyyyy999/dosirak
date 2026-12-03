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
          return (
            <Action
              key={c.id}
              label={c.name + (owner ? ' — ' + owner.name + '에서 사용' : '')}
              onPress={() => router.push(`/collections/${c.id}`)}
            />
          );
        })}
      </Card>
      <Action label="가계부" onPress={() => router.push('/ledger')} />
      <Action label="시간표" onPress={() => router.push('/timetable')} />
    </Screen>
  );
}
