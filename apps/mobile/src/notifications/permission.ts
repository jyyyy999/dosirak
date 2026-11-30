export type PermissionAction = 'granted' | 'ask' | 'open-settings';

export interface PermissionState {
  granted: boolean;
  canAskAgain: boolean;
}

/**
 * 현재 권한 상태에서 다음에 할 일을 정한다(순수 함수).
 * - 허용됨: 그대로 진행
 * - 아직 묻지 않았거나 다시 물을 수 있음: 시스템 권한 창을 띄운다
 * - 거절돼서 더는 물을 수 없음(iOS 거절, Android 두 번 거절): 설정 앱으로 안내한다
 */
export function decidePermissionAction(state: PermissionState): PermissionAction {
  if (state.granted) {
    return 'granted';
  }
  return state.canAskAgain ? 'ask' : 'open-settings';
}
