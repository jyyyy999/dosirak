import { fireEvent, render, screen } from '@testing-library/react-native';
import { Text } from 'react-native';

import {
  CheckCircle,
  FloatingTabBar,
  GlassBar,
  InputPill,
  LargeTitle,
  ListRow,
  Section,
  SheetHeader,
  Toggle,
  ValuePill,
} from '@/components/ios';
import { palette, space } from '@/theme';

const Icon = () => null;

describe('LargeTitle', () => {
  it('제목을 머리말로, 부제를 보조 글자로 보여준다', async () => {
    await render(<LargeTitle title="오늘" subtitle="12월 7일 월요일" />);
    expect(screen.getByRole('header', { name: '오늘' })).toBeOnTheScreen();
    expect(screen.getByText('12월 7일 월요일')).toBeOnTheScreen();
  });
});

describe('Section · ListRow', () => {
  it('머리말·꼬리말과 줄을 그리고, 누를 수 있는 줄에만 ›를 붙인다', async () => {
    const onPress = jest.fn();
    await render(
      <Section header="오늘 할 일" footer="끝낸 일은 회색으로 보여요">
        <ListRow testID="a" title="과제 제출" subtitle="자료구조 · 23:59 마감" onPress={onPress} />
        <ListRow testID="b" title="서버" subtitle="https://example.test" />
      </Section>,
    );
    expect(screen.getByRole('header', { name: '오늘 할 일' })).toBeOnTheScreen();
    expect(screen.getByText('끝낸 일은 회색으로 보여요')).toBeOnTheScreen();
    expect(screen.getByText('자료구조 · 23:59 마감')).toBeOnTheScreen();
    expect(screen.getByTestId('a-chevron')).toBeOnTheScreen();
    expect(screen.queryByTestId('b-chevron')).toBeNull();

    await fireEvent.press(screen.getByRole('button', { name: /과제 제출/ }));
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it('비활성 줄은 눌리지 않는다', async () => {
    const onPress = jest.fn();
    await render(
      <Section>
        <ListRow testID="row" title="도시락 열기" tone="accent" onPress={onPress} disabled />
      </Section>,
    );
    const row = screen.getByTestId('row');
    expect(row).toBeDisabled();
    await fireEvent.press(row);
    expect(onPress).not.toHaveBeenCalled();
  });

  it('왼쪽 요소가 있으면 글자는 60에서 시작하고 구분선도 60에서 시작한다', async () => {
    await render(
      <Section>
        <ListRow testID="icon" title="캘린더" left={<Icon />} />
        <ListRow testID="last" title="끝" />
      </Section>,
    );
    expect(space.rowLeading).toBe(space.rowLeftInset + space.rowIconSize + space.rowIconGap);
    expect(space.rowLeading).toBe(60);
    // 왼쪽 칸: 여백 16 + 폭 30 + 글자와의 간격 14, 본문은 추가 여백 없이 바로 시작
    const slot = screen.getByTestId('icon').children[0] as never;
    expect(slot).toHaveStyle({ width: 30, marginLeft: 16, marginRight: 14 });
    expect(screen.getByTestId('icon-body')).toHaveStyle({ paddingLeft: 0 });
    expect(screen.getByTestId('icon-separator')).toHaveStyle({ left: 60 });
  });

  it('왼쪽 요소가 없으면 본문 여백 18에서 시작하고 구분선도 18에서 시작한다', async () => {
    await render(
      <Section>
        <ListRow testID="plain" title="서버" />
        <ListRow testID="last" title="끝" />
      </Section>,
    );
    expect(screen.getByTestId('plain-body')).toHaveStyle({ paddingLeft: 18 });
    expect(screen.getByTestId('plain-separator')).toHaveStyle({ left: 18 });
  });

  it('줄이 없으면 흰 그룹을 그리지 않는다', async () => {
    await render(<Section header="빈 섹션">{null}</Section>);
    expect(screen.getByText('빈 섹션')).toBeOnTheScreen();
  });
});

describe('CheckCircle', () => {
  it('체크 상태·라벨을 알리고 누르면 부른다, 44 터치 영역', async () => {
    const onPress = jest.fn();
    await render(<CheckCircle checked={false} label="과제 제출 완료" onPress={onPress} />);
    const box = screen.getByRole('checkbox', { name: '과제 제출 완료' });
    expect(box).toHaveProp('accessibilityState', { checked: false, disabled: false });
    expect(box).toHaveProp('hitSlop', 10);
    await fireEvent.press(box);
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it('체크되면 파랑으로 채우고, 비활성이면 눌리지 않는다', async () => {
    const onPress = jest.fn();
    await render(<CheckCircle checked label="완료 취소" onPress={onPress} disabled />);
    const box = screen.getByRole('checkbox', { name: '완료 취소' });
    expect(box).toHaveStyle({ backgroundColor: palette.accentFill });
    expect(box).toBeDisabled();
    await fireEvent.press(box);
    expect(onPress).not.toHaveBeenCalled();
  });
});

describe('ValuePill · Toggle', () => {
  it('값 알약은 회색 바탕이고 누르면 부른다', async () => {
    const onPress = jest.fn();
    await render(<ValuePill text="08:00" accessibilityLabel="아침 알림" onPress={onPress} />);
    const pill = screen.getByRole('button', { name: '아침 알림' });
    expect(pill).toHaveStyle({ backgroundColor: palette.pill, borderRadius: 7 });
    await fireEvent.press(pill);
    expect(onPress).toHaveBeenCalled();
  });

  it('비활성 값 알약은 눌리지 않는다', async () => {
    const onPress = jest.fn();
    await render(<ValuePill text="08:00" onPress={onPress} disabled />);
    await fireEvent.press(screen.getByText('08:00'));
    expect(onPress).not.toHaveBeenCalled();
  });

  it('스위치는 초록이고 값을 바꾼다', async () => {
    const onChange = jest.fn();
    await render(<Toggle value accessibilityLabel="합치기" onValueChange={onChange} />);
    const toggle = screen.getByLabelText('합치기');
    expect(toggle).toHaveProp('onTintColor', palette.toggle);
    await fireEvent(toggle, 'valueChange', false);
    expect(onChange).toHaveBeenCalledWith(false);
  });
});

describe('GlassBar', () => {
  it('내용을 그대로 그린다', async () => {
    await render(
      <GlassBar testID="glass" radius={31}>
        <Text>안</Text>
      </GlassBar>,
    );
    expect(screen.getByTestId('glass')).toHaveStyle({ borderRadius: 31 });
    expect(screen.getByText('안')).toBeOnTheScreen();
  });
});

describe('SheetHeader', () => {
  it('취소·확인 원형 버튼을 동작 이름으로 알린다', async () => {
    const onCancel = jest.fn();
    const onConfirm = jest.fn();
    await render(
      <SheetHeader title="할 일" onCancel={onCancel} onConfirm={onConfirm} confirmLabel="추가" />,
    );
    expect(screen.getByRole('header', { name: '할 일' })).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: '취소' }));
    await fireEvent.press(screen.getByRole('button', { name: '추가' }));
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it('확인이 비활성이면 눌리지 않는다', async () => {
    const onConfirm = jest.fn();
    await render(
      <SheetHeader
        title="할 일"
        onCancel={jest.fn()}
        onConfirm={onConfirm}
        confirmLabel="추가"
        confirmDisabled
      />,
    );
    const confirm = screen.getByRole('button', { name: '추가' });
    expect(confirm).toBeDisabled();
    await fireEvent.press(confirm);
    expect(onConfirm).not.toHaveBeenCalled();
  });
});

describe('FloatingTabBar', () => {
  const tabs = [
    { name: 'index', title: '오늘', Icon },
    { name: 'fridge', title: '기록', Icon },
    { name: 'settings', title: '설정', Icon },
  ];

  it('선택된 탭을 알리고, 탭·＋를 누르면 부른다', async () => {
    const onSelect = jest.fn();
    const onAdd = jest.fn();
    await render(<FloatingTabBar tabs={tabs} active="fridge" onSelect={onSelect} onAdd={onAdd} />);
    expect(screen.getAllByRole('tab')).toHaveLength(3);
    expect(screen.getByRole('tab', { name: '기록' })).toHaveProp('accessibilityState', {
      selected: true,
    });
    expect(screen.getByRole('tab', { name: '오늘' })).toHaveProp('accessibilityState', {
      selected: false,
    });
    expect(screen.getByRole('tab', { name: '기록' })).toHaveStyle({
      backgroundColor: palette.accentSoft,
    });

    await fireEvent.press(screen.getByRole('tab', { name: '설정' }));
    expect(onSelect).toHaveBeenCalledWith('settings');
    await fireEvent.press(screen.getByRole('button', { name: '새로 적기' }));
    expect(onAdd).toHaveBeenCalledTimes(1);
  });
});

describe('InputPill', () => {
  it('자리표시를 보여주고 입력·마이크를 따로 부른다', async () => {
    const onPress = jest.fn();
    const onMic = jest.fn();
    await render(<InputPill placeholder="적거나 말해 보세요" onPress={onPress} onMic={onMic} />);
    await fireEvent.press(screen.getByRole('button', { name: '적거나 말해 보세요' }));
    await fireEvent.press(screen.getByRole('button', { name: '말로 적기' }));
    expect(onPress).toHaveBeenCalledTimes(1);
    expect(onMic).toHaveBeenCalledTimes(1);
  });
});
