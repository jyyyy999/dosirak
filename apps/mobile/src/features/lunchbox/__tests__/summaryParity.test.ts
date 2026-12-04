import snapshots from '../../../../../../backend/tests/compose/card_summaries.json';
import type { Schemas } from '@/api/client';
import {
  groupIngredients,
  inputSummary,
  summary,
  type CollectionLabels,
  type Ingredient,
} from '../catalog';

const collections: CollectionLabels = snapshots.collections.map((c) => ({
  ...c,
  summaries: c.summaries as Schemas['CollectionSummary'][] | undefined,
}));

const descriptions: Record<string, string> = {
  text_input: '입력한 글을 정리합니다.',
  save_records: '확인한 내용을 냉장고에 저장합니다.',
};

it.each(snapshots.cases)('$name', ({ block, config, cron, record_source, expected }) => {
  const meta: Ingredient | undefined =
    block === 'unknown'
      ? undefined
      : {
          name: block,
          icon: 'bell',
          category: '기록',
          display_name: '재료',
          description: descriptions[block] ?? '설명',
          field_refs: [],
          text_templates: ['title_template'],
          config_schema: {},
        };
  const trigger: Schemas['ScheduleTrigger'] | undefined = cron
    ? { type: 'schedule', timezone: 'Asia/Seoul', cron }
    : undefined;
  expect(summary({ block, config, trigger }, meta, collections, record_source)).toBe(expected);
});

it('연속한 세 재료만 묶고 순서와 원래 인덱스를 유지한다', () => {
  const input = { block: 'text_input' };
  const read = { block: 'llm_extract', config: { collection: 'water' } };
  const save = { block: 'save_records' };
  const split = { block: 'condition' };
  const items = [input, read, split, save, input, read, save, input, read, save, input, read];
  const groups = groupIngredients(items);
  expect(groups.map(({ index, items }) => [index, items.length])).toEqual([
    [0, 1],
    [1, 1],
    [2, 1],
    [3, 1],
    [4, 3],
    [7, 3],
    [10, 1],
    [11, 1],
  ]);
  expect(groups.flatMap((group) => group.items)).toEqual(items);
  expect(inputSummary(read.config.collection, collections)).toBe(
    '말로 기록하기 → 물 마시기(시각, 잔 수)',
  );
});
