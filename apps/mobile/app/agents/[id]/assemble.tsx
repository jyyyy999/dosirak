import { Stack, useLocalSearchParams } from 'expo-router';
import { Text } from 'react-native';
import { Button, Card, Screen } from '@/components/ui';
import { useAgent, useBlocks } from '@/features/queries';
import { Editor } from '@/features/lunchbox/Editor';
export default function Assembly() {
  const { id } = useLocalSearchParams<{ id: string }>(),
    agent = useAgent(Number(id));
  const metadata = useBlocks();
  return (
    <Screen scroll={false} edges={['bottom']}>
      <Stack.Screen options={{ title: agent.data?.name ?? '반찬 조립' }} />
      {agent.error || metadata.error ? (
        <Card>
          <Text>반찬이나 재료 목록을 불러오지 못했어요.</Text>
          <Button
            label="다시 불러오기"
            onPress={() => {
              void agent.refetch();
              void metadata.refetch();
            }}
          />
        </Card>
      ) : agent.data?.config && agent.data.current_version != null && metadata.data?.length ? (
        <Editor
          key={id + '-' + agent.data.current_version}
          mode={{ kind: 'agent', agent: agent.data, reload: () => agent.refetch() }}
          ingredients={metadata.data}
        />
      ) : (
        <Text>
          {agent.isPending || metadata.isPending
            ? '불러오는 중'
            : !agent.data?.config || agent.data.current_version == null
              ? '저장된 반찬 설정이 없어요'
              : '사용할 수 있는 재료가 없어요'}
        </Text>
      )}
    </Screen>
  );
}
