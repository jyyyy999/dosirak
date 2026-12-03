import { chip, form, insert, move, summary, type Ingredient } from '../catalog';

it('선택 위치에 삽입하고 원본 순서를 보존한다', () => {
  const cards = ['가', '다'];
  expect(insert(cards, 1, '나')).toEqual(['가', '나', '다']);
  expect(move(cards, 1, 0)).toEqual(['다', '가']);
  expect(cards).toEqual(['가', '다']);
});
it('선택한 글을 필드 칩으로 바꾼다', () =>
  expect(chip('약 시간', '이름', 0, 1)).toBe('{이름} 시간'));
it('설정의 속성 순서와 자료형을 유지한다', () =>
  expect(form({ properties: { count: { type: 'integer' } } })).toEqual([
    ['count', { type: 'integer' }],
  ]));
it('알림 문구를 카드에 보여준다', () => {
  const meta: Ingredient = {
    name: 'notify',
    icon: 'bell',
    category: '출력',
    display_name: '알림',
    description: '알림을 보내요',
    field_refs: [],
    text_templates: ['body'],
    config_schema: {},
  };
  expect(summary({ block: 'notify', config: { body: '{이름} 먹을 시간입니다' } }, meta)).toBe(
    '{이름} 먹을 시간입니다',
  );
});

it('조건은 필드 이름과 비교값으로 읽는다', () => {
  const meta: Ingredient = {
    name: 'condition',
    category: '조건',
    display_name: '조건',
    icon: 'filter',
    description: '',
    field_refs: ['rules[].field'],
    text_templates: [],
    config_schema: {},
  };
  expect(
    summary(
      { block: 'condition', config: { rules: [{ field: 'kind', op: '=', value: '약·영양제' }] } },
      meta,
      [{ key: 'diet', name: '식단', fields: [{ key: 'kind', label: '종류' }] }],
    ),
  ).toBe('종류가 약·영양제일 때');
});
