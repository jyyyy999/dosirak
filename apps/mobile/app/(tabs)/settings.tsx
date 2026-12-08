import IconAdjustments from '@tabler/icons-react-native/IconAdjustments';
import IconBell from '@tabler/icons-react-native/IconBell';
import IconBolt from '@tabler/icons-react-native/IconBolt';
import IconCloudUpload from '@tabler/icons-react-native/IconCloudUpload';
import IconSchool from '@tabler/icons-react-native/IconSchool';
import IconSparkles from '@tabler/icons-react-native/IconSparkles';
import IconToolsKitchen2 from '@tabler/icons-react-native/IconToolsKitchen2';
import { useRouter } from 'expo-router';
import { Platform, Text, View } from 'react-native';

import { API_URL } from '@/api/config';
import { GroupedScroll, IconTile, LargeTitle, ListRow, Section } from '@/components/ios';
import { ErrorView, Loading } from '@/components/ui';
import { DeviceSyncSettingsCard } from '@/features/device-sync';
import { PERMISSION_LABEL, useNotificationPermission } from '@/features/notificationPermission';
import { useBlocks, useUsageSummary } from '@/features/queries';
import { SCHOOL_ADAPTERS } from '@/features/school-import/registry';
import { lastImportText, useSchoolStatus } from '@/features/school-import/status';
import { BriefingSettingsCard, QuietHoursRow } from '@/features/today';
import { usageLabel } from '@/lib/configView';
import { formatMonth, formatWon } from '@/lib/format';
import { useQueuedItems } from '@/offline/queue';

const NUMBER = { fontVariant: ['tabular-nums' as const] };

function Value({ text }: { text: string }) {
  return (
    <Text className="text-body text-secondary" style={NUMBER}>
      {text}
    </Text>
  );
}

/** 학교 그룹: 학교마다 한 줄(연결 상태 · 마지막으로 가져온 때). 연결 끊기는 학교 화면에서. */
function SchoolSection() {
  const router = useRouter();
  const status = useSchoolStatus();
  return (
    <Section header="학교">
      {SCHOOL_ADAPTERS.map((adapter) => {
        const connected = status.data?.connected.includes(adapter.id) ?? false;
        const last = status.data?.lastImport[adapter.id];
        return (
          <ListRow
            key={adapter.id}
            testID="school-import"
            title={`${adapter.schoolName} ${adapter.systemName}`}
            subtitle={
              last
                ? `마지막으로 가져온 때 ${lastImportText(last)}`
                : connected
                  ? '연결됨'
                  : '눌러서 과제 마감을 가져와요'
            }
            left={<IconTile Icon={IconSchool} color="blue" />}
            right={<Value text={connected ? '연결됨' : '연결 안 됨'} />}
            onPress={() => router.push('/school-import')}
          />
        );
      })}
    </Section>
  );
}

/** 이번 달 AI 사용 비용(재료별). */
function UsageSection() {
  const blocks = useBlocks();
  const usage = useUsageSummary();
  if (usage.isPending || usage.isError) {
    return (
      <Section testID="usage-card" header="이번 달 AI 사용">
        <View className="px-4 py-3">
          {usage.isPending ? (
            <Loading />
          ) : (
            <ErrorView error={usage.error} onRetry={() => void usage.refetch()} />
          )}
        </View>
      </Section>
    );
  }
  const data = usage.data;
  const byBlock = [...data.by_block].sort((a, b) => b.cost_krw - a.cost_krw);
  return (
    <Section
      testID="usage-card"
      header={`${formatMonth(data.month)} AI 사용`}
      footer={
        blocks.isError
          ? '재료 이름을 불러오지 못했어요'
          : `${data.calls.toLocaleString('en-US')}회 호출 · 토큰 ${(data.total_input_tokens + data.total_output_tokens).toLocaleString('en-US')}개`
      }
    >
      <ListRow
        title="쓴 비용"
        left={<IconTile Icon={IconSparkles} color="purple" />}
        right={<Value text={formatWon(data.total_cost_krw)} />}
      />
      {byBlock.length === 0 ? (
        <ListRow title="이번 달은 AI를 쓰지 않았어요" tone="muted" />
      ) : (
        byBlock.map((b) => (
          <ListRow
            key={b.key}
            title={usageLabel(b.key, blocks.data ?? [])}
            subtitle={`${b.calls}회`}
            right={<Value text={formatWon(b.cost_krw)} />}
          />
        ))
      )}
    </Section>
  );
}

/**
 * 설정 탭: 학교 / 알림 / 연결 / 고급 / 이 기기. 줄마다 왼쪽 색 아이콘 사각형(설정 앱 스타일).
 */
export default function SettingsScreen() {
  const router = useRouter();
  const usage = useUsageSummary();
  const permission = useNotificationPermission();
  const queued = useQueuedItems();
  const canAsk = permission.state !== 'granted' && permission.state !== 'unknown';

  return (
    <View className="flex-1 bg-grouped">
      <GroupedScroll refreshing={usage.isRefetching} onRefresh={() => void usage.refetch()}>
        <LargeTitle title="설정" />

        <SchoolSection />

        <Section
          header="알림"
          footer={
            permission.state === 'open-settings'
              ? '휴대폰 설정에서 dosirak 알림을 허용해 주세요'
              : '수업·과제 알림과 브리핑에 필요해요'
          }
        >
          <ListRow
            testID="notification-permission"
            title="알림 받기"
            left={<IconTile Icon={IconBell} color="pink" />}
            right={<Value text={PERMISSION_LABEL[permission.state]} />}
            accessibilityLabel={`알림 받기 ${PERMISSION_LABEL[permission.state]}`}
            onPress={canAsk ? () => void permission.request() : undefined}
          />
          <QuietHoursRow />
        </Section>

        <BriefingSettingsCard header="아침 브리핑" />

        <DeviceSyncSettingsCard>
          <ListRow
            title={Platform.OS === 'ios' ? 'iOS 단축어' : '결제 문자 공유하기'}
            subtitle={
              Platform.OS === 'ios'
                ? '결제 문자를 받으면 단축어가 지출로 보내요'
                : '문자 앱에서 공유 → dosirak을 고르면 결제 문자 화면이 열려요'
            }
            left={<IconTile Icon={IconBolt} color="indigo" />}
            onPress={() => router.push('/settings/shortcuts')}
          />
        </DeviceSyncSettingsCard>

        <Section header="고급">
          <ListRow
            testID="open-agents"
            title="알림 직접 만들기"
            subtitle="재료를 골라 알림을 조립해요"
            left={<IconTile Icon={IconAdjustments} color="gray" />}
            onPress={() => router.push('/agents')}
          />
          <ListRow
            testID="open-lunchboxes"
            title="도시락"
            subtitle="반찬을 도시락에 담고 정리해요"
            left={<IconTile Icon={IconToolsKitchen2} color="brown" />}
            onPress={() => router.push('/lunchboxes')}
          />
        </Section>

        <UsageSection />

        <Section
          header="이 기기"
          footer="연결이 끊기면 서버에서 받은 기기 코드로 이전 기록에 다시 연결할 수 있어요."
        >
          <ListRow
            title="보내지 못한 입력"
            subtitle="오프라인일 때 저장한 입력은 연결되면 자동으로 보내요"
            left={<IconTile Icon={IconCloudUpload} color="teal" />}
            right={<Value text={`${queued.length}건`} />}
          />
          <ListRow title="서버" subtitle={API_URL} />
        </Section>
      </GroupedScroll>
    </View>
  );
}
