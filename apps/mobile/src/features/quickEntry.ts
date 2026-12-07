/**
 * "새로 적기"(탭 바 ＋, 오늘 입력 알약)가 여는 곳. 새 화면을 만들지 않고 기존 빠른 입력
 * (기록 추가 화면의 한 줄 입력)으로 보낸다.
 * - 적을 수 있는 기록이 하나뿐이면 바로 그 기록의 추가 화면
 * - 여럿이거나 아직 없으면 내 기록 목록(고른 기록 화면에도 한 줄 입력이 있다)
 */
import { useRouter, type Href } from 'expo-router';
import { useCallback } from 'react';

import { useCollections } from '@/features/collections/queries';

export function quickEntryHref(
  collections: readonly { id: number; archived: boolean }[] | undefined,
): string {
  const writable = (collections ?? []).filter((c) => !c.archived);
  const only = writable.length === 1 ? writable[0] : undefined;
  return only ? `/collections/${only.id}/new` : '/collections';
}

export function useOpenQuickEntry(): () => void {
  const router = useRouter();
  const collections = useCollections();
  const data = collections.data;
  return useCallback(() => router.push(quickEntryHref(data) as Href), [router, data]);
}
