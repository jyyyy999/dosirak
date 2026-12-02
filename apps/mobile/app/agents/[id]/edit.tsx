import { displayCopy } from '@/features/lunchbox/catalog';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert, Text, View } from 'react-native';

import { DiffCards } from '@/components/DiffCards';
import { Banner, BottomBar, Button, Card, Chip, Field, Screen } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { useAgent, useConfirmEdit, useProposeEdit } from '@/features/queries';
import type { EditProposal } from '@/features/types';
import { confirmErrorMessage } from '@/lib/editErrors';

const EXAMPLES: Record<string, string[]> = {
  ledger: [
    '월 예산을 40만원으로 바꿔줘',
    '주간 리포트는 매일 밤 9시에 보내줘',
    '리포트 말투는 반말로',
  ],
  class_alarm: ['과제 알림은 하루 전에만 줘', '2주 앞까지 미리 계획해줘'],
};
const DEFAULT_EXAMPLES = ['알림을 더 자주 보내줘'];

export default function EditAgentScreen() {
  const router = useRouter();
  const { id: rawId } = useLocalSearchParams<{ id: string }>();
  const id = Number(rawId);
  const agent = useAgent(id);
  const propose = useProposeEdit(id);
  const confirm = useConfirmEdit(id);

  const [message, setMessage] = useState('');
  const [proposal, setProposal] = useState<EditProposal | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const examples = EXAMPLES[agent.data?.template_key ?? ''] ?? DEFAULT_EXAMPLES;

  const submit = () => {
    const text = message.trim();
    if (!text) {
      return;
    }
    setNotice(null);
    propose.mutate(text, {
      onSuccess: setProposal,
      onError: (e) => setNotice(errorMessage(e)),
    });
  };

  const reset = () => {
    setProposal(null);
    confirm.reset();
  };

  const apply = () => {
    if (!proposal?.proposal_id) {
      return;
    }
    confirm.mutate(proposal.proposal_id, {
      onSuccess: (version) => {
        Alert.alert('적용했어요', `버전 ${version.version}으로 저장했어요.`);
        router.back();
      },
      onError: (e) => {
        const { title, message: body } = confirmErrorMessage(e);
        setProposal(null);
        setNotice(`${title}. ${body}`);
        void agent.refetch();
      },
    });
  };

  const hasChanges = !!proposal && proposal.diff_summary.length > 0;

  return (
    <Screen
      edges={['bottom']}
      footer={
        proposal ? (
          <BottomBar>
            <Button label="취소" variant="secondary" className="flex-1" onPress={reset} />
            <Button
              testID="apply-edit"
              label="적용"
              className="flex-[2]"
              disabled={!proposal.proposal_id}
              loading={confirm.isPending}
              onPress={apply}
            />
          </BottomBar>
        ) : (
          <BottomBar>
            <Button
              testID="propose-edit"
              label="수정안 만들기"
              className="flex-1"
              disabled={!message.trim()}
              loading={propose.isPending}
              onPress={submit}
            />
          </BottomBar>
        )
      }
    >
      {notice ? <Banner tone="red" title={notice} testID="edit-notice" /> : null}

      {!proposal ? (
        <>
          <Card>
            <Text className="mb-3 text-lg font-bold text-gray-900">
              {agent.data?.name ?? '반찬'}를 어떻게 바꿀까요?
            </Text>
            <Field
              label="바꾸고 싶은 점"
              placeholder="예: 월 예산을 40만원으로 바꿔줘"
              value={message}
              onChangeText={setMessage}
              multiline
              maxLength={2000}
              style={{ minHeight: 96, textAlignVertical: 'top' }}
            />
            <View className="mt-3 flex-row flex-wrap gap-2">
              {examples.map((ex) => (
                <Chip key={ex} label={ex} onPress={() => setMessage(ex)} />
              ))}
            </View>
          </Card>
          <Text className="px-1 text-xs text-gray-400">
            바로 바뀌지 않아요. 변경 전/후를 먼저 보여드리고, 확인하면 새 버전으로 저장해요.
          </Text>
        </>
      ) : (
        <>
          <Text className="px-1 pt-2 text-lg font-bold text-gray-900">
            {hasChanges ? '이렇게 바뀌어요' : '바뀌는 설정이 없어요'}
          </Text>
          {hasChanges ? <DiffCards lines={proposal.diff_summary.map(displayCopy)} /> : null}
          {proposal.unsupported.length > 0 ? (
            <Banner
              testID="unsupported-banner"
              tone="orange"
              title="아직 지원하지 않는 기능이에요"
              description={`${proposal.unsupported.map((u) => `• ${displayCopy(u)}`).join('\n')}\n요청은 기록해 두었어요.`}
            />
          ) : null}
          <Text className="px-1 text-xs text-gray-400">
            요청: “{message.trim()}” · 기준 버전 {proposal.base_version}
          </Text>
        </>
      )}
    </Screen>
  );
}
