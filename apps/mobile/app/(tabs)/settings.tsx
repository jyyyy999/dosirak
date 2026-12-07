import { useRouter } from 'expo-router';
import { Platform, Text, View } from 'react-native';

import { API_URL } from '@/api/config';
import {
  Badge,
  BigAmount,
  Button,
  Card,
  CardTitle,
  Empty,
  ErrorView,
  Header,
  Loading,
  Row,
  Screen,
} from '@/components/ui';
import { DeviceSyncSettingsCard } from '@/features/device-sync';
import { PERMISSION_LABEL, useNotificationPermission } from '@/features/notificationPermission';
import { BriefingSettingsCard } from '@/features/today';
import { useBlocks, useUsageSummary } from '@/features/queries';
import { blockLabel } from '@/lib/configView';
import { formatMonth, formatWon } from '@/lib/format';
import { useQueuedItems } from '@/offline/queue';

export default function SettingsScreen() {
  const router = useRouter();
  const blocks = useBlocks();
  const usage = useUsageSummary();
  const permission = useNotificationPermission();
  const queued = useQueuedItems();

  const byBlock = [...(usage.data?.by_block ?? [])].sort((a, b) => b.cost_krw - a.cost_krw);

  return (
    <Screen refreshing={usage.isRefetching} onRefresh={() => void usage.refetch()}>
      <Header title="설정" />

      <Card>
        <Row
          testID="open-lunchboxes"
          title="도시락"
          subtitle="반찬을 도시락에 담고 정리해요"
          onPress={() => router.push('/lunchboxes')}
          right={<Text className="text-xl text-gray-300">›</Text>}
        />
      </Card>

      <Card testID="usage-card">
        {usage.isPending ? (
          <Loading />
        ) : usage.isError ? (
          <ErrorView error={usage.error} onRetry={() => void usage.refetch()} />
        ) : (
          <>
            <BigAmount
              label={`${formatMonth(usage.data.month)} AI 사용 비용`}
              value={formatWon(usage.data.total_cost_krw)}
              sub={`${usage.data.calls.toLocaleString('en-US')}회 호출 · 토큰 ${(usage.data.total_input_tokens + usage.data.total_output_tokens).toLocaleString('en-US')}개`}
            />
            <View className="mt-4">
              <Text className="mb-1 text-sm font-semibold text-gray-500">재료별</Text>
              {blocks.isError ? (
                <ErrorView error={blocks.error} onRetry={() => void blocks.refetch()} />
              ) : byBlock.length === 0 ? (
                <Empty title="이번 달은 AI를 쓰지 않았어요" />
              ) : (
                byBlock.map((b) => (
                  <Row
                    key={b.key}
                    title={blockLabel(b.key, blocks.data ?? [])}
                    subtitle={`${b.calls}회`}
                    right={
                      <Text className="font-semibold text-gray-900">{formatWon(b.cost_krw)}</Text>
                    }
                  />
                ))
              )}
            </View>
          </>
        )}
      </Card>

      <Card>
        <CardTitle title="알림" />
        <Row
          testID="notification-permission"
          title="알림 권한"
          subtitle="수업·과제 알림과 리포트 푸시에 필요해요"
          right={
            <Badge
              label={PERMISSION_LABEL[permission.state]}
              tone={
                permission.state === 'granted'
                  ? 'green'
                  : permission.state === 'open-settings'
                    ? 'red'
                    : 'gray'
              }
            />
          }
        />
        {permission.state !== 'granted' && permission.state !== 'unknown' ? (
          <Button
            label={permission.state === 'open-settings' ? '설정에서 허용하기' : '알림 허용하기'}
            small
            onPress={() => void permission.request()}
          />
        ) : null}
      </Card>

      <BriefingSettingsCard />

      <DeviceSyncSettingsCard />

      <Card>
        <CardTitle title="입력 자동화" />
        <Row
          testID="school-import"
          title="학교에서 과제 가져오기"
          subtitle="학교 사이트에 직접 로그인하면 과제 마감을 읽어 와요"
          onPress={() => router.push('/school-import')}
          right={<Text className="text-xl text-gray-300">›</Text>}
        />
        <Row
          title={Platform.OS === 'ios' ? 'iOS 단축어로 결제 문자 자동 입력' : '결제 문자 공유하기'}
          subtitle={
            Platform.OS === 'ios'
              ? '문자를 받으면 단축어가 가계부로 보내요'
              : '문자 앱에서 공유 → dosirak을 고르면 붙여넣기 화면이 열려요'
          }
          onPress={() => router.push('/settings/shortcuts')}
          right={<Text className="text-xl text-gray-300">›</Text>}
        />
        <Row
          title="보내지 못한 입력"
          subtitle="오프라인일 때 저장한 입력은 연결되면 자동으로 보내요"
          right={<Text className="font-semibold text-gray-900">{queued.length}건</Text>}
        />
      </Card>

      <Card>
        <CardTitle title="앱 정보" />
        <Row title="서버" subtitle={API_URL} />
      </Card>
    </Screen>
  );
}
