/** 학교에서 과제 가져오기: 학교 선택과 학교 연결 끊기. */
import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useState } from 'react';
import IconSchool from '@tabler/icons-react-native/IconSchool';
import { Alert } from 'react-native';

import { GroupedScroll, IconTile, ListRow, Section } from '@/components/ios';
import {
  getConnectedSchools,
  markSchoolDisconnected,
  SCHOOL_ADAPTERS,
  SchoolDisconnect,
  useRefreshSchoolStatus,
  type SchoolAdapter,
} from '@/features/school-import';

export default function SchoolImportListScreen() {
  const router = useRouter();
  const refreshStatus = useRefreshSchoolStatus();
  const [disconnecting, setDisconnecting] = useState<SchoolAdapter | null>(null);
  // 이 폰에서 학교 화면을 읽은 적이 있는 학교만 "연결 끊기"를 보여준다.
  const [connected, setConnected] = useState<string[]>([]);
  useFocusEffect(
    useCallback(() => {
      let alive = true;
      void getConnectedSchools().then((ids) => {
        if (alive) setConnected(ids);
      });
      return () => {
        alive = false;
      };
    }, []),
  );
  const connectedAdapters = SCHOOL_ADAPTERS.filter((adapter) => connected.includes(adapter.id));

  const confirmDisconnect = (adapter: SchoolAdapter) =>
    Alert.alert('학교 연결을 끊을까요?', '다음에 가져올 때 학교 화면에서 다시 로그인해요.', [
      { text: '취소', style: 'cancel' },
      { text: '연결 끊기', style: 'destructive', onPress: () => setDisconnecting(adapter) },
    ]);

  return (
    <GroupedScroll>
      <Section
        header="학교 고르기"
        footer="dosirak은 비밀번호를 보지 않아요. 학교 화면에서 직접 로그인하면 일정 목록만 이 폰에서 읽고, 고른 과제만 저장해요."
      >
        {SCHOOL_ADAPTERS.map((adapter) => (
          <ListRow
            key={adapter.id}
            testID={`school-${adapter.id}`}
            title={`${adapter.schoolName} ${adapter.systemName}`}
            subtitle="이번 달과 다음 달 과제 마감을 가져와요"
            left={<IconTile Icon={IconSchool} color="blue" />}
            onPress={() =>
              router.push({ pathname: '/school-import/[id]', params: { id: adapter.id } })
            }
          />
        ))}
      </Section>
      {connectedAdapters.length > 0 ? (
        <Section footer="로그인이 남아 있으면 다음 가져오기 때 바로 읽어요. 연결을 끊으면 이 폰의 학교 로그인이 지워져요.">
          {connectedAdapters.map((adapter) => (
            <ListRow
              key={adapter.id}
              testID={`disconnect-${adapter.id}`}
              title={
                disconnecting?.id === adapter.id ? '끊는 중…' : `${adapter.schoolName} 연결 끊기`
              }
              tone="danger"
              disabled={disconnecting !== null}
              onPress={() => confirmDisconnect(adapter)}
            />
          ))}
        </Section>
      ) : null}
      {disconnecting ? (
        <SchoolDisconnect
          adapter={disconnecting}
          onDone={() => {
            const id = disconnecting.id;
            setDisconnecting(null);
            setConnected((ids) => ids.filter((v) => v !== id));
            void markSchoolDisconnected(id).then(refreshStatus);
            Alert.alert('학교 연결을 끊었어요');
          }}
        />
      ) : null}
    </GroupedScroll>
  );
}
