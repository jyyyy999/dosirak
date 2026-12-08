import { LinearGradient } from 'expo-linear-gradient';
import { useRouter, type Href } from 'expo-router';
import { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import {
  FADE_EXTRA,
  GroupedScroll,
  InputPill,
  LargeTitle,
  ListRow,
  Section,
} from '@/components/ios';
import { ErrorView, Loading } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { usePendingBatches } from '@/features/pendingStore';
import { useAgentByTemplate, useTransactions } from '@/features/queries';
import { useOpenQuickEntry } from '@/features/quickEntry';
import {
  FirstRun,
  MyRecords,
  NextClassRow,
  TodayTaskRow,
  dateTitle,
  isEmptyDay,
  laterClassCount,
  nextClass,
  reminderLabels,
  spentOn,
  todoItems,
  useToday,
  useTodayAction,
  type TodayItem,
} from '@/features/today';
import { formatWon, seoulDateKey } from '@/lib/format';
import { deeplinkToHref } from '@/notifications';
import { useQueuedItems } from '@/offline/queue';
import { palette, tabBar, useTabBarInset } from '@/theme';

/** 입력 알약과 탭 바 사이 */
const PILL_GAP = 10;

/** "N분 뒤"가 흘러가도록 1분마다 다시 그린다. */
function useNow(): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 60_000);
    return () => clearInterval(id);
  }, []);
  return now;
}

/** 오늘 쓴 돈: 가계부 반찬이 있을 때만. 누르면 가계부로. */
function SpentToday({ day }: { day: string }) {
  const router = useRouter();
  const { agent } = useAgentByTemplate('ledger');
  const transactions = useTransactions(day.slice(0, 7));
  if (!agent || !transactions.data) return null;
  return (
    <Section>
      <ListRow
        testID="today-spent"
        title="오늘 쓴 돈"
        right={
          <Text className="text-body text-secondary" style={{ fontVariant: ['tabular-nums'] }}>
            {formatWon(spentOn(transactions.data, day))}
          </Text>
        }
        onPress={() => router.push('/ledger')}
      />
    </Section>
  );
}

/**
 * 오늘 탭: 큰 제목 + 다음 수업 + 오늘 할 일 + 오늘 쓴 돈 + 내 기록, 탭 바 위에 떠 있는 입력 알약.
 * 모든 도시락의 반찬이 만든 오늘 항목(GET /today)을 자리만 나눠 보여준다.
 */
export default function TodayScreen() {
  const router = useRouter();
  const now = useNow();
  const today = useToday();
  const action = useTodayAction();
  const pending = usePendingBatches();
  const queued = useQueuedItems();
  const openQuickEntry = useOpenQuickEntry();
  const tabInset = useTabBarInset();
  const pendingCount = pending.reduce((n, b) => n + b.candidates.length, 0);
  const day = today.data?.date ?? seoulDateKey(now);

  const onAction = (item: TodayItem, id: string) => action.mutate({ itemId: item.id, action: id });
  const onOpen = (item: TodayItem) => {
    const href = deeplinkToHref(item.deeplink);
    if (href) router.push(href as Href);
  };
  const busyId = action.isPending ? action.variables?.itemId : undefined;

  const data = today.data;
  const next = data ? nextClass(data, now) : null;
  const later = data ? laterClassCount(data, next) : 0;
  const todos = data ? todoItems(data) : [];
  const classFooter = next
    ? [...reminderLabels(next, day), later ? `오늘 수업 ${later}개 더` : null]
        .filter(Boolean)
        .join(' · ')
    : '';
  const pillBottom = tabInset + PILL_GAP;

  return (
    <View className="flex-1 bg-grouped">
      <GroupedScroll
        refreshing={today.isRefetching}
        onRefresh={() => void today.refetch()}
        bottomExtra={PILL_GAP + tabBar.inputHeight}
      >
        <LargeTitle title="오늘" subtitle={dateTitle(day)} />

        {data && !isEmptyDay(data) ? (
          <Section>
            <ListRow
              testID="today-briefing"
              title="오늘의 도시락"
              subtitle="첫 일정 · 오늘 마감 · 챙길 것을 한눈에"
              onPress={() => router.push('/briefing')}
            />
          </Section>
        ) : null}

        {queued.length > 0 || pendingCount > 0 || action.isError ? (
          <Section>
            {pendingCount > 0 && pending[0] ? (
              <ListRow
                testID="home-pending-banner"
                title={`확인할 거래 ${pendingCount}건`}
                subtitle="눌러서 확인하고 저장하세요"
                tone="accent"
                onPress={() =>
                  router.push({
                    pathname: '/ledger/pending',
                    params: { runId: String(pending[0]?.runId) },
                  })
                }
              />
            ) : null}
            {queued.length > 0 ? (
              <ListRow
                title={`보내지 못한 입력 ${queued.length}건`}
                subtitle="인터넷에 다시 연결되면 자동으로 보낼게요"
              />
            ) : null}
            {action.isError ? (
              <ListRow title="처리하지 못했어요" subtitle={errorMessage(action.error)} />
            ) : null}
          </Section>
        ) : null}

        {today.isPending ? (
          <Section header="오늘 할 일">
            <View className="py-2">
              <Loading />
            </View>
          </Section>
        ) : today.isError ? (
          <Section header="오늘 할 일">
            <View className="px-4 py-2">
              <ErrorView error={today.error} onRetry={() => void today.refetch()} />
            </View>
          </Section>
        ) : isEmptyDay(today.data) ? (
          <FirstRun />
        ) : (
          <>
            {next ? (
              <Section testID="today-next-class" header="다음 수업" footer={classFooter}>
                <NextClassRow item={next} now={now} onOpen={onOpen} />
              </Section>
            ) : null}
            {todos.length > 0 ? (
              <Section testID="today-todo" header="오늘 할 일">
                {todos.map((item) => (
                  <TodayTaskRow
                    key={item.id}
                    item={item}
                    day={day}
                    onAction={onAction}
                    onOpen={onOpen}
                    busy={busyId === item.id}
                  />
                ))}
              </Section>
            ) : null}
          </>
        )}

        <SpentToday day={day} />
        <MyRecords />
      </GroupedScroll>

      <LinearGradient
        pointerEvents="none"
        colors={[palette.fadeClear, palette.grouped]}
        locations={[0, 0.5]}
        style={[styles.fade, { height: pillBottom + tabBar.inputHeight + FADE_EXTRA }]}
      />
      <View style={[styles.pill, { bottom: pillBottom }]}>
        <InputPill
          placeholder="적거나 말해 보세요"
          onPress={openQuickEntry}
          onMic={openQuickEntry}
        />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  fade: { position: 'absolute', left: 0, right: 0, bottom: 0 },
  pill: { position: 'absolute', left: tabBar.side, right: tabBar.side },
});
