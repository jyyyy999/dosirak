import { quickEntryHref } from '../quickEntry';

jest.mock('expo-router', () => ({ useRouter: () => ({ push: jest.fn() }) }));

describe('새로 적기 주소', () => {
  it('기록이 하나면 그 추가 화면, 글이 있으면 입력창에 채울 글을 붙인다', () => {
    const one = [{ id: 3, archived: false }];
    expect(quickEntryHref(one)).toBe('/collections/3/new');
    expect(quickEntryHref(one, '내일 4시 조별 모임')).toBe(
      `/collections/3/new?text=${encodeURIComponent('내일 4시 조별 모임')}`,
    );
    expect(quickEntryHref([...one, { id: 4, archived: false }])).toBe('/collections');
  });
});
