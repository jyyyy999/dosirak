import { summary, type CollectionLabels, type Ingredient } from '../catalog';

// 서버 backend/tests/compose/test_cards.py의 CASES와 같은 표. 한쪽을 바꾸면 양쪽을 함께 고친다.
const meta = (category: string, extra: Partial<Ingredient> = {}): Ingredient => ({
  name: 'x',
  icon: 'bell',
  category,
  display_name: '재료',
  description: '설명',
  field_refs: [],
  text_templates: [],
  config_schema: {},
  ...extra,
});
const collections: CollectionLabels = [
  {
    key: 'diet',
    name: '식단',
    fields: [
      { key: 'kind', label: '종류' },
      { key: 'memo', label: '메모' },
    ],
  },
  { key: 'shifts', name: '알바 근무', fields: [] },
];
const cases: [Record<string, unknown>, Ingredient | undefined, string][] = [
  [
    { collection: 'diet' },
    meta('언제', { text_templates: ['title_template'] }),
    '식단의 시간이 되면',
  ],
  [
    { title_template: '{name} 먹기' },
    meta('출력', { text_templates: ['title_template'] }),
    '{name} 먹기',
  ],
  [
    {
      schedules: [
        { time: '08:00', title: '약' },
        { time: '21:00', title: '약' },
      ],
    },
    meta('언제'),
    '08:00, 21:00에 약',
  ],
  [{ collection: 'meds' }, meta('언제'), 'meds의 시간이 되면'],
  [{ rules: [{ field: 'kind', op: '=', value: '약' }] }, meta('조건'), '종류가 약일 때'],
  [{ rules: [{ field: 'memo', op: '=', value: true }] }, meta('조건'), '메모가 true일 때'],
  [{ rules: [{ op: 'exists_in', collection: 'shifts' }] }, meta('조건'), '알바 근무 기록이 있으면'],
  [{ rules: [{ op: 'not_exists_in', collection: 'x' }] }, meta('조건'), 'x 기록이 없으면'],
  [{ title: '주간 요약' }, meta('출력'), '주간 요약'],
  [{}, meta('동작', { description: '' }), '재료'],
  [{}, undefined, '알 수 없는 재료'],
];

it.each(cases)('서버와 같은 카드 요약 %#', (config, m, expected) => {
  expect(summary({ block: 'x', config }, m, collections)).toBe(expected);
});
