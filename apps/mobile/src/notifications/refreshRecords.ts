import { syncPinnedViews } from './pinned';
import { syncNotifications } from './sync';

let refresh = Promise.resolve();

/** 변경이 겹쳐도 이전 응답이 최신 고정 보기·예약을 덮어쓰지 않도록 순서대로 동기화한다. */
export function refreshRecordNotifications(): void {
  refresh = refresh.then(async () => {
    const results = await Promise.allSettled([syncNotifications(), syncPinnedViews()]);
    for (const result of results) {
      if (result.status === 'rejected')
        console.warn('기록 알림 동기화에 실패했습니다.', result.reason);
    }
  });
}
