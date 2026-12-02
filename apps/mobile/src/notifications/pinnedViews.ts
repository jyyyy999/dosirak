/**
 * 컬렉션 보기(views) 중 pin=true인 것을 읽는다(B1a: CollectionSpec.views, GET /collections/{id}/views/{key}).
 * 보기의 조건·정렬·개수 제한은 서버가 적용한다. 폰은 보기 정의를 해석하지 않는다.
 *
 * B3(iOS Live Activity·위젯)도 같은 pin 보기를 그대로 쓴다: loadPinnedViews()의 결과를
 * buildPinnedContent()와 같은 방식으로 요약해 보여 주면 된다.
 */
import { ApiError, apiFetch, type Schemas } from '@/api/client';
import { listCollections } from '@/features/collections/api';
import { recordView } from '@/features/collections/schema';
import type { Collection, RecordPage } from '@/features/collections/types';

import type { PinnedViewData } from './pinnedContent';

export type CollectionViewSpec = Schemas['CollectionViewSpec'];

/** 알림에 넘길 앞쪽 항목 수(보여 주는 개수는 pinnedContent.ts가 정한다). */
const ITEMS_PER_VIEW = 5;

/** 보관되지 않은 컬렉션의 pin=true 보기. */
export function pinnedViewsOf(
  collection: Pick<Collection, 'spec' | 'archived'>,
): CollectionViewSpec[] {
  if (collection.archived) {
    return [];
  }
  return (collection.spec.views ?? []).filter((view) => view.pin);
}

/** 보기 결과. 그사이 보기가 지워졌으면(404) null. */
async function fetchView(collectionId: number, viewKey: string): Promise<RecordPage | null> {
  try {
    return await apiFetch<RecordPage>(
      `/collections/${collectionId}/views/${encodeURIComponent(viewKey)}`,
    );
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      return null;
    }
    throw error;
  }
}

/** 모든 컬렉션의 pin 보기와 그 항목. */
export async function loadPinnedViews(): Promise<PinnedViewData[]> {
  const collections = await listCollections();
  const targets = collections.flatMap((c) => pinnedViewsOf(c).map((view) => ({ c, view })));
  const results = await Promise.all(
    targets.map(async ({ c, view }) => {
      const page = await fetchView(c.id, view.key);
      if (!page) {
        return null;
      }
      const data: PinnedViewData = {
        collectionId: c.id,
        collectionName: c.name,
        viewKey: view.key,
        viewName: view.label,
        total: page.total,
        items: page.items.slice(0, ITEMS_PER_VIEW).map((record) => {
          const row = recordView(c.spec, record);
          return { title: row.title, detail: row.subtitle };
        }),
      };
      return data;
    }),
  );
  return results.filter((r): r is PinnedViewData => r !== null);
}
