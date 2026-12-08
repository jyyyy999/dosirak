import IconCalendarWeek from '@tabler/icons-react-native/IconCalendarWeek';
import IconClipboardList from '@tabler/icons-react-native/IconClipboardList';
import IconNotebook from '@tabler/icons-react-native/IconNotebook';
import IconReceipt from '@tabler/icons-react-native/IconReceipt';
import { useRouter, type Href } from 'expo-router';
import { useState } from 'react';
import { Alert, Text, View } from 'react-native';

import {
  GroupedScroll,
  IconTile,
  LargeTitle,
  ListRow,
  SearchField,
  Section,
  Toggle,
  type LineIcon,
} from '@/components/ios';
import { useCollections, useTodayCount } from '@/features/collections/queries';
import type { Collection } from '@/features/collections/types';
import { errorMessage } from '@/features/api';
import { message } from '@/features/lunchbox/common';
import {
  useAgent,
  useAgents,
  useAssignments,
  useTransactions,
  useUpdateAgent,
} from '@/features/queries';
import { alertSubtitle } from '@/lib/alertLine';
import { formatWon } from '@/lib/format';
import { openAssignmentCount } from '@/lib/assignments';
import { findRoutine } from '@/lib/routine';
import { matchesQuery } from '@/lib/search';
import { sumAmount } from '@/lib/ledger';
import type { TileColor } from '@/theme';

const NUMBER = { fontVariant: ['tabular-nums' as const] };

function Value({ text }: { text: string }) {
  return (
    <Text className="text-body text-secondary" style={NUMBER}>
      {text}
    </Text>
  );
}

type Entry = {
  key: string;
  title: string;
  Icon: LineIcon;
  color: TileColor;
  href: Href;
  value?: string | null;
  subtitle?: string | null;
};

/**
 * 기록 하나(냉장고 컬렉션) 줄: 오른쪽은 오늘 넣은 수.
 * 이 기록을 남기는 반복 알림(매일 챙길 것)이 있는 반찬이면 루틴 상세로, 아니면 기록 화면으로 간다.
 */
function CollectionRow({ entry, collection }: { entry: Entry; collection: Collection }) {
  const router = useRouter();
  const today = useTodayCount(collection.id);
  const owner = useAgent(collection.agent_id ?? 0);
  const routine = findRoutine(owner.data?.config);
  const href: Href =
    routine && routine.action.collection === collection.spec.key
      ? `/routines/${collection.agent_id}`
      : entry.href;
  return (
    <ListRow
      testID={`record-row-${collection.id}`}
      title={entry.title}
      subtitle={entry.subtitle}
      left={<IconTile Icon={entry.Icon} color={entry.color} />}
      right={today.data !== undefined ? <Value text={`오늘 ${today.data}`} /> : null}
      onPress={() => router.push(href)}
    />
  );
}

/**
 * 기록 탭: 큰 제목 + 검색 칸 → 설정 앱 스타일 목록(과제·수업 시간표·지출·냉장고 기록)
 * → 내 알림(반찬마다 한 줄: 문장 요약·조건, 켜기/끄기) → 알림 만들기.
 */
export default function Fridge() {
  const router = useRouter();
  const records = useCollections();
  const agents = useAgents();
  const assignments = useAssignments();
  const transactions = useTransactions();
  const update = useUpdateAgent();
  const [query, setQuery] = useState('');

  const fixed: Entry[] = [
    {
      key: 'assignments',
      title: '과제',
      Icon: IconClipboardList,
      color: 'orange',
      href: '/assignments',
      value: assignments.data ? String(openAssignmentCount(assignments.data)) : null,
    },
    {
      key: 'timetable',
      title: '수업 시간표',
      Icon: IconCalendarWeek,
      color: 'indigo',
      href: '/timetable',
    },
    {
      key: 'ledger',
      title: '지출',
      Icon: IconReceipt,
      color: 'pink',
      href: '/ledger',
      value: transactions.data ? formatWon(sumAmount(transactions.data)) : null,
    },
  ];
  const collections = (records.data ?? []).filter((c) => !c.archived);
  const shownFixed = fixed.filter((e) => matchesQuery(e.title, query));
  const shownCollections = collections.filter((c) => matchesQuery(c.name, query));
  const shownAgents = (agents.data ?? []).filter((a) => matchesQuery(a.name, query));
  const error = records.error ?? agents.error;

  const toggle = (id: number, enabled: boolean) =>
    update.mutate(
      { id, body: { enabled } },
      { onError: (e) => Alert.alert('바꾸지 못했어요', errorMessage(e)) },
    );

  return (
    <View className="flex-1 bg-grouped">
      <GroupedScroll
        refreshing={records.isRefetching}
        onRefresh={() => {
          void records.refetch();
          void agents.refetch();
          void assignments.refetch();
          void transactions.refetch();
        }}
      >
        <LargeTitle title="기록" />
        <SearchField value={query} onChangeText={setQuery} />

        <Section
          testID="record-list"
          footer={
            error
              ? message(error)
              : records.data?.length === 0 && !query
                ? '반찬이 기록을 만들면 여기에 쌓여요'
                : undefined
          }
        >
          {shownFixed.map((entry) => (
            <ListRow
              key={entry.key}
              testID={`open-${entry.key}`}
              title={entry.title}
              left={<IconTile Icon={entry.Icon} color={entry.color} />}
              right={entry.value ? <Value text={entry.value} /> : null}
              onPress={() => router.push(entry.href)}
            />
          ))}
          {shownCollections.map((c) => {
            const owner = agents.data?.find((a) => a.id === c.agent_id);
            return (
              <CollectionRow
                key={c.id}
                collection={c}
                entry={{
                  key: `c${c.id}`,
                  title: c.name,
                  Icon: IconNotebook,
                  color: 'teal',
                  href: `/collections/${c.id}`,
                  subtitle: owner ? `${owner.name}에서 사용` : null,
                }}
              />
            );
          })}
        </Section>

        <Section
          testID="my-alerts"
          header="내 알림"
          footer={agents.data?.length === 0 ? '말로 적으면 알림을 만들어 드려요' : undefined}
        >
          {shownAgents.map((agent) => (
            <ListRow
              key={agent.id}
              testID={`agent-row-${agent.id}`}
              title={agent.name}
              subtitle={alertSubtitle(agent)}
              subtitleLines={2}
              right={
                <Toggle
                  accessibilityLabel={`${agent.name} 켜기`}
                  value={agent.enabled}
                  onValueChange={(v) => toggle(agent.id, v)}
                />
              }
              onPress={() => router.push(`/agents/${agent.id}`)}
            />
          ))}
          <ListRow
            testID="create-alert"
            title="알림 만들기"
            tone="accent"
            onPress={() => router.push({ pathname: '/recipes', params: { talk: '1' } })}
          />
        </Section>
      </GroupedScroll>
    </View>
  );
}
