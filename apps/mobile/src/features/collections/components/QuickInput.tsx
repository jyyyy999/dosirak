/**
 * 빠른 입력: 한 줄 텍스트 → 에이전트 실행 → 확인 대기 후보 미리보기 → 확정.
 * 실행 중에 무엇을 할지는 에이전트 설정(steps)이 정한다. 앱은 text를 넘기고 결과만 읽는다.
 * TODO(g3): 음성 입력은 받아쓴 텍스트를 같은 경로(onSubmit)로 넘기면 된다.
 */
import { useState } from 'react';
import { Pressable, Text, TextInput, View } from 'react-native';

import { Banner, Card } from '@/components/ui';
import { errorMessage } from '@/features/api';

import { readQuickRun, runFailureMessage } from '../pending';
import { useQuickRun } from '../queries';
import type { Collection, RecordCandidate } from '../types';
import { PendingPreview } from './PendingPreview';

type Notice = { tone: 'blue' | 'red' | 'gray'; title: string; description?: string };

export function QuickInput({
  agentId,
  collection,
  placeholder,
  autoFocus,
}: {
  agentId: number;
  collection: Collection;
  placeholder?: string;
  autoFocus?: boolean;
}) {
  const [text, setText] = useState('');
  const [notice, setNotice] = useState<Notice | null>(null);
  const [pending, setPending] = useState<{ runId: number; items: RecordCandidate[] } | null>(null);
  const run = useQuickRun(agentId, collection.id);

  const submit = () => {
    const value = text.trim();
    if (!value || run.isPending) return;
    setNotice(null);
    run.mutate(value, {
      onSuccess: (result) => {
        const failure = runFailureMessage(result);
        if (failure) {
          setNotice({ tone: 'red', title: '기록하지 못했어요', description: failure });
          return;
        }
        setText('');
        const { saved, pending: candidates } = readQuickRun(result, collection.spec.key);
        if (candidates.length) setPending({ runId: result.id, items: candidates });
        if (saved) {
          setNotice({ tone: 'blue', title: `${saved}건 저장했어요` });
        } else if (!candidates.length) {
          setNotice({
            tone: 'gray',
            title: '저장할 내용을 찾지 못했어요',
            description: '조금 더 자세히 적거나 직접 추가해 주세요',
          });
        }
      },
      onError: (e) =>
        setNotice({ tone: 'red', title: '보내지 못했어요', description: errorMessage(e) }),
    });
  };

  const canSend = text.trim().length > 0 && !run.isPending;
  return (
    <View className="gap-3">
      <Card className="py-3">
        <View className="flex-row items-center gap-2">
          <TextInput
            testID="quick-input"
            accessibilityLabel="한 줄로 기록하기"
            className="flex-1 py-2 text-base text-gray-900"
            placeholderTextColor="#B0B8C1"
            placeholder={placeholder ?? `${collection.name}, 한 줄로 적어 보세요`}
            value={text}
            onChangeText={setText}
            onSubmitEditing={submit}
            returnKeyType="send"
            editable={!run.isPending}
            autoFocus={autoFocus}
          />
          <Pressable
            testID="quick-send"
            accessibilityRole="button"
            accessibilityLabel="보내기"
            accessibilityState={{ disabled: !canSend }}
            disabled={!canSend}
            onPress={submit}
            className={`rounded-xl px-4 py-2.5 ${canSend ? 'bg-blue-500 active:opacity-80' : 'bg-gray-100'}`}
          >
            <Text className={`text-sm font-semibold ${canSend ? 'text-white' : 'text-gray-400'}`}>
              {run.isPending ? '읽는 중' : '기록'}
            </Text>
          </Pressable>
        </View>
      </Card>
      {notice ? (
        <Banner
          testID="quick-notice"
          tone={notice.tone}
          title={notice.title}
          description={notice.description}
        />
      ) : null}
      {pending ? (
        <PendingPreview
          key={pending.runId}
          collectionId={collection.id}
          spec={collection.spec}
          candidates={pending.items}
          onDone={(saved) => {
            setPending(null);
            if (saved) setNotice({ tone: 'blue', title: `${saved}건 저장했어요` });
          }}
        />
      ) : null}
    </View>
  );
}
