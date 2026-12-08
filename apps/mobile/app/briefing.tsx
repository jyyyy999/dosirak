import { useRouter, type Href } from 'expo-router';
import { useEffect, useState } from 'react';
import { Text, View } from 'react-native';

import { CheckCircle, GroupedScroll, ListRow, Section, ValuePill } from '@/components/ios';
import { ErrorView, Loading } from '@/components/ui';
import { errorMessage } from '@/features/api';
import {
  NextClassRow,
  briefingSubtitle,
  checkActionOf,
  hasSections,
  leaveLine,
  useBriefing,
  useTodayAction,
} from '@/features/today';
import { formatTime, formatWon, seoulDateKey } from '@/lib/format';
import { deeplinkToHref } from '@/notifications';

const NUMBER = { fontVariant: ['tabular-nums' as const] };

function Value({ text }: { text: string }) {
  return (
    <Text className="text-body text-secondary" style={NUMBER}>
      {text}
    </Text>
  );
}

function useNow(): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 60_000);
    return () => clearInterval(id);
  }, []);
  return now;
}

/**
 * 아침 브리핑 "오늘의 도시락": 첫 일정 · 오늘 마감 · 챙길 것 · 어제 · 저녁에 물어볼게요.
 * 섹션은 서버가 /today 데이터로 만든 것을 그대로 그린다. 비어 있는 섹션은 숨긴다.
 * 진입: 오늘 탭 위 "오늘의 도시락" 줄, 아침 브리핑 알림(dosirak://briefing).
 */
export default function BriefingScreen() {
  const router = useRouter();
  const now = useNow();
  const briefing = useBriefing();
  const action = useTodayAction();
  const open = (deeplink: string | null | undefined) => {
    const href = deeplinkToHref(deeplink);
    if (href) router.push(href as Href);
  };
  const busyId = action.isPending ? action.variables?.itemId : undefined;
  const act = (itemId: string, id: string) => action.mutate({ itemId, action: id });

  const data = briefing.data;
  const sections = data?.sections;
  const first = sections?.first_event ?? null;
  const due = sections?.due_today ?? [];
  const checklist = sections?.checklist ?? [];
  const yesterday = sections?.yesterday ?? null;
  const question = sections?.evening_question ?? null;
  const options = question?.options ?? [];

  return (
    <GroupedScroll refreshing={briefing.isRefetching} onRefresh={() => void briefing.refetch()}>
      <View className="px-5 pb-4 pt-1">
        <Text accessibilityRole="header" className="text-large-title font-bold text-label">
          오늘의 도시락
        </Text>
        <Text className="mt-0.5 text-sub text-secondary">
          {briefingSubtitle(data?.date ?? seoulDateKey(now), now)}
        </Text>
      </View>

      {briefing.isPending ? (
        <Loading />
      ) : briefing.isError ? (
        <View className="px-5">
          <ErrorView error={briefing.error} onRetry={() => void briefing.refetch()} />
        </View>
      ) : !hasSections(sections) ? (
        <Section footer="오늘은 챙길 것이 없어요. 적고 싶은 일이 생기면 오늘 화면에서 적어 주세요.">
          <ListRow title="오늘 화면으로" tone="accent" onPress={() => router.back()} />
        </Section>
      ) : (
        <>
          {action.isError ? (
            <Section>
              <ListRow title="처리하지 못했어요" subtitle={errorMessage(action.error)} />
            </Section>
          ) : null}

          {first ? (
            <Section
              testID="briefing-first"
              header="첫 일정"
              footer={leaveLine(first) ?? undefined}
            >
              <NextClassRow
                testID="briefing-first-row"
                item={first}
                now={now}
                onOpen={(item) => open(item.deeplink)}
              />
            </Section>
          ) : null}

          {due.length > 0 ? (
            <Section testID="briefing-due" header="오늘 마감">
              {due.map((item) => (
                <ListRow
                  key={item.id}
                  testID={`briefing-due-${item.id}`}
                  title={item.title}
                  subtitle={item.subtitle || null}
                  right={<Value text={formatTime(item.time)} />}
                  onPress={item.deeplink ? () => open(item.deeplink) : undefined}
                />
              ))}
            </Section>
          ) : null}

          {checklist.length > 0 ? (
            <Section testID="briefing-checklist" header="챙길 것">
              {checklist.map((item) => {
                const check = checkActionOf(item);
                return (
                  <ListRow
                    key={item.id}
                    testID={`briefing-check-${item.id}`}
                    title={item.title}
                    subtitle={item.subtitle || null}
                    tone={item.done ? 'muted' : 'default'}
                    left={
                      check ? (
                        <CheckCircle
                          checked={item.done}
                          label={`${item.title} ${item.done ? '완료 취소' : '완료'}`}
                          disabled={busyId === item.id}
                          onPress={() => act(item.id, check)}
                        />
                      ) : (
                        <View style={{ width: 24 }} />
                      )
                    }
                    onPress={item.deeplink ? () => open(item.deeplink) : undefined}
                  />
                );
              })}
            </Section>
          ) : null}

          {yesterday ? (
            <Section testID="briefing-yesterday" header="어제">
              {yesterday.spent_count > 0 ? (
                <ListRow
                  testID="briefing-spent"
                  title="쓴 돈"
                  right={<Value text={formatWon(yesterday.spent_krw)} />}
                  onPress={() => router.push('/ledger')}
                />
              ) : null}
              {yesterday.workout ? (
                <ListRow
                  testID="briefing-workout"
                  title="운동"
                  right={<Value text={yesterday.workout.text} />}
                  onPress={() => router.push(`/collections/${yesterday.workout?.collection_id}`)}
                />
              ) : null}
            </Section>
          ) : null}

          {question ? (
            <Section
              testID="briefing-question"
              header="저녁에 물어볼게요"
              footer={`${formatTime(question.time)}에 알림으로도 물어볼게요. 지금 답해도 돼요.`}
            >
              <ListRow
                title={question.text}
                onPress={
                  options.length === 0 && question.deeplink
                    ? () => open(question.deeplink)
                    : undefined
                }
              />
              {options.length > 0 ? (
                <View className="flex-row flex-wrap gap-2 px-[18px] pb-3 pt-1">
                  {options.map((option) => (
                    <ValuePill
                      key={option.id}
                      text={option.label}
                      accessibilityLabel={`${question.text} ${option.label}`}
                      disabled={busyId === question.item_id}
                      onPress={() => act(question.item_id, option.id)}
                    />
                  ))}
                </View>
              ) : null}
            </Section>
          ) : null}
        </>
      )}
    </GroupedScroll>
  );
}
