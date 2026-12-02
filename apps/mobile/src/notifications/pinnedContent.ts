/**
 * 고정 알림 내용(순수 로직). pin 보기 여러 개를 알림 하나로 합친다. 항목이 하나도 없으면 null(알림 제거).
 */
/** 고정 알림 data.source. 알림 계획 동기화(sync.ts)는 이 알림을 건드리지 않는다. */
export const PINNED_SOURCE = 'dosirak-pinned';

export interface PinnedViewData {
  collectionId: number;
  collectionName: string;
  viewKey: string;
  viewName: string;
  /** 보기에 들어가는 전체 항목 수(서버 기준). */
  total: number;
  /** 앞쪽 몇 개만. */
  items: { title: string; detail?: string | null }[];
}

export interface PinnedContent {
  title: string;
  body: string;
  deeplink: string;
  /** 내용이 그대로면 알림을 다시 띄우지 않으려고 쓴다. */
  hash: string;
}

/** 보기가 하나일 때와 여럿일 때 한 보기에서 보여 줄 항목 수. */
const SINGLE_VIEW_ITEMS = 5;
const MULTI_VIEW_ITEMS = 3;

function viewTitle(view: PinnedViewData): string {
  return view.viewName === view.collectionName
    ? view.viewName
    : `${view.collectionName} · ${view.viewName}`;
}

function itemLines(view: PinnedViewData, max: number): string[] {
  const shown = view.items.slice(0, max);
  const lines = shown.map(
    (item) => `• ${item.detail ? `${item.title} · ${item.detail}` : item.title}`,
  );
  const count = Math.max(view.total, view.items.length);
  if (count > shown.length) {
    lines.push(`외 ${count - shown.length}개`);
  }
  return lines;
}

function fnv1a(text: string): string {
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash.toString(16).padStart(8, '0');
}

export function buildPinnedContent(views: readonly PinnedViewData[]): PinnedContent | null {
  const active = views.filter((v) => v.total > 0 || v.items.length > 0);
  if (active.length === 0) {
    return null;
  }
  let title: string;
  let body: string;
  let deeplink: string;
  const [first] = active as [PinnedViewData, ...PinnedViewData[]];
  if (active.length === 1) {
    const count = Math.max(first.total, first.items.length);
    title = `${viewTitle(first)} ${count}개`;
    body = itemLines(first, SINGLE_VIEW_ITEMS).join('\n');
    deeplink = `dosirak://collections/${first.collectionId}?view=${encodeURIComponent(first.viewKey)}`;
  } else {
    const sum = active.reduce((acc, v) => acc + Math.max(v.total, v.items.length), 0);
    title = `고정 보기 ${active.length}개 · ${sum}개 항목`;
    body = active
      .map((v) =>
        [
          `[${viewTitle(v)}] ${Math.max(v.total, v.items.length)}개`,
          ...itemLines(v, MULTI_VIEW_ITEMS),
        ].join('\n'),
      )
      .join('\n');
    deeplink = 'dosirak://collections';
  }
  return { title, body, deeplink, hash: fnv1a(JSON.stringify([title, body, deeplink])) };
}
