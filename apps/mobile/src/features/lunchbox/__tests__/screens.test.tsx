import { screen, fireEvent, waitFor } from '@testing-library/react-native';
import Lunchboxes from '@/../app/(tabs)/lunchboxes';
import Fridge from '@/../app/(tabs)/fridge';
import Recipes from '@/../app/recipes';
import Assembly from '@/../app/agents/[id]/assemble';
import { mockApi, renderScreen } from '@/testing/render';
jest.mock('expo-router', () => ({
  useRouter: () => ({}),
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
it('레시피 API가 없으면 준비 중을 표시한다', async () => {
  mockApi({ ...auth, 'GET /lunchboxes': [] });
  await renderScreen(<Recipes />);
  await fireEvent.press(screen.getByText('레시피에서 고르기'));
  expect(await screen.findByText('준비 중')).toBeOnTheScreen();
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
it('조립에 필요한 메타데이터가 없으면 준비 중을 표시한다', async () => {
  mockApi({
    ...auth,
    'GET /agents/2': { id: 2, config: { name: '식단' } },
    'GET /blocks': [{ name: 'echo' }],
  });
  await renderScreen(<Assembly />);
  expect(await screen.findByText('준비 중')).toBeOnTheScreen();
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
  const add = await screen.findAllByText('＋');
  await fireEvent.press(add[1]!);
  await fireEvent.press(screen.getByText('💬 입력 확인'));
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
