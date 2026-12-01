import { fireEvent, render, screen } from '@testing-library/react-native';
import { useState } from 'react';

import { FieldInput } from '../components/FieldInput';
import type { DraftValue } from '../form';
import type { CollectionField } from '../types';

const NOW = new Date('2026-12-01T03:00:00Z'); // 12월 1일 12시(KST)

const field = (
  patch: Partial<CollectionField> & Pick<CollectionField, 'type'>,
): CollectionField => ({
  key: 'f',
  label: '필드',
  required: false,
  hidden: false,
  ...patch,
});

/** 입력값을 상태로 들고 바뀔 때마다 onValue로 알려주는 래퍼 */
function Harness({
  f,
  initial,
  onValue,
  error,
}: {
  f: CollectionField;
  initial: DraftValue;
  onValue: jest.Mock;
  error?: string;
}) {
  const [value, setValue] = useState<DraftValue>(initial);
  return (
    <FieldInput
      field={f}
      value={value}
      error={error}
      now={NOW}
      onChange={(v) => {
        setValue(v);
        onValue(v);
      }}
    />
  );
}

async function setup(f: CollectionField, initial: DraftValue = null, error?: string) {
  const onValue = jest.fn();
  await render(<Harness f={f} initial={initial} onValue={onValue} error={error} />);
  return onValue;
}

describe('타입별 입력 컴포넌트', () => {
  it('text: 글자 입력, 라벨과 선택 표시', async () => {
    const onValue = await setup(field({ type: 'text', label: '종목' }), '');
    expect(screen.getByText('종목')).toBeOnTheScreen();
    expect(screen.getByText('선택')).toBeOnTheScreen();
    await fireEvent.changeText(screen.getByLabelText('종목'), '스쿼트');
    expect(onValue).toHaveBeenLastCalledWith('스쿼트');
  });

  it('필수 필드는 "선택" 표시가 없다', async () => {
    await setup(field({ type: 'text', label: '종목', required: true }), '');
    expect(screen.queryByText('선택')).toBeNull();
  });

  it('number: 단위를 라벨과 입력 옆에 보여주고 소수 키패드', async () => {
    const onValue = await setup(field({ type: 'number', label: '무게', unit: 'kg' }), '');
    expect(screen.getByText('무게 (kg)')).toBeOnTheScreen();
    const input = screen.getByTestId('field-f');
    expect(input.props.keyboardType).toBe('decimal-pad');
    await fireEvent.changeText(input, '62.5');
    expect(onValue).toHaveBeenLastCalledWith('62.5');
  });

  it('integer: 숫자 키패드', async () => {
    await setup(field({ type: 'integer', label: '금액', unit: '원' }), '');
    expect(screen.getByTestId('field-f').props.keyboardType).toBe('number-pad');
  });

  it('duration_min: 시간·분 두 칸을 "시:분"으로 합친다', async () => {
    const onValue = await setup(field({ type: 'duration_min', label: '운동 시간' }), '');
    await fireEvent.changeText(screen.getByTestId('field-f-hours'), '1');
    expect(onValue).toHaveBeenLastCalledWith('1:');
    await fireEvent.changeText(screen.getByTestId('field-f-minutes'), '3a0');
    expect(onValue).toHaveBeenLastCalledWith('1:30');
    await fireEvent.changeText(screen.getByTestId('field-f-hours'), '');
    await fireEvent.changeText(screen.getByTestId('field-f-minutes'), '');
    expect(onValue).toHaveBeenLastCalledWith('');
  });

  it('bool: 예/아니오, 다시 누르면 선택 해제', async () => {
    const onValue = await setup(field({ type: 'bool', label: '완료' }));
    await fireEvent.press(screen.getByText('예'));
    expect(onValue).toHaveBeenLastCalledWith(true);
    await fireEvent.press(screen.getByText('아니오'));
    expect(onValue).toHaveBeenLastCalledWith(false);
    await fireEvent.press(screen.getByText('아니오'));
    expect(onValue).toHaveBeenLastCalledWith(null);
  });

  it('bool 필수: 다시 눌러도 해제되지 않는다', async () => {
    const onValue = await setup(field({ type: 'bool', required: true }), true);
    await fireEvent.press(screen.getByText('예'));
    expect(onValue).toHaveBeenLastCalledWith(true);
  });

  it('select: 선택지를 칩으로, 하나만 고른다', async () => {
    const onValue = await setup(field({ type: 'select', options: ['상체', '하체'] }));
    await fireEvent.press(screen.getByText('하체'));
    expect(onValue).toHaveBeenLastCalledWith('하체');
    await fireEvent.press(screen.getByText('상체'));
    expect(onValue).toHaveBeenLastCalledWith('상체');
  });

  it('tags(선택지 있음): 여러 개를 고르고 다시 누르면 뺀다', async () => {
    const onValue = await setup(field({ type: 'tags', options: ['아침', '저녁'] }), []);
    await fireEvent.press(screen.getByText('아침'));
    await fireEvent.press(screen.getByText('저녁'));
    expect(onValue).toHaveBeenLastCalledWith(['아침', '저녁']);
    await fireEvent.press(screen.getByText('아침'));
    expect(onValue).toHaveBeenLastCalledWith(['저녁']);
  });

  it('tags(자유): 쉼표·엔터로 추가, 칩을 눌러 뺀다', async () => {
    const onValue = await setup(field({ type: 'tags', label: '태그' }), []);
    const input = screen.getByTestId('field-f');
    await fireEvent.changeText(input, '하체,');
    expect(onValue).toHaveBeenLastCalledWith(['하체']);
    await fireEvent.changeText(input, '고강도');
    await fireEvent(input, 'submitEditing');
    expect(onValue).toHaveBeenLastCalledWith(['하체', '고강도']);
    await fireEvent.press(screen.getByLabelText('하체 태그 빼기'));
    expect(onValue).toHaveBeenLastCalledWith(['고강도']);
  });

  it('date: 직접 입력과 오늘·어제 빠른 선택', async () => {
    const onValue = await setup(field({ type: 'date' }), '');
    await fireEvent.press(screen.getByText('오늘'));
    expect(onValue).toHaveBeenLastCalledWith('2026-12-01');
    await fireEvent.press(screen.getByText('어제'));
    expect(onValue).toHaveBeenLastCalledWith('2026-11-30');
    await fireEvent.changeText(screen.getByTestId('field-f'), '2026-11-15');
    expect(onValue).toHaveBeenLastCalledWith('2026-11-15');
  });

  it('datetime: "지금"은 한국 시간으로 채운다', async () => {
    const onValue = await setup(field({ type: 'datetime' }), '');
    await fireEvent.press(screen.getByText('지금'));
    expect(onValue).toHaveBeenLastCalledWith('2026-12-01 12:00');
  });

  it('오류는 필드 아래에 보여준다', async () => {
    await setup(field({ type: 'number', key: 'weight' }), 'abc', '숫자로 입력해 주세요');
    expect(screen.getByTestId('error-weight')).toHaveTextContent('숫자로 입력해 주세요');
  });

  it('추정 표시', async () => {
    await render(
      <FieldInput field={field({ type: 'text' })} value="런지" onChange={jest.fn()} estimated />,
    );
    expect(screen.getByText('추정')).toBeOnTheScreen();
  });
});
