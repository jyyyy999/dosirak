import { Stack, useLocalSearchParams } from 'expo-router';
import { Text } from 'react-native';
import { Screen } from '@/components/ui';
import { useAgent, useBlocks } from '@/features/queries';
import { message } from '@/features/lunchbox/common';
import { Editor } from '@/features/lunchbox/Editor';
export default function Assembly() {
  const { id } = useLocalSearchParams<{ id: string }>(),
    agent = useAgent(Number(id));
  const metadata = useBlocks();
  return (
    <Screen>
      <Stack.Screen options={{ title: agent.data?.name ?? '반찬 조립' }} />
      {agent.error || metadata.error ? (
        <Text>{message(agent.error ?? metadata.error)}</Text>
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
