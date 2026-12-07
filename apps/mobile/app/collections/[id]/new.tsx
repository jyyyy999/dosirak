import { Stack, useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert } from 'react-native';

import { Banner, ErrorView, Loading, Screen, Segmented } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { recordFieldErrors } from '@/features/collections/api';
import { QuickInput } from '@/features/collections/components/QuickInput';
import { RecordForm } from '@/features/collections/components/RecordForm';
import { acceptsText } from '@/features/collections/pending';
import { useCollection, useCreateRecord } from '@/features/collections/queries';
import { useAgent } from '@/features/queries';

type Mode = 'quick' | 'manual';

/**
 * 기록 추가. 반복 알림 딥링크(dosirak://collections/{id}/new)도 여기로 온다.
 * 반찬이 텍스트 입력을 받으면 "말로 입력"을 먼저, 아니면 스키마로 만든 폼만 보여준다.
 */
export default function NewRecordScreen() {
  const router = useRouter();
  const params = useLocalSearchParams<{ id: string; mode?: string; text?: string }>();
  const id = Number(params.id);
  const collection = useCollection(id);
  const agentId = collection.data?.agent_id ?? 0;
  const agent = useAgent(agentId);
  const create = useCreateRecord(id);
  const [mode, setMode] = useState<Mode>(params.mode === 'manual' ? 'manual' : 'quick');

  if (collection.isPending || (agentId > 0 && agent.isPending)) {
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
  const quick = !data.archived && agentId > 0 && acceptsText(agent.data?.config);
  const active: Mode = quick ? mode : 'manual';
  const done = () => (router.canGoBack() ? router.back() : router.replace(`/collections/${id}`));

  return (
    <Screen edges={['bottom']}>
      <Stack.Screen options={{ title: `${data.name} 추가` }} />
      {data.archived ? (
        <Banner tone="gray" title="보관된 기록이라 새로 추가할 수 없어요" />
      ) : (
        <>
          {quick ? (
            <Segmented<Mode>
              value={active}
              onChange={setMode}
              options={[
                { value: 'quick', label: '말로 입력' },
                { value: 'manual', label: '직접 입력' },
              ]}
            />
          ) : null}
          {active === 'quick' ? (
            <QuickInput
              agentId={agentId}
              collection={data}
              autoFocus
              initialText={typeof params.text === 'string' ? params.text : undefined}
            />
          ) : (
            <RecordForm
              spec={data.spec}
              mode="create"
              submitLabel="저장하기"
              submitting={create.isPending}
              onSubmit={async ({ data: body, occurredAt }) => {
                try {
                  await create.mutateAsync({ data: body, occurred_at: occurredAt });
                  done();
                  return null;
                } catch (e) {
                  const fieldErrors = recordFieldErrors(e);
                  if (!fieldErrors) Alert.alert('저장하지 못했어요', errorMessage(e));
                  return fieldErrors;
                }
              }}
            />
          )}
        </>
      )}
    </Screen>
  );
}
