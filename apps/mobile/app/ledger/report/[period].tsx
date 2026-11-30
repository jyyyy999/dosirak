import { useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { CategoryDonut, CommentCard, DailyLine } from '@/components/ReportCharts';
import {
  BigAmount,
  Card,
  CardTitle,
  ErrorView,
  Loading,
  Row,
  Screen,
  Segmented,
} from '@/components/ui';
import { currentMonth, useMonthlyReport, useWeeklyReport } from '@/features/queries';
import {
  addDays,
  addMonths,
  formatDateKey,
  formatMonth,
  formatWon,
  weekStartKey,
} from '@/lib/format';
import { compareText } from '@/lib/reportView';

type Period = 'weekly' | 'monthly';

function PeriodNav({
  label,
  onPrev,
  onNext,
  nextDisabled,
}: {
  label: string;
  onPrev: () => void;
  onNext: () => void;
  nextDisabled: boolean;
}) {
  return (
    <View className="flex-row items-center justify-between px-2">
      <Pressable accessibilityLabel="이전" hitSlop={12} onPress={onPrev}>
        <Text className="text-xl text-gray-400">‹</Text>
      </Pressable>
      <Text className="text-base font-semibold text-gray-700">{label}</Text>
      <Pressable accessibilityLabel="다음" hitSlop={12} onPress={onNext} disabled={nextDisabled}>
        <Text className={`text-xl ${nextDisabled ? 'text-gray-200' : 'text-gray-400'}`}>›</Text>
      </Pressable>
    </View>
  );
}

function WeeklyView() {
  const thisWeek = weekStartKey();
  const [weekStart, setWeekStart] = useState(thisWeek);
  const report = useWeeklyReport(weekStart);
  const label = `${formatDateKey(weekStart)} ~ ${formatDateKey(addDays(weekStart, 6))}`;

  return (
    <>
      <PeriodNav
        label={label}
        onPrev={() => setWeekStart(addDays(weekStart, -7))}
        onNext={() => setWeekStart(addDays(weekStart, 7))}
        nextDisabled={weekStart >= thisWeek}
      />
      {report.isPending ? (
        <Loading />
      ) : report.isError ? (
        <ErrorView error={report.error} onRetry={() => void report.refetch()} />
      ) : (
        <>
          <Card>
            <BigAmount
              label="이번 주 지출"
              value={formatWon(report.data.total_spent)}
              sub={`${report.data.transaction_count}건 · ${compareText(report.data.total_spent, report.data.prev_week_total_spent, '지난주')}`}
            />
          </Card>
          <CommentCard comment={report.data.comment} />
          <CategoryDonut data={report.data.by_category} total={report.data.total_spent} />
          <DailyLine data={report.data.daily} />
          {report.data.top_merchants.length > 0 ? (
            <Card>
              <CardTitle title="많이 쓴 곳" />
              {report.data.top_merchants.map((m, i) => (
                <Row
                  key={m.merchant}
                  title={`${i + 1}. ${m.merchant}`}
                  subtitle={`${m.count}번`}
                  right={<Text className="font-semibold text-gray-900">{formatWon(m.amount)}</Text>}
                />
              ))}
            </Card>
          ) : null}
        </>
      )}
    </>
  );
}

function MonthlyView() {
  const thisMonth = currentMonth();
  const [month, setMonth] = useState(thisMonth);
  const report = useMonthlyReport(month);

  return (
    <>
      <PeriodNav
        label={formatMonth(month)}
        onPrev={() => setMonth(addMonths(month, -1))}
        onNext={() => setMonth(addMonths(month, 1))}
        nextDisabled={month >= thisMonth}
      />
      {report.isPending ? (
        <Loading />
      ) : report.isError ? (
        <ErrorView error={report.error} onRetry={() => void report.refetch()} />
      ) : (
        <>
          <Card>
            <BigAmount
              label={`${formatMonth(month)} 지출`}
              value={formatWon(report.data.total_spent)}
              sub={
                report.data.budget
                  ? `예산 ${formatWon(report.data.budget)}의 ${report.data.budget_used_percent ?? 0}%`
                  : `${report.data.transaction_count}건`
              }
            />
          </Card>
          <CommentCard comment={report.data.comment} />
          <CategoryDonut data={report.data.by_category} total={report.data.total_spent} />
          <DailyLine data={report.data.daily} />
        </>
      )}
    </>
  );
}

/**
 * 리포트. /ledger/report 는 주간부터, /ledger/report/monthly 는 월간부터 연다.
 * 리포트 푸시의 deeplink(dosirak://ledger/report/weekly|monthly)가 이 경로로 들어온다.
 */
export default function ReportScreen() {
  const params = useLocalSearchParams<{ period?: string }>();
  const [period, setPeriod] = useState<Period>(params.period === 'monthly' ? 'monthly' : 'weekly');
  return (
    <Screen edges={['bottom']}>
      <Segmented<Period>
        value={period}
        onChange={setPeriod}
        options={[
          { value: 'weekly', label: '주간' },
          { value: 'monthly', label: '월간' },
        ]}
      />
      {period === 'weekly' ? <WeeklyView /> : <MonthlyView />}
    </Screen>
  );
}
