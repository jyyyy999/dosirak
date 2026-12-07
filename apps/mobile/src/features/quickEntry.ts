/**
 * "새로 적기"(탭 바 ＋, 오늘 입력 알약)가 여는 곳. 새 화면을 만들지 않고 기존 빠른 입력
 * (기록 추가 화면의 한 줄 입력)으로 보낸다.
 * - 적을 수 있는 기록이 하나뿐이면 바로 그 기록의 추가 화면
 * - 여럿이거나 아직 없으면 내 기록 목록(고른 기록 화면에도 한 줄 입력이 있다)
 * - 글을 함께 넘기면 ?text=로 붙여 입력창을 채운다
 */
import { useRouter, type Href } from 'expo-router';
import { useCallback } from 'react';

import { useCollections } from '@/features/collections/queries';

export function quickEntryHref(
  collections: readonly { id: number; archived: boolean }[] | undefined,
  text?: string,
): string {
  const writable = (collections ?? []).filter((c) => !c.archived);
  const only = writable.length === 1 ? writable[0] : undefined;
  const base = only ? `/collections/${only.id}/new` : '/collections';
  return text ? `${base}?text=${encodeURIComponent(text)}` : base;
}

/**
 * 새로 적기를 연다. 글(예시 문장 등)을 넘기면 입력창에 채워서 연다.
 * 버튼 onPress에 바로 넘겨도 되게 문자열이 아닌 값(누름 이벤트)은 무시한다.
 */
export function useOpenQuickEntry(): (text?: unknown) => void {
  const router = useRouter();
  const collections = useCollections();
  const data = collections.data;
  return useCallback(
    (text?: unknown) =>
      router.push(quickEntryHref(data, typeof text === 'string' ? text : undefined) as Href),
    [router, data],
  );
}
