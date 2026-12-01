import { Text, View } from 'react-native';

import { useBlocks } from '@/features/queries';
import type { AgentConfig } from '@/features/types';
import { describeConfig, type ConfigBlockCard } from '@/lib/configView';

import { Card, CardTitle, ErrorView, Loading } from './ui';

function BlockItem({ card, order }: { card: ConfigBlockCard; order: number }) {
  return (
    <View className="flex-row gap-3 py-3" testID={`config-block-${card.block}`}>
      <View className="h-7 w-7 items-center justify-center rounded-full bg-blue-50">
        <Text className="text-xs font-bold text-blue-600">{order}</Text>
      </View>
      <View className="flex-1">
        <Text className="text-base font-semibold text-gray-900">{card.label}</Text>
        {card.summary ? <Text className="mt-0.5 text-sm text-gray-500">{card.summary}</Text> : null}
        {card.when ? (
          <Text className="mt-1 text-xs font-medium text-blue-500">{card.when}</Text>
        ) : null}
        {card.fields.length > 0 ? (
          <View className="mt-2 gap-1.5 rounded-2xl bg-gray-50 p-3">
            {card.fields.map((f) => (
              <View key={f.key} className="flex-row justify-between gap-3">
                <Text className="text-sm text-gray-500">{f.label}</Text>
                <Text className="flex-1 text-right text-sm font-medium text-gray-800">
                  {f.value}
                </Text>
              </View>
            ))}
          </View>
        ) : null}
      </View>
    </View>
  );
}

/** 에이전트 설정을 "언제 → 무엇을 순서대로 → 결과로" 카드로 보여준다. */
export function ConfigCards({ config }: { config: AgentConfig }) {
  const blocks = useBlocks();
  if (blocks.isPending) return <Loading />;
  if (blocks.isError)
    return <ErrorView error={blocks.error} onRetry={() => void blocks.refetch()} />;
  const view = describeConfig(config, blocks.data);
  return (
    <View className="gap-3">
      <Card>
        <CardTitle title="언제 실행하나요" />
        {view.triggers.length === 0 ? (
          <Text className="text-sm text-gray-500">실행 조건이 없어요</Text>
        ) : (
          view.triggers.map((t) => (
            <Text key={t} className="py-1 text-base text-gray-800">
              • {t}
            </Text>
          ))
        )}
      </Card>
      {view.steps.length > 0 ? (
        <Card>
          <CardTitle title="이 순서로 처리해요" />
          {view.steps.map((card, i) => (
            <BlockItem key={card.key} card={card} order={i + 1} />
          ))}
        </Card>
      ) : null}
      {view.outputs.length > 0 ? (
        <Card>
          <CardTitle title="결과로 알려줘요" />
          {view.outputs.map((card, i) => (
            <BlockItem key={card.key} card={card} order={view.steps.length + i + 1} />
          ))}
        </Card>
      ) : null}
    </View>
  );
}
