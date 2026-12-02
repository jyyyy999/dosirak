import { useEffect } from 'react';
import { AppState } from 'react-native';

import { queryClient } from '@/api/queryClient';
import { subscribeDataChanges } from '@/notifications/dataChanges';

import { syncDeviceExports } from './sync';

function run(): void {
  syncDeviceExports().catch((error: unknown) => {
    // 서버·기기에 닿지 못하면 다음 기회(포그라운드 복귀, 기록 변경)에 다시 맞춘다.
    console.warn('기기 내보내기 동기화에 실패했습니다.', error);
  });
}

/**
 * 앱 시작·포그라운드 복귀·기록이나 설정 변경 때 기기 캘린더·미리알림을 맞춘다.
 * 권한 요청은 하지 않는다(설정 화면의 기기 연동 카드에서 요청). 루트 레이아웃에서 한 번 부른다.
 */
export function useDeviceSync(): void {
  useEffect(() => {
    run();
    const appState = AppState.addEventListener('change', (state) => {
      if (state === 'active') {
        run();
      }
    });
    const unsubscribe = subscribeDataChanges(queryClient, run);
    return () => {
      appState.remove();
      unsubscribe();
    };
  }, []);
}
