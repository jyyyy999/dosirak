import IconCamera from '@tabler/icons-react-native/IconCamera';
import IconFileSpreadsheet from '@tabler/icons-react-native/IconFileSpreadsheet';
import IconMessage from '@tabler/icons-react-native/IconMessage';
import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert, Pressable, Text, View } from 'react-native';

import { CategoryPicker } from '@/components/CategoryPicker';
import {
  ColorDot,
  GroupedScroll,
  LargeTitle,
  ListRow,
  Section,
  SegmentedControl,
} from '@/components/ios';
import { SwipeToDelete } from '@/components/SwipeToDelete';
import { TransactionItem } from '@/components/TransactionItem';
import { ErrorView, Loading } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { usePendingBatches } from '@/features/pendingStore';
import {
  useDeleteTransaction,
  useTransactionsRange,
  useUpdateTransaction,
} from '@/features/queries';
import type { Transaction } from '@/features/types';
import { formatWon } from '@/lib/format';
import { categoryColor, sumAmount } from '@/lib/ledger';
import {
  categoryTotals,
  compareLine,
  PERIOD_LABEL,
  periodRanges,
  type LedgerPeriod,
} from '@/lib/ledgerPeriod';
import { useQueuedItems } from '@/offline/queue';
import { hairline, palette, space } from '@/theme';

const NUMBER = { fontVariant: ['tabular-nums' as const] };
/** "최근"에 보여줄 줄 수 */
const RECENT = 30;

const PERIODS: readonly { value: LedgerPeriod; label: string }[] = (
  ['month', 'lastMonth', 'year'] as const
).map((value) => ({ value, label: PERIOD_LABEL[value] }));

/**
 * 지출: 큰 제목 + 기간(이번 달/지난달/올해) → 합계(34 bold) + 기간 + 지난 기간 대비
 * → 분류(색 점) / 최근(밀어서 삭제, 점을 눌러 분류 바꾸기) / 넣기.
 */
export default function LedgerScreen() {
  const router = useRouter();
  const [period, setPeriod] = useState<LedgerPeriod>('month');
  const [editing, setEditing] = useState<Transaction | null>(null);
  const ranges = periodRanges(period);
  const transactions = useTransactionsRange(ranges.current);
  const previous = useTransactionsRange(ranges.previous);
  const update = useUpdateTransaction();
  const remove = useDeleteTransaction();
  const pending = usePendingBatches();
  const queued = useQueuedItems();

  const items = [...(transactions.data ?? [])].sort((a, b) =>
    a.occurred_at < b.occurred_at ? 1 : -1,
  );
  const total = sumAmount(items);
  const compare = previous.data
    ? compareLine(
        total,
        previous.data.length > 0 ? sumAmount(previous.data) : null,
        ranges.previousName,
      )
    : null;
  const categories = categoryTotals(items);
  const pendingCount = pending.reduce((n, b) => n + b.candidates.length, 0);

  const changeCategory = (category: string) => {
    if (!editing) return;
    const id = editing.id;
    setEditing(null);
    update.mutate(
      { id, body: { category } },
      { onError: (e) => Alert.alert('바꾸지 못했어요', errorMessage(e)) },
    );
  };
  const deleteItem = (item: Transaction) =>
    remove.mutate(item.id, { onError: (e) => Alert.alert('삭제하지 못했어요', errorMessage(e)) });

  return (
    <View className="flex-1 bg-grouped">
      <GroupedScroll
        refreshing={transactions.isRefetching}
        onRefresh={() => {
          void transactions.refetch();
          void previous.refetch();
        }}
      >
        <LargeTitle
          belowHeader
          title="지출"
          right={
            <Pressable
              accessibilityRole="button"
              onPress={() => router.push('/ledger/report')}
              hitSlop={10}
              className="pb-1.5"
            >
              <Text className="text-body text-accent">리포트</Text>
            </Pressable>
          }
        />
        <SegmentedControl
          testID="ledger-period"
          value={period}
          options={PERIODS}
          onChange={setPeriod}
        />

        <View className="px-5 pb-6 pt-5">
          <Text
            testID="ledger-total"
            className="text-large-title font-bold text-label"
            style={NUMBER}
          >
            {formatWon(total)}
          </Text>
          <Text className="mt-1 text-sub text-secondary" style={NUMBER}>
            {ranges.caption} · {items.length}건
          </Text>
          {compare ? (
            <Text testID="ledger-compare" className="mt-0.5 text-sub text-secondary" style={NUMBER}>
              {compare}
            </Text>
          ) : null}
        </View>

        {queued.length > 0 || (pendingCount > 0 && pending[0]) ? (
          <Section>
            {pendingCount > 0 && pending[0] ? (
              <ListRow
                title={`확인할 지출 ${pendingCount}건`}
                subtitle="눌러서 확인하고 넣어요"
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
                subtitle="연결되면 자동으로 보낼게요"
              />
            ) : null}
          </Section>
        ) : null}

        {transactions.isPending ? (
          <Section>
            <View className="py-3">
              <Loading />
            </View>
          </Section>
        ) : transactions.isError ? (
          <Section>
            <View className="px-4 py-3">
              <ErrorView error={transactions.error} onRetry={() => void transactions.refetch()} />
            </View>
          </Section>
        ) : items.length === 0 ? (
          <Section footer="아래 넣기에서 결제 문자나 카드사 파일을 넣어 보세요">
            <ListRow title={`${PERIOD_LABEL[period]} 지출이 없어요`} tone="muted" />
          </Section>
        ) : (
          <>
            <Section testID="ledger-categories" header="분류">
              {categories.map((c) => (
                <ListRow
                  key={c.category}
                  title={c.category}
                  left={<ColorDot color={categoryColor(c.category)} />}
                  right={
                    <Text className="text-body text-secondary" style={NUMBER}>
                      {formatWon(c.total)}
                    </Text>
                  }
                />
              ))}
            </Section>
            <Section
              header="최근"
              footer={
                items.length > RECENT
                  ? `최근 ${RECENT}건만 보여요. 밀어서 지우고, 색 점을 눌러 분류를 바꿔요.`
                  : '밀어서 지우고, 색 점을 눌러 분류를 바꿔요.'
              }
            >
              {items.slice(0, RECENT).map((item, i, shown) => (
                <View key={item.id}>
                  <SwipeToDelete testID={`tx-${item.id}`} onDelete={() => deleteItem(item)}>
                    <TransactionItem item={item} onPressCategory={() => setEditing(item)} />
                  </SwipeToDelete>
                  {i < shown.length - 1 ? (
                    <View
                      style={{
                        marginLeft: space.rowLeading,
                        height: hairline,
                        backgroundColor: palette.separator,
                      }}
                    />
                  ) : null}
                </View>
              ))}
            </Section>
          </>
        )}

        <Section header="넣기">
          <ListRow
            testID="ledger-paste"
            title="결제 문자"
            tone="accent"
            left={<IconMessage size={22} color={palette.accent} strokeWidth={2} />}
            onPress={() => router.push('/ledger/paste')}
          />
          <ListRow
            testID="ledger-add"
            title="카드사 파일"
            tone="accent"
            left={<IconFileSpreadsheet size={22} color={palette.accent} strokeWidth={2} />}
            onPress={() => router.push('/ledger/add')}
          />
          <ListRow
            title="영수증 사진"
            tone="accent"
            left={<IconCamera size={22} color={palette.accent} strokeWidth={2} />}
            onPress={() => router.push('/ledger/add')}
          />
        </Section>
      </GroupedScroll>
      <CategoryPicker
        visible={editing !== null}
        current={editing?.category}
        onSelect={changeCategory}
        onClose={() => setEditing(null)}
      />
    </View>
  );
}
