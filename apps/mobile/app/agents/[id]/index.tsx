import { displayCopy } from '@/features/lunchbox/catalog';
import { Stack, useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert, Switch, Text, View } from 'react-native';

import { SentenceCard } from '@/features/lunchbox/SentenceCard';
import { TalkButton } from '@/features/lunchbox/FriendlyControls';
import { colors } from '@/components/theme';
import { CollectionFieldsCard } from '@/features/collections';
import {
  Badge,
  Button,
  Card,
  CardTitle,
  Empty,
  ErrorView,
  Loading,
  Row,
  Screen,
  Segmented,
} from '@/components/ui';
import { errorMessage } from '@/features/api';
import { DeviceExportCard } from '@/features/device-sync';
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
import { RUN_STATUS_LABEL, RUN_TRIGGER_LABEL, runStatusTone, summarizeRun } from '@/lib/runView';

type Tab = 'config' | 'runs' | 'versions';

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

  if (agent.isPending) {
    return (
      <Screen edges={[]}>
        <Loading />
      </Screen>
    );
  }
  if (agent.isError) {
    return (
      <Screen edges={[]}>
        <ErrorView error={agent.error} onRetry={() => void agent.refetch()} />
      </Screen>
    );
  }

  const data = agent.data;
  const currentVersion = data.current_version;

  return (
    <Screen
      edges={[]}
      refreshing={agent.isRefetching}
      onRefresh={() => {
        void agent.refetch();
        void runs.refetch();
        void versions.refetch();
      }}
    >
      <Stack.Screen options={{ title: data.name }} />

      <Card>
        <View className="flex-row items-center justify-between">
          <View className="flex-1">
            <Text className="text-xl font-bold text-gray-900">{data.name}</Text>
            <Text className="mt-1 text-sm text-gray-500">
              {currentVersion ? `버전 ${currentVersion}` : '버전 없음'} ·{' '}
              {data.enabled ? '켜짐' : '꺼짐'}
            </Text>
          </View>
          <Switch
            accessibilityLabel="반찬 켜기"
            value={data.enabled}
            onValueChange={(enabled) =>
              update.mutate(
                { id, body: { enabled } },
                { onError: (e) => Alert.alert('바꾸지 못했어요', errorMessage(e)) },
              )
            }
            trackColor={{ true: colors.primary, false: colors.border }}
          />
        </View>
        <TalkButton onPress={() => router.push(`/agents/${id}/edit`)} />
      </Card>

      <Segmented<Tab>
        value={tab}
        onChange={setTab}
        options={[
          { value: 'config', label: '설정' },
          { value: 'runs', label: '실행 이력' },
          { value: 'versions', label: '버전 기록' },
        ]}
      />

      {tab === 'config' ? (
        data.config ? (
          <SentenceCard
            key={id + '-' + currentVersion}
            agent={data}
            reload={agent.refetch}
            onAdvanced={() => router.push(`/agents/${id}/assemble`)}
          />
        ) : (
          <Card>
            <Empty title="설정이 없어요" />
          </Card>
        )
      ) : null}

      <CollectionFieldsCard
        agentId={id}
        config={data.config}
        versionId={data.current_version_id}
        visible={tab === 'config'}
      />

      <DeviceExportCard agentId={id} config={data.config} visible={tab === 'config'} />

      {tab === 'runs' ? (
        <Card>
          <CardTitle title="최근 실행" />
          {runs.isPending ? (
            <Loading />
          ) : runs.isError ? (
            <ErrorView error={runs.error} onRetry={() => void runs.refetch()} />
          ) : runs.data.length === 0 ? (
            <Empty title="아직 실행 기록이 없어요" />
          ) : (
            runs.data.map((run) => (
              <Row
                key={run.id}
                title={summarizeRun(run)}
                subtitle={`${formatDateTime(run.started_at)} · ${RUN_TRIGGER_LABEL[run.trigger]}`}
                right={
                  <Badge label={RUN_STATUS_LABEL[run.status]} tone={runStatusTone(run.status)} />
                }
              />
            ))
          )}
        </Card>
      ) : null}

      {tab === 'versions' ? (
        <Card>
          <CardTitle title="버전 기록" />
          {versions.isPending ? (
            <Loading />
          ) : versions.isError ? (
            <ErrorView error={versions.error} onRetry={() => void versions.refetch()} />
          ) : versions.data.length === 0 ? (
            <Empty title="버전 기록이 없어요" />
          ) : (
            versions.data.map((v) => {
              const isCurrent = v.id === data.current_version_id;
              return (
                <Row
                  key={v.id}
                  testID={`version-${v.version}`}
                  title={`버전 ${v.version}`}
                  subtitle={`${displayCopy(v.change_summary || '변경 내용 없음')}\n${formatDateTime(v.created_at)}`}
                  right={
                    isCurrent ? (
                      <Badge label="현재" tone="blue" />
                    ) : (
                      <Button
                        testID={`rollback-${v.version}`}
                        label="되돌리기"
                        variant="secondary"
                        small
                        loading={rollback.isPending && rollback.variables === v.version}
                        onPress={() => confirmRollback(v)}
                      />
                    )
                  }
                />
              );
            })
          )}
        </Card>
      ) : null}

      <Button label="반찬 삭제" variant="danger" onPress={confirmDelete} className="mt-4" />
    </Screen>
  );
}
