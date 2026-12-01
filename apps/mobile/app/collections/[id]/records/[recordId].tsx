import { Stack, useLocalSearchParams, useRouter } from 'expo-router';
import { Alert } from 'react-native';

import { Banner, Button, ErrorView, Loading, Screen } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { recordFieldErrors } from '@/features/collections/api';
import { RecordForm } from '@/features/collections/components/RecordForm';
import {
  useCollection,
  useDeleteRecord,
  useRecord,
  useUpdateRecord,
} from '@/features/collections/queries';
import { formatDateTime } from '@/lib/format';

/** 기록 수정·삭제. 폼은 컬렉션 스키마로 만들고, 바뀐 필드만 보낸다. */
export default function EditRecordScreen() {
  const router = useRouter();
  const params = useLocalSearchParams<{ id: string; recordId: string }>();
  const id = Number(params.id);
  const recordId = Number(params.recordId);
  const collection = useCollection(id);
  const record = useRecord(id, recordId);
  const update = useUpdateRecord(id);
  const remove = useDeleteRecord(id);

  if (collection.isPending || record.isPending) {
    return (
      <Screen edges={[]}>
        <Loading />
      </Screen>
    );
  }
  if (collection.isError || record.isError) {
    const error = collection.error ?? record.error;
    return (
      <Screen edges={[]}>
        <ErrorView
          error={error}
          onRetry={() => {
            void collection.refetch();
            void record.refetch();
          }}
        />
      </Screen>
    );
  }

  const confirmDelete = () =>
    Alert.alert('기록을 삭제할까요?', '삭제하면 되돌릴 수 없어요.', [
      { text: '취소', style: 'cancel' },
      {
        text: '삭제',
        style: 'destructive',
        onPress: () =>
          remove.mutate(recordId, {
            onSuccess: () => router.back(),
            onError: (e) => Alert.alert('삭제하지 못했어요', errorMessage(e)),
          }),
      },
    ]);

  const archived = collection.data.archived;
  return (
    <Screen edges={['bottom']}>
      <Stack.Screen options={{ title: '기록 수정' }} />
      {archived ? (
        <Banner
          tone="gray"
          title="보관된 기록이라 고칠 수 없어요"
          description="삭제는 할 수 있어요"
        />
      ) : null}
      <RecordForm
        key={record.data.updated_at}
        spec={collection.data.spec}
        mode="update"
        initialData={record.data.data}
        initialOccurredAt={record.data.occurred_at}
        submitLabel="저장하기"
        submitting={update.isPending}
        disabled={archived}
        onSubmit={async ({ data, occurredAt }) => {
          try {
            await update.mutateAsync({
              recordId,
              body: {
                ...(Object.keys(data).length ? { data } : {}),
                // 입력칸은 분 단위라, 분까지 같으면 원래 시각(초 포함)을 그대로 둔다.
                ...(formatDateTime(occurredAt) !== formatDateTime(record.data.occurred_at)
                  ? { occurred_at: occurredAt }
                  : {}),
              },
            });
            router.back();
            return null;
          } catch (e) {
            const fieldErrors = recordFieldErrors(e);
            if (!fieldErrors) Alert.alert('저장하지 못했어요', errorMessage(e));
            return fieldErrors;
          }
        }}
      />
      <Button
        testID="delete-record"
        label="기록 삭제"
        variant="danger"
        loading={remove.isPending}
        onPress={confirmDelete}
      />
    </Screen>
  );
}
