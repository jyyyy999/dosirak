/** 학교에서 과제 가져오기: 학교 선택과 학교 연결 끊기. */
import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert, Text } from 'react-native';

import { Banner, Button, Card, CardTitle, Row, Screen } from '@/components/ui';
import { SCHOOL_ADAPTERS, SchoolDisconnect, type SchoolAdapter } from '@/features/school-import';

export default function SchoolImportListScreen() {
  const router = useRouter();
  const [disconnecting, setDisconnecting] = useState<SchoolAdapter | null>(null);

  const confirmDisconnect = (adapter: SchoolAdapter) =>
    Alert.alert('학교 연결을 끊을까요?', '다음에 가져올 때 학교 화면에서 다시 로그인해요.', [
      { text: '취소', style: 'cancel' },
      { text: '연결 끊기', style: 'destructive', onPress: () => setDisconnecting(adapter) },
    ]);

  return (
    <Screen edges={[]}>
      <Banner
        title="학교 화면에서 직접 로그인해요"
        description="dosirak은 비밀번호를 보지 않아요. 로그인한 화면의 일정 목록만 이 폰에서 읽고, 고른 과제만 저장해요."
      />
      <Card>
        <CardTitle title="학교 고르기" />
        {SCHOOL_ADAPTERS.map((adapter) => (
          <Row
            key={adapter.id}
            testID={`school-${adapter.id}`}
            title={`${adapter.schoolName} ${adapter.systemName}`}
            subtitle="이번 달과 다음 달 과제 마감을 가져와요"
            onPress={() =>
              router.push({ pathname: '/school-import/[id]', params: { id: adapter.id } })
            }
            right={<Text className="text-xl text-gray-300">›</Text>}
          />
        ))}
      </Card>
      <Card>
        <CardTitle title="학교 연결" />
        <Text className="mb-3 text-sm text-gray-500">
          로그인이 남아 있으면 다음 가져오기 때 바로 읽어요. 연결을 끊으면 이 폰의 학교 로그인이
          지워져요.
        </Text>
        {SCHOOL_ADAPTERS.map((adapter) => (
          <Button
            key={adapter.id}
            testID={`disconnect-${adapter.id}`}
            label={
              disconnecting?.id === adapter.id ? '끊는 중…' : `${adapter.schoolName} 연결 끊기`
            }
            variant="secondary"
            disabled={disconnecting !== null}
            onPress={() => confirmDisconnect(adapter)}
          />
        ))}
      </Card>
      {disconnecting ? (
        <SchoolDisconnect
          adapter={disconnecting}
          onDone={() => {
            setDisconnecting(null);
            Alert.alert('학교 연결을 끊었어요');
          }}
        />
      ) : null}
    </Screen>
  );
}
