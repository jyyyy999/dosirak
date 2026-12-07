import IconMessageCircle from '@tabler/icons-react-native/IconMessageCircle';
import { Stack, useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert, Pressable, Text, View } from 'react-native';

import { GroupedScroll, ListRow, Section, SegmentedControl, Toggle } from '@/components/ios';
import { ErrorView, Loading } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { CollectionFieldsCard } from '@/features/collections';
import { DeviceExportCard } from '@/features/device-sync';
import { displayCopy } from '@/features/lunchbox/catalog';
import { SentenceCard } from '@/features/lunchbox/SentenceCard';
import {
  useAgent,
  useDeleteAgent,
  useRollback,
  useRuns,
  useUpdateAgent,
  useVersions,
} from '@/features/queries';
import type { AgentVersion } from '@/features/types';
import { formatDateTime } from '@/lib/format';
import { RUN_STATUS_LABEL, RUN_TRIGGER_LABEL, summarizeRun } from '@/lib/runView';
import { palette } from '@/theme';

type Tab = 'config' | 'runs' | 'versions';
const TABS: readonly { value: Tab; label: string }[] = [
  { value: 'config', label: '설정' },
  { value: 'runs', label: '실행 이력' },
  { value: 'versions', label: '버전 기록' },
];

export default function AgentDetailScreen() {
  const router = useRouter();
  const { id: rawId } = useLocalSearchParams<{ id: string }>();
  const id = Number(rawId);
  const [tab, setTab] = useState<Tab>('config');

  const agent = useAgent(id);
  const runs = useRuns(id);
  const versions = useVersions(id);
  const update = useUpdateAgent();
  const remove = useDeleteAgent();
  const rollback = useRollback(id);

  const confirmRollback = (version: AgentVersion) => {
    Alert.alert(
      `버전 ${version.version}으로 되돌릴까요?`,
      '그 버전의 설정을 복사해 새 버전으로 저장해요. 기존 기록은 지워지지 않아요.',
      [
        { text: '취소', style: 'cancel' },
        {
          text: '되돌리기',
          onPress: () =>
            rollback.mutate(version.version, {
              onSuccess: (v) => Alert.alert('되돌렸어요', `버전 ${v.version}이 현재 설정이에요.`),
              onError: (e) => Alert.alert('되돌리지 못했어요', errorMessage(e)),
            }),
        },
      ],
    );
  };

  const confirmDelete = () => {
    Alert.alert('반찬을 삭제할까요?', '실행 기록과 버전 기록도 함께 사라져요.', [
      { text: '취소', style: 'cancel' },
      {
        text: '삭제',
        style: 'destructive',
        onPress: () =>
          remove.mutate(id, {
            onSuccess: () => router.back(),
            onError: (e) => Alert.alert('삭제하지 못했어요', errorMessage(e)),
          }),
      },
    ]);
  };

  if (agent.isPending || agent.isError) {
    return (
      <GroupedScroll>
        <Section>
          <View className="px-4 py-3">
            {agent.isPending ? (
              <Loading />
            ) : (
              <ErrorView error={agent.error} onRetry={() => void agent.refetch()} />
            )}
          </View>
        </Section>
      </GroupedScroll>
    );
  }

  const data = agent.data;
  const currentVersion = data.current_version;
  const previousCount = (versions.data ?? []).filter(
    (v) => v.id !== data.current_version_id,
  ).length;

  return (
    <GroupedScroll
      refreshing={agent.isRefetching}
      onRefresh={() => {
        void agent.refetch();
        void runs.refetch();
        void versions.refetch();
      }}
    >
      <Stack.Screen options={{ title: data.name }} />

      <Section>
        <ListRow
          title={data.name}
          subtitle={`${currentVersion ? `버전 ${currentVersion}` : '버전 없음'} · ${data.enabled ? '켜짐' : '꺼짐'}`}
          right={
            <Toggle
              accessibilityLabel="반찬 켜기"
              value={data.enabled}
              onValueChange={(enabled) =>
                update.mutate(
                  { id, body: { enabled } },
                  { onError: (e) => Alert.alert('바꾸지 못했어요', errorMessage(e)) },
                )
              }
            />
          }
        />
        <ListRow
          testID="open-edit"
          title="말로 바꾸기"
          tone="accent"
          bold
          left={<IconMessageCircle size={22} color={palette.accent} strokeWidth={2} />}
          onPress={() => router.push(`/agents/${id}/edit`)}
        />
      </Section>

      <SegmentedControl<Tab> testID="agent-tab" value={tab} onChange={setTab} options={TABS} />
      <View className="h-4" />

      {tab === 'config' ? (
        data.config ? (
          <SentenceCard
            key={id + '-' + currentVersion}
            agent={data}
            reload={agent.refetch}
            onAdvanced={() => router.push(`/agents/${id}/assemble`)}
          />
        ) : (
          <Section>
            <ListRow title="설정이 없어요" tone="muted" />
          </Section>
        )
      ) : null}

      {tab === 'config' && previousCount > 0 ? (
        <Section>
          <ListRow
            testID="open-versions"
            title={`이전 버전 ${previousCount}개`}
            onPress={() => setTab('versions')}
          />
        </Section>
      ) : null}

      <View className="gap-4 px-4">
        <CollectionFieldsCard
          agentId={id}
          config={data.config}
          versionId={data.current_version_id}
          visible={tab === 'config'}
        />
        <DeviceExportCard agentId={id} config={data.config} visible={tab === 'config'} />
      </View>

      {tab === 'runs' ? (
        <Section header="최근 실행">
          {runs.isPending ? (
            <View className="py-3">
              <Loading />
            </View>
          ) : runs.isError ? (
            <View className="px-4 py-3">
              <ErrorView error={runs.error} onRetry={() => void runs.refetch()} />
            </View>
          ) : runs.data.length === 0 ? (
            <ListRow title="아직 실행 기록이 없어요" tone="muted" />
          ) : (
            runs.data.map((run) => (
              <ListRow
                key={run.id}
                title={summarizeRun(run)}
                subtitle={`${formatDateTime(run.started_at)} · ${RUN_TRIGGER_LABEL[run.trigger]}`}
                right={
                  <Text
                    className={`text-sub ${run.status === 'failed' ? 'text-danger' : 'text-secondary'}`}
                  >
                    {RUN_STATUS_LABEL[run.status]}
                  </Text>
                }
              />
            ))
          )}
        </Section>
      ) : null}

      {tab === 'versions' ? (
        <Section header="버전 기록" footer="되돌리면 그 버전의 설정을 복사해 새 버전으로 저장해요.">
          {versions.isPending ? (
            <View className="py-3">
              <Loading />
            </View>
          ) : versions.isError ? (
            <View className="px-4 py-3">
              <ErrorView error={versions.error} onRetry={() => void versions.refetch()} />
            </View>
          ) : versions.data.length === 0 ? (
            <ListRow title="버전 기록이 없어요" tone="muted" />
          ) : (
            versions.data.map((v) => {
              const isCurrent = v.id === data.current_version_id;
              return (
                <ListRow
                  key={v.id}
                  testID={`version-${v.version}`}
                  title={`버전 ${v.version}`}
                  subtitle={`${displayCopy(v.change_summary || '변경 내용 없음')}\n${formatDateTime(v.created_at)}`}
                  subtitleLines={2}
                  right={
                    isCurrent ? (
                      <Text className="text-sub text-secondary">현재</Text>
                    ) : (
                      <Pressable
                        testID={`rollback-${v.version}`}
                        accessibilityRole="button"
                        disabled={rollback.isPending}
                        onPress={() => confirmRollback(v)}
                        hitSlop={8}
                      >
                        <Text className="text-body text-accent">되돌리기</Text>
                      </Pressable>
                    )
                  }
                />
              );
            })
          )}
        </Section>
      ) : null}

      <Section>
        <ListRow title="반찬 삭제" tone="danger" onPress={confirmDelete} />
      </Section>
    </GroupedScroll>
  );
}
