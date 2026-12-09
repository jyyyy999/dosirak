import { useRouter } from 'expo-router';
import { Alert, Switch, Text, View } from 'react-native';

import { colors } from '@/components/theme';
import {
  Button,
  Card,
  CardTitle,
  Empty,
  ErrorView,
  Header,
  IconCircle,
  Loading,
  Row,
  Screen,
} from '@/components/ui';
import { errorMessage } from '@/features/api';
import { useAgents, useCreateAgent, useTemplates, useUpdateAgent } from '@/features/queries';
import { TEMPLATE_LABELS } from '@/lib/configView';

export default function AgentsScreen() {
  const router = useRouter();
  const agents = useAgents();
  const templates = useTemplates();
  const create = useCreateAgent();
  const update = useUpdateAgent();

  const addFromTemplate = (key: string) => {
    create.mutate(key, {
      onSuccess: (agent) => router.push(`/agents/${agent.id}`),
      onError: (e) => Alert.alert('추가하지 못했어요', errorMessage(e)),
    });
  };

  const toggle = (id: number, enabled: boolean) => {
    update.mutate(
      { id, body: { enabled } },
      { onError: (e) => Alert.alert('바꾸지 못했어요', errorMessage(e)) },
    );
  };

  return (
    <Screen
      edges={[]}
      refreshing={agents.isRefetching}
      onRefresh={() => {
        void agents.refetch();
        void templates.refetch();
      }}
    >
      <Header title="반찬" />

      <Card>
        <CardTitle title="내 반찬" />
        {agents.isPending ? (
          <Loading />
        ) : agents.isError ? (
          <ErrorView error={agents.error} onRetry={() => void agents.refetch()} />
        ) : agents.data.length === 0 ? (
          <Empty title="아직 반찬이 없어요" description="아래 레시피로 바로 만들 수 있어요" />
        ) : (
          agents.data.map((agent) => {
            const meta = agent.template_key ? TEMPLATE_LABELS[agent.template_key] : undefined;
            return (
              <Row
                key={agent.id}
                testID={`agent-row-${agent.id}`}
                left={<IconCircle emoji={meta?.emoji ?? '🤖'} tone="blue" />}
                title={agent.name}
                subtitle={agent.enabled ? '켜짐' : '꺼짐'}
                onPress={() => router.push(`/agents/${agent.id}`)}
                right={
                  <Switch
                    testID={`agent-switch-${agent.id}`}
                    accessibilityLabel={`${agent.name} 켜기`}
                    value={agent.enabled}
                    onValueChange={(v) => toggle(agent.id, v)}
                    trackColor={{ true: colors.primary, false: colors.border }}
                  />
                }
              />
            );
          })
        )}
      </Card>

      <Card>
        <CardTitle title="레시피로 추가" />
        {templates.isPending ? (
          <Loading />
        ) : templates.isError ? (
          <ErrorView error={templates.error} onRetry={() => void templates.refetch()} />
        ) : (
          <View className="gap-3">
            {templates.data.map((t) => {
              const meta = TEMPLATE_LABELS[t.key];
              return (
                <View key={t.key} className="rounded-2xl bg-gray-50 p-4">
                  <View className="flex-row items-center gap-3">
                    <IconCircle emoji={meta?.emoji ?? '🧩'} />
                    <View className="flex-1">
                      <Text className="text-base font-semibold text-gray-900">
                        {meta?.title ?? t.config.name}
                      </Text>
                      {meta ? (
                        <Text className="mt-0.5 text-sm text-gray-500">{meta.description}</Text>
                      ) : null}
                    </View>
                  </View>
                  <Button
                    testID={`template-add-${t.key}`}
                    label="추가하기"
                    small
                    className="mt-3"
                    loading={create.isPending && create.variables === t.key}
                    onPress={() => addFromTemplate(t.key)}
                  />
                </View>
              );
            })}
          </View>
        )}
      </Card>
    </Screen>
  );
}
