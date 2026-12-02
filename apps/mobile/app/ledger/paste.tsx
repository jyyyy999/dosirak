import { useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert, Text } from 'react-native';

import { Banner, BottomBar, Button, Card, ErrorView, Field, Screen } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { useLedgerOutcome, useLedgerRun } from '@/features/ledgerRun';
import { useAgentByTemplate } from '@/features/queries';
import { normalizeSharedText } from '@/share/ShareIntent';

const PLACEHOLDER = `[Web발신]
OO카드 승인
12,000원 일시불
11/30 12:30 학생식당

(여러 건이면 빈 줄로 구분)`;

/**
 * 결제 문자 붙여넣기. 공유하기(Android)나 iOS 단축어(dosirak://ledger/paste?text=...)로
 * 들어오면 text 파라미터가 미리 채워진다.
 */
export default function PasteSmsScreen() {
  const router = useRouter();
  const params = useLocalSearchParams<{ text?: string }>();
  const [text, setText] = useState(() => normalizeSharedText(params.text));
  const agents = useAgentByTemplate('ledger');
  const { agent, isPending } = agents;
  const run = useLedgerRun(agent?.id);
  const handleOutcome = useLedgerOutcome();

  // 앱이 떠 있는 상태에서 새 공유가 들어오면 내용을 바꾼다(렌더 중 상태 조정 패턴).
  const [sharedText, setSharedText] = useState(params.text);
  if (params.text !== sharedText) {
    setSharedText(params.text);
    if (params.text) {
      setText(normalizeSharedText(params.text));
    }
  }

  const count = text.split(/\n\s*\n/).filter((m) => m.trim()).length;

  const submit = () => {
    run.mutate(
      { type: 'text', text: text.trim() },
      {
        onSuccess: handleOutcome,
        onError: (e) => Alert.alert('보내지 못했어요', errorMessage(e)),
      },
    );
  };

  return (
    <Screen
      edges={['bottom']}
      footer={
        <BottomBar>
          <Button
            testID="paste-submit"
            label={count > 0 ? `${count}건 읽기` : '읽기'}
            className="flex-1"
            disabled={!text.trim() || !agent}
            loading={run.isPending}
            onPress={submit}
          />
        </BottomBar>
      }
    >
      {agents.isError ? (
        <ErrorView error={agents.error} onRetry={() => void agents.refetch()} />
      ) : !isPending && !agent ? (
        <Banner
          tone="orange"
          title="가계부 반찬이 없어요"
          description="도시락 탭에서 가계부 레시피로 반찬을 만들어 주세요"
          onPress={() => router.push('/lunchboxes')}
        />
      ) : null}
      <Card>
        <Field
          testID="paste-input"
          label="결제 문자"
          placeholder={PLACEHOLDER}
          value={text}
          onChangeText={setText}
          multiline
          style={{ minHeight: 220, textAlignVertical: 'top' }}
        />
      </Card>
      <Text className="px-1 text-xs text-gray-400">
        광고·인증 문자는 자동으로 빼요. 읽은 결과는 확인 화면에서 고친 뒤 저장해요. 오프라인이면
        저장해 두었다가 연결되면 보내요.
      </Text>
    </Screen>
  );
}
