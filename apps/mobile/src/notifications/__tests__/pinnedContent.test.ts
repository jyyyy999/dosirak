import { buildPinnedContent, type PinnedViewData } from '../pinnedContent';

function view(overrides: Partial<PinnedViewData> = {}): PinnedViewData {
  return {
    collectionId: 7,
    collectionName: '할 일',
    viewKey: 'today',
    viewName: '오늘 할 일',
    total: 2,
    items: [{ title: '장보기', detail: '18:00' }, { title: '빨래' }],
    ...overrides,
  };
}

describe('buildPinnedContent', () => {
  it('항목이 하나도 없으면 null(알림 제거)', () => {
    expect(buildPinnedContent([])).toBeNull();
    expect(buildPinnedContent([view({ total: 0, items: [] })])).toBeNull();
  });

  it('보기가 하나면 그 보기의 항목을 보여주고 보기 화면으로 연결한다', () => {
    const content = buildPinnedContent([view()]);
    expect(content).toMatchObject({
      title: '할 일 · 오늘 할 일 2개',
      body: '• 장보기 · 18:00\n• 빨래',
      deeplink: 'dosirak://collections/7?view=today',
    });
  });

  it('보여주지 못한 항목 수를 "외 N개"로 알린다', () => {
    const items = Array.from({ length: 5 }, (_, i) => ({ title: `항목 ${i + 1}` }));
    const content = buildPinnedContent([view({ total: 9, items })]);
    expect(content?.body.split('\n')).toHaveLength(6);
    expect(content?.body).toContain('외 4개');
  });

  it('보기가 여러 개면 알림 하나로 합친다(빈 보기는 뺀다)', () => {
    const content = buildPinnedContent([
      view(),
      view({
        collectionId: 8,
        collectionName: '약',
        viewKey: 'left',
        viewName: '약',
        total: 1,
        items: [{ title: '비타민' }],
      }),
      view({ viewKey: 'empty', viewName: '빈 보기', total: 0, items: [] }),
    ]);
    expect(content?.title).toBe('고정 보기 2개 · 3개 항목');
    expect(content?.body).toBe(
      '[할 일 · 오늘 할 일] 2개\n• 장보기 · 18:00\n• 빨래\n[약] 1개\n• 비타민',
    );
    expect(content?.deeplink).toBe('dosirak://collections');
  });

  it('내용이 같으면 해시가 같다', () => {
    expect(buildPinnedContent([view()])?.hash).toBe(buildPinnedContent([view()])?.hash);
    expect(buildPinnedContent([view()])?.hash).not.toBe(
      buildPinnedContent([view({ items: [{ title: '다른 것' }] })])?.hash,
    );
  });
});
