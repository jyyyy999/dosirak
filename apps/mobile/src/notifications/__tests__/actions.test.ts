import {
  ACTION_CATEGORY_PREFIX,
  buttonsForData,
  categoriesForPlan,
  categoryIdForActions,
  decideResponse,
  MAX_ACTION_BUTTONS,
} from '../actions';
import type { PlanAction, PlanItem } from '../types';

const DONE: PlanAction = {
  id: 'done',
  label: '먹었어요',
  record: { collection: 'meds', data: { taken: true } },
};
const SKIP: PlanAction = { id: 'skip', label: '건너뛰기' };

function reminder(id: string, actions: PlanAction[] | null): PlanItem {
  return {
    plan_id: id,
    fire_at: '2026-12-01T00:00:00Z',
    title: '약',
    body: '',
    deeplink: 'dosirak://collections/3/new',
    kind: 'reminder',
    agent_id: 3,
    actions,
  };
}

describe('categoryIdForActions', () => {
  it('버튼이 없으면 카테고리를 만들지 않는다', () => {
    expect(categoryIdForActions(null)).toBeNull();
    expect(categoryIdForActions(undefined)).toBeNull();
    expect(categoryIdForActions([])).toBeNull();
    expect(categoryIdForActions([{ id: 'x', label: '   ' }])).toBeNull();
  });

  it('같은 구성이면 같은 id, 기록 내용이 달라도 버튼이 같으면 같은 id', () => {
    const first = categoryIdForActions([DONE, SKIP]);
    expect(first).toMatch(new RegExp(`^${ACTION_CATEGORY_PREFIX.replace('.', '\\.')}[0-9a-f]{8}$`));
    expect(categoryIdForActions([{ ...DONE, record: null }, SKIP])).toBe(first);
  });

  it('버튼 id·문구·순서가 달라지면 다른 id', () => {
    const base = categoryIdForActions([DONE, SKIP]);
    expect(categoryIdForActions([SKIP, DONE])).not.toBe(base);
    expect(categoryIdForActions([{ ...DONE, label: '복용 완료' }, SKIP])).not.toBe(base);
    expect(categoryIdForActions([{ ...DONE, id: 'ok' }, SKIP])).not.toBe(base);
    expect(categoryIdForActions([DONE])).not.toBe(base);
  });

  it(`버튼은 ${MAX_ACTION_BUTTONS}개까지만 쓰고 중복 id는 건너뛴다`, () => {
    const many = ['a', 'b', 'c', 'd'].map((id) => ({ id, label: id }));
    expect(buttonsForData(reminder('r', many))).toHaveLength(MAX_ACTION_BUTTONS);
    expect(buttonsForData(reminder('r', [DONE, { ...SKIP, id: 'done' }]))).toEqual([
      { id: 'done', label: '먹었어요' },
    ]);
  });

  it('한국어 문구로도 id가 안정적이다', () => {
    expect(categoryIdForActions([DONE])).toBe(categoryIdForActions([{ ...DONE }]));
  });
});

describe('categoriesForPlan', () => {
  it('같은 버튼 구성은 한 번만 모으고 버튼 없는 알림은 건너뛴다', () => {
    const categories = categoriesForPlan([
      reminder('a', [DONE, SKIP]),
      reminder('b', [DONE, SKIP]),
      reminder('c', [DONE]),
      reminder('d', null),
      { ...reminder('e', null), kind: 'class', actions: undefined },
    ]);
    expect(categories.size).toBe(2);
    expect(categories.get(categoryIdForActions([DONE, SKIP]) as string)).toEqual([
      { id: 'done', label: '먹었어요' },
      { id: 'skip', label: '건너뛰기' },
    ]);
  });
});

describe('decideResponse', () => {
  const data = {
    planId: 'reminder:3:2026-12-01T09:00:abc',
    deeplink: 'dosirak://collections/3/new',
    actions: [
      { id: 'done', label: '먹었어요' },
      { id: 'skip', label: '건너뛰기' },
    ],
  };

  it('본문을 탭하면 deeplink 화면으로 이동한다', () => {
    expect(decideResponse({ isDefaultAction: true, actionIdentifier: 'default', data })).toEqual({
      type: 'navigate',
      href: '/collections/3/new',
    });
  });

  it('버튼이 있는 알림도 본문 탭은 이동이다', () => {
    const result = decideResponse({
      isDefaultAction: true,
      actionIdentifier: 'default',
      data: { ...data, actions: undefined },
    });
    expect(result).toEqual({ type: 'navigate', href: '/collections/3/new' });
  });

  it('deeplink가 없거나 앱 밖 주소면 이동하지 않는다', () => {
    for (const deeplink of [undefined, null, 'https://evil.example', '//evil.example']) {
      expect(
        decideResponse({
          isDefaultAction: true,
          actionIdentifier: 'default',
          data: { planId: 'p', deeplink },
        }),
      ).toEqual({ type: 'ignore' });
    }
    expect(
      decideResponse({ isDefaultAction: true, actionIdentifier: 'default', data: null }),
    ).toEqual({ type: 'ignore' });
  });

  it('버튼을 누르면 이동하지 않고 서버에 보낼 정보를 돌려준다', () => {
    expect(decideResponse({ isDefaultAction: false, actionIdentifier: 'done', data })).toEqual({
      type: 'action',
      planId: 'reminder:3:2026-12-01T09:00:abc',
      actionId: 'done',
      label: '먹었어요',
    });
  });

  it('이 알림에 없는 버튼이나 planId 없는 알림은 무시한다', () => {
    expect(decideResponse({ isDefaultAction: false, actionIdentifier: 'nope', data })).toEqual({
      type: 'ignore',
    });
    expect(
      decideResponse({
        isDefaultAction: false,
        actionIdentifier: 'done',
        data: { actions: data.actions },
      }),
    ).toEqual({ type: 'ignore' });
    expect(
      decideResponse({ isDefaultAction: false, actionIdentifier: 'done', data: { planId: 'p' } }),
    ).toEqual({ type: 'ignore' });
    expect(decideResponse({ isDefaultAction: false, actionIdentifier: 'done', data: 'x' })).toEqual(
      {
        type: 'ignore',
      },
    );
    expect(
      decideResponse({
        isDefaultAction: false,
        actionIdentifier: 'done',
        data: { planId: 'p', actions: [null, 3, { id: 'done' }] },
      }),
    ).toEqual({ type: 'ignore' });
  });
});
