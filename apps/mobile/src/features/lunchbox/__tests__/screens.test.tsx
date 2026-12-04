import storage from '@react-native-async-storage/async-storage';
import { screen, fireEvent, waitFor } from '@testing-library/react-native';
import Lunchboxes from '@/../app/(tabs)/lunchboxes';
import Fridge from '@/../app/(tabs)/fridge';
import Recipes from '@/../app/recipes';
import Assembly from '@/../app/agents/[id]/assemble';
import { mockApi, renderScreen } from '@/testing/render';
const mockReplace = jest.fn();
jest.mock('expo-router', () => ({
  useRouter: () => ({ replace: mockReplace }),
  useLocalSearchParams: () => ({ id: '2' }),
  Stack: { Screen: () => null },
}));
const auth = { 'POST /auth/device': { token: 'test' } };
it('도시락에 재료 수와 오늘 실행 수를 표시한다', async () => {
  mockApi({
    ...auth,
    'GET /lunchboxes': [
      {
        id: 1,
        name: '생활',
        icon: 'basket',
        agents: [{ id: 2, name: '식단', ingredient_count: 3, today_count: 1 }],
      },
    ],
  });
  await renderScreen(<Lunchboxes />);
  expect(await screen.findByText('재료 3개 · 오늘 1건')).toBeOnTheScreen();
});
it('레시피 조회 실패 시 서버 오류를 표시한다', async () => {
  mockApi({
    ...auth,
    'GET /lunchboxes': [],
    'GET /recipes': () => [503, { detail: '레시피를 불러오지 못했어요' }],
  });
  await renderScreen(<Recipes />);
  await fireEvent.press(screen.getByText('레시피에서 고르기'));
  expect(await screen.findByText('레시피를 불러오지 못했어요')).toBeOnTheScreen();
});
it('기록에 연결된 반찬을 표시한다', async () => {
  mockApi({
    ...auth,
    'GET /collections': [{ id: 1, name: '식단', agent_id: 2 }],
    'GET /agents': [{ id: 2, name: '약 먹을 시간' }],
  });
  await renderScreen(<Fridge />);
  expect(await screen.findByText('식단 — 약 먹을 시간에서 사용')).toBeOnTheScreen();
});
it('재료 목록이 비면 빈 상태를 표시한다', async () => {
  mockApi({
    ...auth,
    'GET /agents/2': { id: 2, current_version: 1, config: { name: '식단' } },
    'GET /blocks': [],
  });
  await renderScreen(<Assembly />);
  expect(await screen.findByText('사용할 수 있는 재료가 없어요')).toBeOnTheScreen();
});

it('재료를 넣고 변경 미리보기를 확인한 뒤 기준 버전과 함께 저장한다', async () => {
  const config = { name: '식단', steps: [], outputs: [], collections: [], triggers: [] };
  const ingredient = {
    name: 'echo',
    display_name: '입력 확인',
    description: '입력한 문구를 확인해요',
    category: '출력',
    icon: 'message',
    config_schema: { type: 'object', properties: {} },
    field_refs: [],
    text_templates: [],
  };
  const { calls } = mockApi({
    ...auth,
    'GET /agents/2': { id: 2, current_version: 3, config },
    'GET /blocks': [ingredient],
    'POST /agents/2/config/validate': { ok: true, errors: [], diff_summary: ['입력 확인 추가'] },
    'PUT /agents/2/config': { version: 4 },
  });
  await renderScreen(<Assembly />);
  await fireEvent.press(await screen.findByLabelText('마지막에 재료 추가'));
  await fireEvent.press(screen.getByText('입력 확인'));
  expect(await screen.findByText('입력한 문구를 확인해요')).toBeOnTheScreen();
  await waitFor(() =>
    expect(
      calls.some((c) => c.path.endsWith('/validate') && JSON.stringify(c.body).includes('echo')),
    ).toBe(true),
  );
  await fireEvent.press(screen.getByText('저장'));
  expect(await screen.findByText('입력 확인 추가')).toBeOnTheScreen();
  expect(calls.some((c) => c.method === 'PUT')).toBe(false);
  await fireEvent.press(screen.getByText('확인'));
  await waitFor(() =>
    expect(calls).toContainEqual({
      method: 'PUT',
      path: '/agents/2/config',
      body: { base_version: 3, config: { ...config, outputs: [{ block: 'echo', config: {} }] } },
    }),
  );
});

it('선택한 레시피와 도시락으로 반찬을 만들고 문장 화면을 연다', async () => {
  const { calls } = mockApi({
    ...auth,
    'GET /lunchboxes': [{ id: 3, name: '생활', icon: 'basket', position: 0, agents: [] }],
    'GET /recipes': [
      {
        key: 'ledger',
        name: '가계부',
        description: '지출을 기록해요',
        icon: 'wallet',
        suggested_lunchbox: '생활',
        ingredients: [{ display_name: '결제 문자 읽기', icon: 'message' }],
      },
    ],
    'POST /recipes/ledger/cook': { id: 7 },
  });
  await renderScreen(<Recipes />);
  await fireEvent.press(screen.getByText('레시피에서 고르기'));
  expect(await screen.findByLabelText('결제 문자 읽기')).toBeOnTheScreen();
  await fireEvent.press(screen.getByText('이 레시피로 반찬 만들기'));
  await fireEvent.press(await screen.findByText('생활'));
  await waitFor(() => expect(mockReplace).toHaveBeenCalledWith('/agents/7'));
  expect(calls).toContainEqual({
    method: 'POST',
    path: '/recipes/ledger/cook',
    body: { lunchbox_id: 3 },
  });
});

it('처음 세 단계 안내를 마치면 다음 방문에는 빈 도시락의 만들기 버튼을 보여준다', async () => {
  await storage.removeItem('lunchbox-guide-v1');
  mockApi({ ...auth, 'GET /lunchboxes': [{ id: 4, name: '학교', icon: 'basket', agents: [] }] });
  const first = await renderScreen(<Lunchboxes />);
  expect(await screen.findByText('도시락은 관련된 일을 담는 묶음이에요.')).toBeOnTheScreen();
  await fireEvent.press(screen.getByText('다음'));
  expect(screen.getByText('반찬은 도시락이 챙겨줄 할 일 하나예요.')).toBeOnTheScreen();
  await fireEvent.press(screen.getByText('다음'));
  await fireEvent.press(screen.getByText('시작하기'));
  await first.unmount();
  await renderScreen(<Lunchboxes />);
  expect(await screen.findByText('말로 만들기')).toBeOnTheScreen();
  expect(screen.queryByText('다음')).toBeNull();
});
