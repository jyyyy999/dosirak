import { useState } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { Alert } from 'react-native';
import { SlotPicker } from '../SlotPicker';
import { makeSlot, timingWord, type Slot } from '../slots';
import { ConfigField } from '../Form';
import type { Ingredient } from '../catalog';
import { SentenceCard } from '../SentenceCard';
import { mockApi, renderScreen } from '@/testing/render';
import type { AgentDetail } from '@/features/types';
import { readPath, replaceAt } from '../sentence';

const agent: AgentDetail = {
  id: 8,
  template_key: null,
  current_version_id: 11,
  name: '물 마시기',
  enabled: true,
  created_at: '2026-12-01',
  current_version: 3,
  config: { name: '물 마시기', steps: [{ block: 'echo', config: { count: 2 } }] },
};
const path = ['steps', 0, 'config', 'count'];
it('중첩된 설정을 바꿀 때 이전 버전을 보존한다', () => {
  const next = replaceAt(agent.config, path, 3);
  expect(readPath(next, path)).toBe(3);
  expect(readPath(agent.config, path)).toBe(2);
});
function Picker({ slot, initial, changed }: { slot: Slot; initial: unknown; changed: jest.Mock }) {
  const [v, set] = useState(initial);
  return (
    <SlotPicker
      slot={slot}
      value={v}
      fields={[{ value: 'amount', label: '잔 수' }]}
      onChange={(next) => {
        set(next);
        changed(next);
      }}
    />
  );
}
it.each([
  ['weekdays', '평일', [], ['mon', 'tue', 'wed', 'thu', 'fri']],
  ['duration', '1시간', 10, 60],
  ['time', '18시', '09:30', '18:30'],
  ['number', '늘리기', 2, 3],
  ['text_template', '잔 수', '오늘 ', '오늘 {amount}'],
] as const)('%s 선택 결과를 저장 형식으로 전달한다', async (kind, label, initial, expected) => {
  const changed = jest.fn();
  await render(<Picker slot={{ kind, title: '알림' }} initial={initial} changed={changed} />);
  await fireEvent.press(screen.getByText(label));
  expect(changed).toHaveBeenLastCalledWith(expected);
});
it.each(['field', 'collection', 'values'] as const)(
  '%s 선택기에는 이름만 보이고 선택 값은 보존된다',
  async (kind) => {
    const changed = jest.fn();
    await render(
      <Picker
        slot={{
          kind,
          title: '대상',
          multiple: kind === 'values',
          options: [{ value: 'water', label: '물 마시기' }],
        }}
        initial={kind === 'values' ? [] : null}
        changed={changed}
      />,
    );
    expect(screen.queryByText('water')).toBeNull();
    await fireEvent.press(screen.getByText('물 마시기'));
    expect(changed).toHaveBeenLastCalledWith(kind === 'values' ? ['water'] : 'water');
  },
);
it('여러 알림 시각을 추가하고 삭제한다', async () => {
  const changed = jest.fn();
  await render(
    <Picker slot={{ kind: 'times', title: '알림 시각' }} initial={['08:00']} changed={changed} />,
  );
  await fireEvent.press(screen.getByText('+ 시간 추가'));
  await fireEvent.press(screen.getByText('18시'));
  await fireEvent.press(screen.getByText('선택 완료'));
  expect(changed).toHaveBeenLastCalledWith(['08:00', '18:00']);
  await fireEvent.press(screen.getByText('08:00 ✕'));
  expect(changed).toHaveBeenLastCalledWith(['18:00']);
});
it('문장 편집, 미저장 확인, 예시 미리보기, 변경 확인과 시험 발송을 연결한다', async () => {
  const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  const { calls } = mockApi({
    'GET /agents/8/sentence': {
      parts: [
        { text: '물을 ' },
        { path, slot: { kind: 'number', title: '잔 수', unit: '잔' } },
        { text: ' 마셔요.' },
      ],
    },
    'GET /blocks': [],
    'GET /collections': [],
    'POST /agents/8/preview': {
      assumed_record: true,
      events: [{ text: '물 마시기 알림을 보내요.' }],
    },
    'POST /agents/8/test-fire': {},
    'POST /agents/8/config/validate': { ok: true, errors: [], diff_summary: ['잔 수 변경'] },
    'PUT /agents/8/config': {},
  });
  await renderScreen(<SentenceCard agent={agent} reload={jest.fn()} onAdvanced={jest.fn()} />);
  await fireEvent.press(await screen.findByLabelText('잔 수 고치기'));
  await fireEvent.press(screen.getByText('늘리기'));
  await fireEvent.press(screen.getByText('닫기'));
  expect(alert).toHaveBeenCalledWith(
    '저장하지 않은 변경이 있어요',
    expect.anything(),
    expect.any(Array),
  );
  await fireEvent.press(screen.getByText('저장'));
  expect(await screen.findByText('기록이 생기면 이렇게 돼요')).toBeOnTheScreen();
  await fireEvent.press(screen.getByText('지금 한 번 보내보기'));
  const config = replaceAt(agent.config, path, 3);
  await waitFor(() =>
    expect(calls).toContainEqual({ method: 'POST', path: '/agents/8/test-fire', body: { config } }),
  );
  expect(calls).toContainEqual({ method: 'POST', path: '/agents/8/preview', body: { config } });
  await fireEvent.press(screen.getByText('변경 요약 확인'));
  expect(await screen.findByText('잔 수 · 2잔 → 3잔')).toBeOnTheScreen();
  expect(calls.some((c) => c.method === 'PUT')).toBe(false);
  await fireEvent.press(screen.getByText('확인하고 저장'));
  await waitFor(() =>
    expect(calls).toContainEqual({
      method: 'PUT',
      path: '/agents/8/config',
      body: { config, base_version: 3 },
    }),
  );
  alert.mockRestore();
});
it('서버가 준 title·unit을 먼저 쓰고, 없을 때만 대체 이름을 쓴다', () => {
  const meta = {
    name: 'schedule_plan',
    display_name: '시간표 알림',
    config_schema: { type: 'object', properties: {} },
  } as Ingredient;
  const served = makeSlot(
    'assignment_remind_before_hours',
    'assignment_remind_before_hours',
    { type: 'array', title: '과제 알림 시점', unit: '시간', items: { type: 'integer' } },
    meta,
    [24],
  );
  expect(served).toMatchObject({ title: '과제 알림 시점', unit: '시간', multiple: true });
  expect(
    makeSlot(
      'days_ahead',
      'days_ahead',
      { type: 'integer', title: '계획 기간', unit: '일' },
      meta,
      7,
    ),
  ).toMatchObject({ title: '계획 기간', unit: '일', kind: 'number' });
  // 영어 title은 버리고 대체 이름을 쓴다.
  expect(
    makeSlot('collection', 'collection', { type: 'string', title: 'Collection' }, meta, 'meds'),
  ).toMatchObject({ title: '냉장고 기록', kind: 'collection' });
});
it('시점 목록은 단위가 붙은 칩으로 추가·삭제한다', async () => {
  const changed = jest.fn();
  function TimingPicker() {
    const [v, set] = useState<unknown>([24, 1]);
    return (
      <SlotPicker
        slot={{ kind: 'number', title: '과제 알림 시점', unit: '시간', multiple: true, minimum: 1 }}
        value={v}
        timing={timingWord(['steps', 0, 'config', 'assignment_remind_before_hours'])}
        onChange={(next) => {
          set(next);
          changed(next);
        }}
      />
    );
  }
  await render(<TimingPicker />);
  expect(screen.getByText('24시간 전 ✕')).toBeOnTheScreen();
  expect(screen.queryByText(/항목 (추가|삭제)/)).toBeNull();
  await fireEvent.press(screen.getByLabelText('1시간 전 지우기'));
  expect(changed).toHaveBeenLastCalledWith([24]);
  await fireEvent.press(screen.getByText('+ 시점 추가'));
  expect(changed).toHaveBeenLastCalledWith([24, 1]);
});
it('재료 설정 시트는 영어 변수명 없이 한국어 이름과 단위를 보여준다', async () => {
  const meta = {
    name: 'schedule_plan',
    display_name: '시간표 알림',
    category: '언제',
    icon: 'calendar',
    description: '수업과 과제 알림을 계획해요',
    field_refs: [],
    text_templates: [],
    config_schema: {
      type: 'object',
      properties: {
        days_ahead: { type: 'integer', title: '계획 기간', unit: '일', default: 7 },
        assignment_remind_before_hours: {
          type: 'array',
          title: '과제 알림 시점',
          unit: '시간',
          items: { type: 'integer' },
          default: [72, 24],
        },
      },
    },
  } as Ingredient;
  await render(
    <ConfigField
      meta={meta}
      path=""
      schema={meta.config_schema}
      value={{}}
      fields={[]}
      collections={[]}
      onChange={jest.fn()}
    />,
  );
  expect(screen.getByText('계획 기간')).toBeOnTheScreen();
  expect(screen.getByText('일')).toBeOnTheScreen();
  expect(screen.getByText('72시간 전 ✕')).toBeOnTheScreen();
  expect(screen.getByText('+ 시점 추가')).toBeOnTheScreen();
  expect(screen.queryByText(/[a-z]+_[a-z]+/)).toBeNull();
});
