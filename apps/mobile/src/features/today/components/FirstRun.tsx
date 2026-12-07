import IconMessage from '@tabler/icons-react-native/IconMessage';
import IconSchool from '@tabler/icons-react-native/IconSchool';
import { useRouter } from 'expo-router';
import { Text, View } from 'react-native';

import { IconTile, ListRow, Section } from '@/components/ios';
import { useOpenQuickEntry } from '@/features/quickEntry';

/** 처음 쓸 때 예시. 실제로 자주 적는 말로 둔다. */
export const FIRST_RUN_EXAMPLES = [
  '내일 4시 조별 모임',
  '점심 김밥 4,500원',
  '자료구조 과제 금요일 23:59까지',
] as const;

/**
 * 기록 없는 오늘(첫 실행). 빈 상태 문구 + 예시 3줄(누르면 입력창에 채워서 연다) + 가져오기.
 * 예전 도시락 시작 안내(3단계 카드)는 이 화면으로 대체했다.
 */
export function FirstRun() {
  const router = useRouter();
  const open = useOpenQuickEntry();
  return (
    <View testID="today-empty">
      <View className="px-5 pb-6 pt-2">
        <Text className="text-figure font-semibold text-label">아직 오늘 기록이 없어요</Text>
        <Text className="mt-1 text-sub text-secondary">적거나 가져오면 하루가 여기에 모여요</Text>
      </View>
      <Section header="이렇게 적어도 돼요" footer="누르면 입력창에 채워져요">
        {FIRST_RUN_EXAMPLES.map((example) => (
          <ListRow
            key={example}
            title={`“${example}”`}
            tone="accent"
            onPress={() => open(example)}
          />
        ))}
      </Section>
      <Section header="가져오기">
        <ListRow
          title="학교"
          subtitle="과제 마감을 가져와요"
          left={<IconTile Icon={IconSchool} color="blue" />}
          onPress={() => router.push('/school-import')}
        />
        <ListRow
          title="결제 문자"
          subtitle="붙여넣으면 지출로 넣어요"
          left={<IconTile Icon={IconMessage} color="pink" />}
          onPress={() => router.push('/ledger/paste')}
        />
      </Section>
    </View>
  );
}
