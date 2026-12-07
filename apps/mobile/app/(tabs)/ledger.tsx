import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert, Pressable, SectionList, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { CategoryPicker } from '@/components/CategoryPicker';
import { SwipeToDelete } from '@/components/SwipeToDelete';
import { TransactionItem } from '@/components/TransactionItem';
import { Banner, Button, Empty, ErrorView, Header, Loading } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { usePendingBatches } from '@/features/pendingStore';
import {
  currentMonth,
  useDeleteTransaction,
  useTransactions,
  useUpdateTransaction,
} from '@/features/queries';
import type { Transaction } from '@/features/types';
import { addMonths, formatMonth, formatWon } from '@/lib/format';
import { groupByDate, sumAmount } from '@/lib/ledger';
import { useQueuedItems } from '@/offline/queue';
import { useTabBarInset } from '@/theme';

export default function LedgerScreen() {
  const router = useRouter();
  const [month, setMonth] = useState(currentMonth());
  const [editing, setEditing] = useState<Transaction | null>(null);
  const transactions = useTransactions(month);
  const update = useUpdateTransaction();
  const remove = useDeleteTransaction();
  const pending = usePendingBatches();
  const queued = useQueuedItems();
  const tabInset = useTabBarInset();

  const sections = groupByDate(transactions.data ?? []);
  const total = sumAmount(transactions.data ?? []);
  const isCurrent = month === currentMonth();
  const pendingCount = pending.reduce((n, b) => n + b.candidates.length, 0);

  const changeCategory = (category: string) => {
    if (!editing) {
      return;
    }
    const id = editing.id;
    setEditing(null);
    update.mutate(
      { id, body: { category } },
      { onError: (e) => Alert.alert('바꾸지 못했어요', errorMessage(e)) },
    );
  };

  const deleteItem = (item: Transaction) => {
    remove.mutate(item.id, { onError: (e) => Alert.alert('삭제하지 못했어요', errorMessage(e)) });
  };

  const header = (
    <View className="gap-3 px-4 pb-3">
      <Header
        title="가계부"
        right={
          <Button
            label="리포트"
            variant="secondary"
            small
            onPress={() => router.push('/ledger/report')}
          />
        }
      />
      <View className="rounded-3xl bg-white p-5">
        <View className="flex-row items-center justify-between">
          <Pressable
            accessibilityLabel="이전 달"
            hitSlop={12}
            onPress={() => setMonth(addMonths(month, -1))}
          >
            <Text className="text-xl text-gray-400">‹</Text>
          </Pressable>
          <Text className="text-base font-semibold text-gray-700">{formatMonth(month)}</Text>
          <Pressable
            accessibilityLabel="다음 달"
            hitSlop={12}
            disabled={isCurrent}
            onPress={() => setMonth(addMonths(month, 1))}
          >
            <Text className={`text-xl ${isCurrent ? 'text-gray-200' : 'text-gray-400'}`}>›</Text>
          </Pressable>
        </View>
        <Text testID="ledger-total" className="mt-3 text-center text-3xl font-bold text-gray-900">
          {formatWon(total)}
        </Text>
        <Text className="mt-1 text-center text-sm text-gray-500">
          {(transactions.data ?? []).length}건 · 밀어서 삭제, 아이콘을 눌러 카테고리 변경
        </Text>
      </View>
      {queued.length > 0 ? (
        <Banner
          tone="gray"
          title={`보내지 못한 입력 ${queued.length}건`}
          description="연결되면 자동으로 보낼게요"
        />
      ) : null}
      {pendingCount > 0 && pending[0] ? (
        <Banner
          tone="orange"
          title={`확인할 거래 ${pendingCount}건`}
          description="눌러서 확인하고 저장하세요"
          onPress={() =>
            router.push({
              pathname: '/ledger/pending',
              params: { runId: String(pending[0]?.runId) },
            })
          }
        />
      ) : null}
    </View>
  );

  return (
    <SafeAreaView className="flex-1 bg-gray-100" edges={['top']}>
      <SectionList
        sections={sections}
        keyExtractor={(item) => String(item.id)}
        ListHeaderComponent={header}
        refreshing={transactions.isRefetching}
        onRefresh={() => void transactions.refetch()}
        stickySectionHeadersEnabled={false}
        contentContainerStyle={{ paddingBottom: tabInset + 120 }}
        ListEmptyComponent={
          <View className="mx-4 rounded-3xl bg-white p-5">
            {transactions.isPending ? (
              <Loading />
            ) : transactions.isError ? (
              <ErrorView error={transactions.error} onRetry={() => void transactions.refetch()} />
            ) : (
              <Empty title="거래 내역이 없어요" description="아래 + 버튼으로 추가해 보세요" />
            )}
          </View>
        }
        renderSectionHeader={({ section }) => (
          <View className="mx-4 mt-3 flex-row justify-between rounded-t-3xl bg-white px-5 pb-1 pt-4">
            <Text className="text-sm font-semibold text-gray-500">{section.title}</Text>
            <Text className="text-sm text-gray-400">{formatWon(section.total)}</Text>
          </View>
        )}
        renderSectionFooter={() => <View className="mx-4 h-3 rounded-b-3xl bg-white" />}
        renderItem={({ item }) => (
          <View className="mx-4 bg-white">
            <SwipeToDelete testID={`tx-${item.id}`} onDelete={() => deleteItem(item)}>
              <TransactionItem item={item} onPressCategory={() => setEditing(item)} />
            </SwipeToDelete>
          </View>
        )}
      />
      <Pressable
        testID="ledger-add"
        accessibilityRole="button"
        accessibilityLabel="거래 추가"
        onPress={() => router.push('/ledger/add')}
        style={{ bottom: tabInset + 24 }}
        className="absolute right-5 h-14 w-14 items-center justify-center rounded-full bg-blue-500 shadow-lg active:opacity-80"
      >
        <Text className="text-3xl font-light text-white">+</Text>
      </Pressable>
      <CategoryPicker
        visible={editing !== null}
        current={editing?.category}
        onSelect={changeCategory}
        onClose={() => setEditing(null)}
      />
    </SafeAreaView>
  );
}
