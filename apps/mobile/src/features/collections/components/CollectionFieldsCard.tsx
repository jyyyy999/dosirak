/**
 * 에이전트 상세의 설정 카드: 이 에이전트가 기록하는 컬렉션과 필드 목록.
 * 필드는 현재 버전 설정(config.collections)에서 읽으므로 "말로 바꾸기" 확정·롤백 직후 바로 바뀐다.
 * 버전이 바뀌면 기록 화면 캐시(저장된 스키마·요약)도 다시 불러온다.
 */
import { useRouter } from 'expo-router';
import { Text, View } from 'react-native';

import { Card, CardTitle, LinkText } from '@/components/ui';
import type { AgentConfig } from '@/features/types';

import { useCollections, useRefreshCollectionsOnVersion } from '../queries';
import { describeField, visibleFields } from '../schema';

export function CollectionFieldsCard({
  agentId,
  config,
  versionId,
  visible = true,
}: {
  agentId: number;
  config: AgentConfig | null | undefined;
  versionId: number | null | undefined;
  /** 다른 탭에 있어도 버전 변경(롤백)을 감지하도록 마운트는 유지하고 그리기만 끈다. */
  visible?: boolean;
}) {
  const router = useRouter();
  const collections = useCollections(agentId);
  useRefreshCollectionsOnVersion(versionId);
  const specs = config?.collections ?? [];
  if (!visible || specs.length === 0) return null;

  return (
    <Card testID="collection-fields-card">
      <CardTitle title="이렇게 기록해요" />
      <View className="gap-4">
        {specs.map((spec) => {
          const stored = collections.data?.find((c) => c.key === spec.key);
          return (
            <View key={spec.key} testID={`collection-fields-${spec.key}`}>
              <View className="mb-2 flex-row items-center justify-between">
                <Text className="text-base font-semibold text-gray-900">{spec.name}</Text>
                {stored ? (
                  <LinkText
                    label="기록 보기"
                    onPress={() => router.push(`/collections/${stored.id}`)}
                  />
                ) : null}
              </View>
              <View className="gap-1.5 rounded-2xl bg-gray-50 p-3">
                {visibleFields(spec).map((field) => (
                  <View
                    key={field.key}
                    testID={`collection-field-${spec.key}-${field.key}`}
                    className="flex-row justify-between gap-3"
                  >
                    <Text className="text-sm text-gray-800">{field.label}</Text>
                    <Text className="flex-1 text-right text-sm text-gray-500">
                      {describeField(field)}
                    </Text>
                  </View>
                ))}
              </View>
            </View>
          );
        })}
      </View>
    </Card>
  );
}
