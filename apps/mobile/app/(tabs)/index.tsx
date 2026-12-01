import { useRouter } from 'expo-router';
import { Text, View } from 'react-native';

import {
  Badge,
  Banner,
  BigAmount,
  Card,
  CardTitle,
  Empty,
  ErrorView,
  Header,
  LinkText,
  Loading,
  Row,
  Screen,
} from '@/components/ui';
import { MyRecordsSection } from '@/features/collections';
import { usePendingBatches } from '@/features/pendingStore';
import {
  useAgents,
  useAssignments,
  useCourses,
  useMonthlyReport,
  useRecentRuns,
} from '@/features/queries';
import {
  daysUntil,
  formatClock,
  formatDday,
  formatRelative,
  formatWon,
  seoulParts,
} from '@/lib/format';
import { RUN_STATUS_LABEL, runStatusTone, summarizeRun } from '@/lib/runView';
import { useQueuedItems } from '@/offline/queue';

export default function HomeScreen() {
  const router = useRouter();
  const now = new Date();
  const today = seoulParts(now).weekday;

  const monthly = useMonthlyReport();
  const courses = useCourses();
  const assignments = useAssignments();
  const agents = useAgents();
  const runs = useRecentRuns(3);
  const pending = usePendingBatches();
  const queued = useQueuedItems();

  const todayCourses = (courses.data ?? [])
    .filter((c) => c.weekday === today)
    .sort((a, b) => a.start_time.localeCompare(b.start_time));
  const dueSoon = (assignments.data ?? [])
    .filter((a) => !a.done && daysUntil(a.due_at, now) >= 0 && daysUntil(a.due_at, now) <= 7)
    .slice(0, 3);
  const agentName = (id: number) => agents.data?.find((a) => a.id === id)?.name ?? '에이전트';
  const pendingCount = pending.reduce((n, b) => n + b.candidates.length, 0);

  const refreshing =
    monthly.isRefetching || courses.isRefetching || assignments.isRefetching || runs.isRefetching;
  const refresh = () => {
    void monthly.refetch();
    void courses.refetch();
    void assignments.refetch();
    void agents.refetch();
  };

  return (
    <Screen refreshing={refreshing} onRefresh={refresh}>
      <Header title="dosirak" />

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

      <Card onPress={() => router.push('/ledger/report')} testID="home-spending">
        {monthly.isPending ? (
          <Loading />
        ) : monthly.isError ? (
          <ErrorView error={monthly.error} onRetry={() => void monthly.refetch()} />
        ) : (
          <>
            <BigAmount
              label={`${seoulParts(now).month}월에 쓴 돈`}
              value={formatWon(monthly.data.total_spent)}
              sub={
                monthly.data.budget
                  ? `예산 ${formatWon(monthly.data.budget)} 중 ${monthly.data.budget_used_percent ?? 0}% 사용`
                  : `${monthly.data.transaction_count}건`
              }
            />
            {monthly.data.budget ? (
              <View className="mt-4 h-2 overflow-hidden rounded-full bg-gray-100">
                <View
                  className={`h-2 rounded-full ${(monthly.data.budget_used_percent ?? 0) >= 100 ? 'bg-red-500' : 'bg-blue-500'}`}
                  style={{ width: `${Math.min(100, monthly.data.budget_used_percent ?? 0)}%` }}
                />
              </View>
            ) : null}
          </>
        )}
      </Card>

      <MyRecordsSection />

      <Card>
        <CardTitle
          title="오늘 수업"
          action={<LinkText label="시간표" onPress={() => router.push('/timetable')} />}
        />
        {courses.isPending ? (
          <Loading />
        ) : courses.isError ? (
          <ErrorView error={courses.error} />
        ) : todayCourses.length === 0 ? (
          <Empty title="오늘은 수업이 없어요" />
        ) : (
          todayCourses.map((c) => (
            <Row
              key={c.id}
              title={c.name}
              subtitle={c.room}
              right={
                <Text className="text-sm font-medium text-gray-600">
                  {formatClock(c.start_time)} - {formatClock(c.end_time)}
                </Text>
              }
            />
          ))
        )}
      </Card>

      <Card>
        <CardTitle title="마감 임박 과제" />
        {assignments.isPending ? (
          <Loading />
        ) : assignments.isError ? (
          <ErrorView error={assignments.error} />
        ) : dueSoon.length === 0 ? (
          <Empty title="일주일 안에 마감인 과제가 없어요" />
        ) : (
          dueSoon.map((a) => (
            <Row
              key={a.id}
              title={a.title}
              subtitle={courses.data?.find((c) => c.id === a.course_id)?.name}
              right={
                <Badge
                  label={formatDday(a.due_at, now)}
                  tone={daysUntil(a.due_at, now) <= 1 ? 'red' : 'blue'}
                />
              }
            />
          ))
        )}
      </Card>

      <Card>
        <CardTitle
          title="최근 에이전트 실행"
          action={<LinkText label="에이전트" onPress={() => router.push('/agents')} />}
        />
        {agents.isPending || (agents.isSuccess && runs.isPending) ? (
          <Loading />
        ) : agents.isError ? (
          <ErrorView error={agents.error} />
        ) : runs.isError ? (
          <ErrorView error={runs.error} onRetry={() => void runs.refetch()} />
        ) : (runs.data ?? []).length === 0 ? (
          <Empty
            title="아직 실행 기록이 없어요"
            description="에이전트 탭에서 에이전트를 추가해 보세요"
          />
        ) : (
          (runs.data ?? []).map((run) => (
            <Row
              key={run.id}
              title={agentName(run.agent_id)}
              subtitle={summarizeRun(run)}
              onPress={() => router.push(`/agents/${run.agent_id}`)}
              right={
                <View className="items-end gap-1">
                  <Badge label={RUN_STATUS_LABEL[run.status]} tone={runStatusTone(run.status)} />
                  <Text className="text-xs text-gray-400">
                    {formatRelative(run.started_at, now)}
                  </Text>
                </View>
              }
            />
          ))
        )}
      </Card>
    </Screen>
  );
}
