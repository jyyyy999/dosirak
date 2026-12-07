import { QueryClient } from '@tanstack/react-query';

import { ApiError } from './error';

export const deviceAuthKey = ['auth', 'device'] as const;
/** 기기 연결이 끊긴 이유('missing' | 'rejected'). null/없음이면 정상. */
export const deviceLostKey = ['auth', 'lost'] as const;

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // 4xx는 재시도해도 같은 결과라 바로 실패시킨다.
      retry: (failureCount, error) =>
        !(error instanceof ApiError && error.status < 500) && failureCount < 2,
    },
  },
});
