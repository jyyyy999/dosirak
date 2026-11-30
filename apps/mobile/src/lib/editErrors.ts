import { ApiError } from '@/api/client';
import { errorMessage } from '@/features/api';

/** 편집 확정 오류를 사용자 문구로. 409(기준 버전 바뀜)·410(만료)은 다시 시도하도록 안내한다. */
export function confirmErrorMessage(error: unknown): { title: string; message: string } {
  if (error instanceof ApiError && error.status === 409) {
    return { title: '설정이 바뀌었어요', message: '그사이 설정이 바뀌었어요. 다시 시도해 주세요.' };
  }
  if (error instanceof ApiError && error.status === 410) {
    return { title: '수정안이 만료됐어요', message: '30분이 지나 만료됐어요. 다시 시도해 주세요.' };
  }
  return { title: '적용하지 못했어요', message: errorMessage(error) };
}
