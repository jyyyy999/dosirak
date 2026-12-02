/**
 * 컬렉션 보기(views) 중 pin=true인 것을 읽는다.
 *
 * TODO(b1a): 보기 스키마(CollectionSpec.views)와 보기 기록 API는 B1a가 만든다. 서버 OpenAPI에 생기면
 * 아래 타입을 Schemas에서 가져오고 엔드포인트 경로를 맞춘다. 지금 가정한 계약:
 * - `GET /collections` 응답의 `spec.views: [{key, name, pin?: boolean, ...}]`
 * - `GET /collections/{id}/views/{key}/records?limit=N` → `{items: RecordOut[], total: number}`
 *   (보기의 필터·정렬은 서버가 적용한다. 폰은 보기 정의를 해석하지 않는다.)
 * 엔드포인트가 아직 없으면(404) 그 보기는 건너뛴다(잘못된 내용을 고정해 두지 않으려고).
 *
 * B3(iOS Live Activity·위젯)도 같은 pin 보기를 그대로 쓴다: loadPinnedViews()의 결과를
 * buildPinnedContent()와 같은 방식으로 요약해 보여 주면 된다.
 */
import { ApiError, apiFetch } from '@/api/client';
import { listCollections } from '@/features/collections/api';
import { recordView } from '@/features/collections/schema';
import type { Collection, RecordOut } from '@/features/collections/types';

import type { PinnedViewData } from './pinnedContent';

export interface CollectionViewSpec {
  key: string;
  name: string;
  pin?: boolean | null;
}

/** 보기 기록 응답(B1a 가정). */
interface ViewRecordsOut {
  items: RecordOut[];
  total: number;
}

const ITEMS_PER_VIEW = 5;

/** 컬렉션 스키마에서 pin=true 보기만. 모양이 틀린 항목은 무시한다. */
export function pinnedViewsOf(
  collection: Pick<Collection, 'spec' | 'archived'>,
): CollectionViewSpec[] {
  if (collection.archived) {
    return [];
  }
  const views = (collection.spec as { views?: unknown }).views;
  if (!Array.isArray(views)) {
    return [];
  }
  return views.filter(
    (v): v is CollectionViewSpec =>
      typeof v === 'object' &&
      v !== null &&
      typeof (v as CollectionViewSpec).key === 'string' &&
      typeof (v as CollectionViewSpec).name === 'string' &&
      (v as CollectionViewSpec).pin === true,
  );
}

async function fetchViewRecords(
  collectionId: number,
  viewKey: string,
): Promise<ViewRecordsOut | null> {
  try {
    return await apiFetch<ViewRecordsOut>(
      `/collections/${collectionId}/views/${encodeURIComponent(viewKey)}/records?limit=${ITEMS_PER_VIEW}`,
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
      const out = await fetchViewRecords(c.id, view.key);
      if (!out) {
        return null;
      }
      const data: PinnedViewData = {
        collectionId: c.id,
        collectionName: c.name,
        viewKey: view.key,
        viewName: view.name,
        total: out.total,
        items: out.items.map((record) => {
          const row = recordView(c.spec, record);
          return { title: row.title, detail: row.subtitle };
        }),
      };
      return data;
    }),
  );
  return results.filter((r): r is PinnedViewData => r !== null);
}
