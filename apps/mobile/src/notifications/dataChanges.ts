import type { QueryClient } from '@tanstack/react-query';

/** 기록·에이전트 설정이 바뀌었다고 볼 쿼리 키 첫 요소. 변경 API가 이 키들을 무효화한다. */
const WATCHED_ROOTS = new Set(['collections', 'agents']);

/**
 * 기록(컬렉션)·에이전트 쿼리가 새로 받아질 때마다 callback을 부른다(debounceMs 동안 모아서 한 번).
 * 기록을 저장·수정·삭제하면 화면 훅이 ['collections'] 쿼리를 무효화하고 다시 받으므로,
 * 화면 코드를 고치지 않고 "기록 변경"을 알아챈다. 구독 해제 함수를 돌려준다.
 */
export function subscribeDataChanges(
  client: QueryClient,
  callback: () => void,
  debounceMs = 1500,
): () => void {
  let timer: ReturnType<typeof setTimeout> | null = null;
  const unsubscribe = client.getQueryCache().subscribe((event) => {
    if (event.type !== 'updated' || event.action.type !== 'success') {
      return;
    }
    const root = event.query.queryKey[0];
    if (typeof root !== 'string' || !WATCHED_ROOTS.has(root)) {
      return;
    }
    if (timer) {
      clearTimeout(timer);
    }
    timer = setTimeout(() => {
      timer = null;
      callback();
    }, debounceMs);
  });
  return () => {
    if (timer) {
      clearTimeout(timer);
    }
    unsubscribe();
  };
}
