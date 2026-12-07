/**
 * 설정 화면의 "연결" 그룹: 캘린더·미리알림 권한, 마지막 동기화 결과, 안드로이드 고정 알림 상태.
 * iOS에는 지울 수 없는 고정 알림이 없어 안내만 한다(잠금화면 Live Activity·위젯은 B3에서 같은
 * pin 보기를 그대로 쓴다).
 */
import IconBell from '@tabler/icons-react-native/IconBell';
import IconCalendar from '@tabler/icons-react-native/IconCalendar';
import type { ReactNode } from 'react';
import { Platform, Text } from 'react-native';

import { IconTile, ListRow, Section } from '@/components/ios';
import { formatDateTime } from '@/lib/format';
import {
  refreshPinnedNotification,
  usePinnedStatus,
  type PinnedResult,
} from '@/notifications/pinned';

import { TARGET_LABEL } from '../mapping';
import { DEVICE_PERMISSION_LABEL, useDevicePermission } from '../permissions';
import { syncDeviceExports, useDeviceSyncStatus, type DeviceSyncResult } from '../sync';
import type { DeviceTarget } from '../types';

function PermissionRow({ target }: { target: DeviceTarget }) {
  const permission = useDevicePermission(target);
  const needsAsk = permission.state !== 'granted' && permission.state !== 'unknown';
  return (
    <ListRow
      testID={`device-permission-${target}`}
      title={target === 'calendar' ? '폰 캘린더' : '미리알림'}
      subtitle={
        target === 'calendar'
          ? "기록을 'dosirak' 캘린더에 일정으로 넣어요"
          : '기록을 미리알림으로 넣고 완료를 받아와요'
      }
      left={
        <IconTile
          Icon={target === 'calendar' ? IconCalendar : IconBell}
          color={target === 'calendar' ? 'orange' : 'indigo'}
        />
      }
      right={
        <Text className="text-body text-secondary">
          {DEVICE_PERMISSION_LABEL[permission.state]}
        </Text>
      }
      accessibilityLabel={`${TARGET_LABEL[target]} 권한 ${DEVICE_PERMISSION_LABEL[permission.state]}`}
      // 허용 전이면 눌러서 권한을 묻고, 거부면 설정을 연다.
      onPress={
        needsAsk
          ? () => {
              void permission.request().then((next) => {
                if (next === 'granted') {
                  void syncDeviceExports().catch(() => undefined);
                }
              });
            }
          : undefined
      }
      chevron={false}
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

/**
 * 설정 > 연결 그룹: 폰 캘린더·미리알림 권한, 지금 동기화, 안드로이드 고정 알림.
 * children은 같은 그룹 아래에 붙는 줄(예: iOS 단축어).
 */
export function DeviceSyncSettingsCard({ children }: { children?: ReactNode }) {
  const status = useDeviceSyncStatus();
  const pinned = usePinnedStatus();
  const result = status.last;
  const mappingLines =
    result?.status === 'synced'
      ? result.mappings.map(
          (m) =>
            `${m.collectionName} → ${TARGET_LABEL[m.target]}: ` +
            (m.errors.length ? m.errors.join(' ') : `${m.exported}개`),
        )
      : [];
  const footer = [
    status.error ? `동기화 실패: ${status.error}` : syncSummary(result),
    ...mappingLines,
    Platform.OS === 'ios'
      ? 'iOS는 지울 수 없는 고정 알림이 없어요. 고정한 보기는 잠금화면 위젯으로 보여드릴 예정이에요.'
      : null,
  ]
    .filter(Boolean)
    .join('\n');

  return (
    <Section testID="device-sync-card" header="연결" footer={footer}>
      <PermissionRow target="calendar" />
      {Platform.OS === 'ios' ? <PermissionRow target="reminders" /> : null}
      <ListRow
        testID="device-sync-now"
        title={status.running ? '동기화 중…' : '캘린더·미리알림 지금 동기화'}
        tone="accent"
        disabled={status.running}
        onPress={() => void syncDeviceExports().catch(() => undefined)}
      />
      {Platform.OS === 'android' ? (
        <ListRow
          testID="pinned-status"
          title="고정 알림"
          subtitle={pinnedSummary(pinned)}
          onPress={() => void refreshPinnedNotification().catch(() => undefined)}
        />
      ) : null}
      {children}
    </Section>
  );
}
