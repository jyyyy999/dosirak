import { fireEvent, screen, waitFor } from '@testing-library/react-native';
import Recipes from '@/../app/recipes';
import { getDraft } from '../draft';
import { mockApi, renderScreen } from '@/testing/render';
import { Editor } from '@/features/lunchbox/Editor';
import type { Ingredient } from '@/features/lunchbox/catalog';
import type { ComposeProposal } from '../api';

const mockReplace = jest.fn();
const mockPush = jest.fn();
jest.mock('expo-router', () => ({
  useRouter: () => ({ replace: mockReplace, push: mockPush }),
  useLocalSearchParams: () => ({}),
  Stack: { Screen: () => null },
}));
const auth = { 'POST /auth/device': { token: 'test' } };
const proposal = {
  proposal_id: 'p1',
  expires_at: '2026-12-07T00:30:00Z',
  name: '약 알림',
  lunchbox: { id: 3, name: '생활', is_new: false },
  config: { name: '약 알림', steps: [{ block: 'record_reminder', config: {} }] },
  cards: [
    {
      section: 'steps',
      block: 'record_reminder',
      category: '언제',
      icon: 'bell',
      display_name: '계속 알림',
      summary: '식단의 시간이 되면',
    },
  ],
  new_collections: [],
  reused_collections: [{ key: 'diet', name: '식단', fields: ['이름'], collection_id: 4 }],
  unsupported: [],
};

it('말로 만들기에서 예시 칩으로 제안을 받고 이대로 담는다', async () => {
  const { calls } = mockApi({
    ...auth,
    'GET /lunchboxes': [],
    'POST /agents/compose/propose': proposal,
    'POST /agents/compose/confirm': { id: 9 },
  });
  await renderScreen(<Recipes />);
  await fireEvent.press(screen.getByText('말로 만들기'));
  await fireEvent.press(screen.getByText('아침 8시 저녁 9시에 약 먹으라고 알려줘'));
  expect(await screen.findByText('식단의 시간이 되면')).toBeOnTheScreen();
  expect(screen.getByText('계속 알림')).toBeOnTheScreen();
  expect(screen.getByText('냉장고에서 가져옴: 식단')).toBeOnTheScreen();
  expect(screen.getByText('「생활」에 담겨요')).toBeOnTheScreen();
  await fireEvent.press(screen.getByText('이대로 담기'));
  await waitFor(() => expect(mockReplace).toHaveBeenCalledWith('/agents/9'));
  expect(calls).toContainEqual({
    method: 'POST',
    path: '/agents/compose/propose',
    body: { message: '아침 8시 저녁 9시에 약 먹으라고 알려줘', lunchbox_id: null },
  });
  expect(calls).toContainEqual({
    method: 'POST',
    path: '/agents/compose/confirm',
    body: { proposal_id: 'p1' },
  });
});

it('재료 고치기는 저장 안 된 초안으로 조립 화면을 연다', async () => {
  mockApi({ ...auth, 'GET /lunchboxes': [], 'POST /agents/compose/propose': proposal });
  await renderScreen(<Recipes />);
  await fireEvent.press(screen.getByText('말로 만들기'));
  await fireEvent.changeText(screen.getByLabelText('반찬 요청'), '약 알려줘');
  await fireEvent.press(screen.getByText('만들기'));
  await fireEvent.press(await screen.findByText('재료 고치기'));
  expect(mockPush).toHaveBeenCalledWith('/agents/draft');
  expect(getDraft()?.proposalId).toBe('p1');
});

it('AI 사용량을 다 쓰면 기존 문구로 알린다', async () => {
  mockApi({
    ...auth,
    'GET /lunchboxes': [],
    'POST /agents/compose/propose': () => [503, { detail: '오늘 AI 사용량을 다 썼어요' }],
  });
  await renderScreen(<Recipes />);
  await fireEvent.press(screen.getByText('말로 만들기'));
  await fireEvent.press(screen.getByText('할 일 안 끝나면 계속 알려줘'));
  expect(await screen.findByText('오늘 AI 사용량을 다 썼어요')).toBeOnTheScreen();
});

it('기록 입력 묶음을 펼쳐 선택한 재료만 편집한다', async () => {
  const steps = [
    { block: 'text_input', config: { max_chars: 100 } },
    { block: 'llm_extract', config: { collection: 'water' } },
    { block: 'save_records', config: { min_confidence: 0.7 } },
  ];
  const settings: Pick<Ingredient, 'name' | 'display_name' | 'config_schema'>[] = [
    {
      name: 'text_input',
      display_name: '글 입력',
      config_schema: { properties: { max_chars: { type: 'integer', title: '최대 글자 수' } } },
    },
    {
      name: 'llm_extract',
      display_name: '기록 추출',
      config_schema: { properties: { collection: { type: 'string', title: '냉장고 기록' } } },
    },
    {
      name: 'save_records',
      display_name: '기록 저장',
      config_schema: { properties: { min_confidence: { type: 'number', title: '저장 기준' } } },
    },
  ];
  const ingredients: Ingredient[] = settings.map((entry) => ({
    ...entry,
    category: '기록',
    icon: 'pencil',
    description: '기록 설정',
    field_refs: [],
    text_templates: [],
  }));
  const water: ComposeProposal = {
    ...proposal,
    config: {
      name: '물 마시기',
      steps,
      collections: [
        {
          key: 'water',
          name: '물 마시기',
          fields: [
            { key: 'at', label: '시각', type: 'datetime', required: false, hidden: false },
            { key: 'cups', label: '잔 수', type: 'integer', required: true, hidden: false },
          ],
        },
      ],
    },
    cards: [
      {
        section: 'steps',
        block: 'text_input',
        category: '기록',
        icon: 'microphone',
        display_name: '기록 입력',
        summary: '말로 기록하기 → 물 마시기(시각, 잔 수)',
        ingredients: ingredients.map((ingredient) => ({
          section: 'steps',
          block: ingredient.name,
          category: ingredient.category,
          icon: ingredient.icon,
          display_name: ingredient.display_name,
          summary: ingredient.description,
        })),
      },
    ],
  };
  const { calls } = mockApi({
    ...auth,
    'GET /lunchboxes': [],
    'GET /collections': [],
    'POST /agents/compose/propose': water,
    'POST /agents/compose/validate': { ok: true, diff_summary: [], errors: [] },
  });
  const preview = await renderScreen(<Recipes />);
  await fireEvent.press(screen.getByText('말로 만들기'));
  await fireEvent.press(screen.getByText('매일 물 마신 거 기록하고 밤 9시에 몇 잔인지 알려줘'));
  expect(await screen.findByText('말로 기록하기 → 물 마시기(시각, 잔 수)')).toBeOnTheScreen();
  expect(screen.queryByLabelText('기록 추출 고치기')).toBeNull();
  await fireEvent.press(screen.getByText('재료 3개 펼치기'));
  for (const name of ['글 입력', '기록 추출', '기록 저장']) {
    expect(screen.getByLabelText(name + ' 고치기')).toBeOnTheScreen();
  }
  await fireEvent.press(screen.getByLabelText('기록 저장 고치기'));
  expect(mockPush).toHaveBeenCalledWith('/agents/draft');
  const draft = getDraft()!;
  expect(draft.edit).toEqual({ section: 'steps', index: 2 });
  await preview.unmount();

  await renderScreen(<Editor mode={{ kind: 'draft', draft }} ingredients={ingredients} />);
  await fireEvent.changeText(screen.getByLabelText('저장 기준 직접 입력'), '0.9');
  await fireEvent.press(screen.getByText('저장'));
  expect(screen.getByText('말로 기록하기 → 물 마시기(시각, 잔 수)')).toBeOnTheScreen();
  expect(screen.queryByLabelText('기록 저장 고치기')).toBeNull();
  await fireEvent.press(screen.getByText('재료 3개 펼치기'));
  await fireEvent.press(screen.getByLabelText('글 입력 고치기'));
  expect(screen.getByLabelText('최대 글자 수 직접 입력')).toBeOnTheScreen();
  await waitFor(() =>
    expect(calls).toContainEqual({
      method: 'POST',
      path: '/agents/compose/validate',
      body: {
        proposal_id: draft.proposalId,
        config: {
          ...water.config,
          steps: [steps[0], steps[1], { block: 'save_records', config: { min_confidence: 0.9 } }],
        },
      },
    }),
  );
});
