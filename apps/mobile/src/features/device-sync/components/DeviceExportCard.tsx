/**
 * 에이전트 상세의 "기기 연동" 카드: 컬렉션마다 폰 캘린더·미리알림 내보내기 매핑을 보여 주고 고친다.
 * 매핑은 현재 버전 설정(outputs의 device_export)에서 읽는다. 어떤 컬렉션이든 같은 화면이다.
 */
import { useState } from 'react';
import { Platform, Text, View } from 'react-native';

import { Button, Card, CardTitle } from '@/components/ui';
import type { AgentConfig } from '@/features/types';

import {
  describeMapping,
  mappingForCollection,
  supportedTargets,
  validateMapping,
  type DevicePlatform,
} from '../mapping';
import { useDeviceSyncStatus } from '../sync';
import { MappingEditor } from './MappingEditor';

export function DeviceExportCard({
  agentId,
  config,
  visible = true,
}: {
  agentId: number;
  config: AgentConfig | null | undefined;
  visible?: boolean;
}) {
  const platform = Platform.OS as DevicePlatform;
  const [editing, setEditing] = useState<string | null>(null);
  const status = useDeviceSyncStatus();
  const specs = config?.collections ?? [];
  if (!visible || !config || specs.length === 0 || supportedTargets(platform).length === 0) {
    return null;
  }
  const exported = (collectionKey: string) => {
    if (status.last?.status !== 'synced') {
      return null;
    }
    return status.last.mappings.find(
      (m) => m.agentId === agentId && m.collectionKey === collectionKey,
    );
  };

  return (
    <Card testID="device-export-card">
      <CardTitle title="기기 연동" />
      <View className="gap-4">
        {specs.map((spec) => {
          const mapping = mappingForCollection(config, spec.key);
          const errors = mapping ? validateMapping(mapping, spec, platform) : [];
          const sync = mapping ? exported(spec.key) : null;
          return (
            <View key={spec.key} testID={`device-export-${spec.key}`}>
              <View className="flex-row items-center justify-between gap-3">
                <View className="flex-1">
                  <Text className="text-base font-semibold text-gray-900">{spec.name}</Text>
                  <Text className="mt-0.5 text-sm text-gray-500">
                    {mapping ? describeMapping(mapping, spec) : '폰으로 내보내지 않아요'}
                  </Text>
                  {sync && sync.errors.length === 0 ? (
                    <Text className="mt-0.5 text-xs text-gray-400">기기에 {sync.exported}개</Text>
                  ) : null}
                  {[...errors, ...(sync?.errors ?? [])].map((e) => (
                    <Text key={e} className="mt-0.5 text-xs text-red-500">
                      {e}
                    </Text>
                  ))}
                </View>
                {editing !== spec.key ? (
                  <Button
                    testID={`device-export-edit-${spec.key}`}
                    label={mapping ? '바꾸기' : '연동하기'}
                    variant="secondary"
                    small
                    onPress={() => setEditing(spec.key)}
                  />
                ) : null}
              </View>
              {editing === spec.key ? (
                <View className="mt-3 rounded-2xl bg-gray-50 p-3">
                  <MappingEditor
                    agentId={agentId}
                    config={config}
                    spec={spec}
                    initial={mapping}
                    onClose={() => setEditing(null)}
                  />
                </View>
              ) : null}
            </View>
          );
        })}
      </View>
      <Text className="mt-3 text-xs text-gray-400">
        {"'dosirak' 캘린더에만 써요. 말로 바꾸기에서 “할 일을 캘린더로 내보내줘”처럼 말해도 돼요."}
      </Text>
    </Card>
  );
}
