import { useRouter, type Href } from 'expo-router';
import { Text, View } from 'react-native';

import {
  Banner,
  Button,
  Card,
  CardTitle,
  Empty,
  ErrorView,
  Header,
  Loading,
  Screen,
} from '@/components/ui';
import { errorMessage } from '@/features/api';
import { MyRecordsSection } from '@/features/collections';
import { usePendingBatches } from '@/features/pendingStore';
import {
  TodayItemRow,
  dateTitle,
  isEmptyDay,
  useToday,
  useTodayAction,
  type TodayItem,
} from '@/features/today';
import { seoulDateKey } from '@/lib/format';
import { deeplinkToHref } from '@/notifications';
import { useQueuedItems } from '@/offline/queue';

/** 오늘 탭: 모든 도시락의 반찬이 만든 오늘 항목을 하나의 시간순 타임라인으로 보여준다. */
export default function TodayScreen() {
  const router = useRouter();
  const today = useToday();
  const action = useTodayAction();
  const pending = usePendingBatches();
  const queued = useQueuedItems();
  const pendingCount = pending.reduce((n, b) => n + b.candidates.length, 0);
  const day = today.data?.date ?? seoulDateKey(new Date());

  const onAction = (item: TodayItem, id: string) => action.mutate({ itemId: item.id, action: id });
  const onOpen = (item: TodayItem) => {
    const href = deeplinkToHref(item.deeplink);
    if (href) router.push(href as Href);
  };
  const busyId = action.isPending ? action.variables?.itemId : undefined;
  const rows = (items: TodayItem[]) =>
    items.map((item) => (
      <TodayItemRow
        key={item.id}
        item={item}
        day={day}
        onAction={onAction}
        onOpen={onOpen}
        busy={busyId === item.id}
      />
    ));

  return (
    <Screen refreshing={today.isRefetching} onRefresh={() => void today.refetch()}>
      <Header title={dateTitle(day)} />
      {today.data?.summary ? (
        <Text testID="today-summary" className="-mt-1 text-base text-gray-600">
          {today.data.summary}
        </Text>
      ) : null}

      {queued.length > 0 ? (
        <Banner
          tone="gray"
          title={`보내지 못한 입력 ${queued.length}건`}
          description="인터넷에 다시 연결되면 자동으로 보낼게요"
        />
      ) : null}
      {pendingCount > 0 && pending[0] ? (
        <Banner
          testID="home-pending-banner"
          tone="orange"
          title={`확인할 거래 ${pendingCount}건이 있어요`}
          description="눌러서 확인하고 저장하세요"
          onPress={() =>
            router.push({
              pathname: '/ledger/pending',
              params: { runId: String(pending[0]?.runId) },
            })
          }
        />
      ) : null}
      {action.isError ? (
        <Banner tone="orange" title="처리하지 못했어요" description={errorMessage(action.error)} />
      ) : null}

      {today.isPending ? (
        <Card>
          <Loading />
        </Card>
      ) : today.isError ? (
        <Card>
          <ErrorView error={today.error} onRetry={() => void today.refetch()} />
        </Card>
      ) : isEmptyDay(today.data) ? (
        <Card testID="today-empty">
          <Empty
            title="도시락에 반찬을 담아보세요"
            description="반찬이 기록하고 알려주는 일이 여기에 하루로 모여요"
          />
          <Button label="도시락 열기" small onPress={() => router.push('/lunchboxes')} />
        </Card>
      ) : (
        <>
          {today.data.timeline.length > 0 ? (
            <Card testID="today-timeline">
              <CardTitle title="시간순" />
              <View>{rows(today.data.timeline)}</View>
            </Card>
          ) : null}
          {today.data.anytime.length > 0 ? (
            <Card testID="today-anytime">
              <CardTitle title="오늘 중" />
              <View>{rows(today.data.anytime)}</View>
            </Card>
          ) : null}
        </>
      )}

      <MyRecordsSection />
    </Screen>
  );
}
