/**
 * 설정 화면의 "기기 연동" 카드: 캘린더·미리알림 권한, 마지막 동기화 결과, 안드로이드 고정 알림 상태.
 * iOS에는 지울 수 없는 고정 알림이 없어 안내만 한다(잠금화면 Live Activity·위젯은 B3에서 같은
 * pin 보기를 그대로 쓴다).
 */
import { Platform, Text, View } from 'react-native';

import { Badge, Banner, Button, Card, CardTitle, Row } from '@/components/ui';
import { formatDateTime } from '@/lib/format';
import {
  refreshPinnedNotification,
  usePinnedStatus,
  type PinnedResult,
} from '@/notifications/pinned';

import { TARGET_LABEL } from '../mapping';
import {
  DEVICE_PERMISSION_LABEL,
  useDevicePermission,
  type DevicePermissionState,
} from '../permissions';
import { syncDeviceExports, useDeviceSyncStatus, type DeviceSyncResult } from '../sync';
import type { DeviceTarget } from '../types';

const tone = (state: DevicePermissionState) =>
  state === 'granted' ? 'green' : state === 'denied' ? 'red' : 'gray';

function PermissionRow({ target }: { target: DeviceTarget }) {
  const permission = useDevicePermission(target);
  return (
    <Row
      testID={`device-permission-${target}`}
      title={`${TARGET_LABEL[target]} 권한`}
      subtitle={
        target === 'calendar'
          ? "기록을 'dosirak' 캘린더에 일정으로 넣어요"
          : '기록을 미리알림으로 넣고 완료를 받아와요'
      }
      right={
        <View className="items-end gap-1">
          <Badge label={DEVICE_PERMISSION_LABEL[permission.state]} tone={tone(permission.state)} />
          {permission.state !== 'granted' && permission.state !== 'unknown' ? (
            <Button
              label={permission.state === 'denied' ? '설정 열기' : '허용'}
              small
              variant="ghost"
              onPress={() => {
                void permission.request().then((next) => {
                  if (next === 'granted') {
                    void syncDeviceExports().catch(() => undefined);
                  }
                });
              }}
            />
          ) : null}
        </View>
      }
    />
  );
}

export function syncSummary(result: DeviceSyncResult | null): string {
  if (!result) {
    return '아직 동기화하지 않았어요';
  }
  if (result.status === 'no-mappings') {
    return `연동한 컬렉션이 없어요 · ${formatDateTime(result.at)}`;
  }
  const parts = [`${formatDateTime(result.at)}`];
  const changes = result.created + result.updated + result.removed;
  parts.push(changes > 0 ? `기기 항목 ${changes}개 변경` : '바뀐 것 없음');
  if (result.doneUpdates > 0) {
    parts.push(`완료 ${result.doneUpdates}개 반영`);
  }
  if (result.failed > 0) {
    parts.push(`실패 ${result.failed}개`);
  }
  return parts.join(' · ');
}

export function pinnedSummary(result: PinnedResult | null): string {
  switch (result?.status) {
    case 'shown':
      return `고정 보기 ${result.views}개를 알림으로 보여주고 있어요`;
    case 'removed':
      return '지금은 고정할 항목이 없어요';
    case 'no-permission':
      return '알림 권한이 있어야 보여줄 수 있어요';
    default:
      return '컬렉션 보기에서 고정(pin)한 보기를 지울 수 없는 알림으로 보여줘요';
  }
}

export function DeviceSyncSettingsCard() {
  const status = useDeviceSyncStatus();
  const pinned = usePinnedStatus();
  const result = status.last;

  return (
    <Card testID="device-sync-card">
      <CardTitle title="기기 연동" />
      <PermissionRow target="calendar" />
      {Platform.OS === 'ios' ? <PermissionRow target="reminders" /> : null}
      <Row
        testID="device-sync-last"
        title="캘린더·미리알림 동기화"
        subtitle={status.error ? `동기화 실패: ${status.error}` : syncSummary(result)}
        right={
          <Button
            testID="device-sync-now"
            label="지금 동기화"
            small
            variant="secondary"
            loading={status.running}
            onPress={() => void syncDeviceExports().catch(() => undefined)}
          />
        }
      />
      {result?.status === 'synced'
        ? result.mappings.map((m) => (
            <Text
              key={m.key}
              className={`text-xs ${m.errors.length ? 'text-red-500' : 'text-gray-500'}`}
            >
              {`${m.collectionName} → ${TARGET_LABEL[m.target]}: `}
              {m.errors.length ? m.errors.join(' ') : `${m.exported}개`}
            </Text>
          ))
        : null}

      {Platform.OS === 'android' ? (
        <Row
          testID="pinned-status"
          title="고정 알림"
          subtitle={pinnedSummary(pinned)}
          right={
            <Button
              label="새로고침"
              small
              variant="ghost"
              onPress={() => void refreshPinnedNotification().catch(() => undefined)}
            />
          }
        />
      ) : null}
      {Platform.OS === 'ios' ? (
        <View className="mt-2">
          <Banner
            testID="ios-pinned-notice"
            tone="gray"
            title="iOS는 지울 수 없는 고정 알림을 지원하지 않아요"
            description="고정(pin)한 보기는 잠금화면 Live Activity와 위젯으로 보여드릴 예정이에요."
          />
        </View>
      ) : null}
    </Card>
  );
}
