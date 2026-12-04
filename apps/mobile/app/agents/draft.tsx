import { Stack } from 'expo-router';
import { Text } from 'react-native';
import { Screen } from '@/components/ui';
import { getDraft } from '@/features/compose/draft';
import { message } from '@/features/lunchbox/common';
import { Editor } from '@/features/lunchbox/Editor';
import { useBlocks } from '@/features/queries';

/** 말로 만든 반찬을 확정 전에 고치는 조립 화면(저장 안 된 초안). */
export default function DraftAssembly() {
  const draft = getDraft(),
    metadata = useBlocks();
  return (
    <Screen scroll={false} edges={['bottom']}>
      <Stack.Screen options={{ title: draft?.config.name ?? '반찬 조립' }} />
      {!draft ? (
        <Text>고칠 반찬이 없어요. 다시 말해 주세요.</Text>
      ) : metadata.error ? (
        <Text>{message(metadata.error)}</Text>
      ) : metadata.data?.length ? (
        <Editor mode={{ kind: 'draft', draft }} ingredients={metadata.data} />
      ) : (
        <Text>{metadata.isPending ? '불러오는 중' : '사용할 수 있는 재료가 없어요'}</Text>
      )}
    </Screen>
  );
}
