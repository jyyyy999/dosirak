/**
 * 왼쪽으로 밀면 삭제 버튼이 나오는 행. 별도 제스처 라이브러리 없이 PanResponder로 만든다.
 * 스크린리더 사용자를 위해 accessibilityActions의 "delete"로도 지울 수 있다.
 */
import { useState, type ReactNode } from 'react';
import { Animated, PanResponder, Pressable, Text, View } from 'react-native';

const ACTION_WIDTH = 80;

/** 행 하나의 밀기 상태. 컴포넌트 밖 클로저로 두어 렌더 중 ref 접근을 피한다. */
function createSwipe() {
  const translateX = new Animated.Value(0);
  let offset = 0;
  const settle = (to: number) => {
    offset = to;
    Animated.spring(translateX, { toValue: to, useNativeDriver: true, bounciness: 0 }).start();
  };
  const responder = PanResponder.create({
    // 가로로 확실히 밀 때만 가져가서 세로 스크롤을 방해하지 않는다.
    onMoveShouldSetPanResponder: (_e, g) =>
      Math.abs(g.dx) > 12 && Math.abs(g.dx) > Math.abs(g.dy) * 1.5,
    onPanResponderMove: (_e, g) => {
      translateX.setValue(Math.min(0, Math.max(-ACTION_WIDTH * 1.5, offset + g.dx)));
    },
    onPanResponderRelease: (_e, g) => {
      settle(offset + g.dx < -ACTION_WIDTH / 2 ? -ACTION_WIDTH : 0);
    },
    onPanResponderTerminate: () => settle(0),
  });
  return { translateX, settle, panHandlers: responder.panHandlers };
}

export function SwipeToDelete({
  children,
  onDelete,
  testID,
}: {
  children: ReactNode;
  onDelete: () => void;
  testID?: string;
}) {
  const [{ translateX, settle, panHandlers }] = useState(createSwipe);

  const remove = () => {
    settle(0);
    onDelete();
  };

  return (
    <View className="overflow-hidden">
      <View
        className="absolute bottom-0 right-0 top-0 justify-center"
        style={{ width: ACTION_WIDTH }}
      >
        <Pressable
          testID={testID ? `${testID}-delete` : undefined}
          accessibilityRole="button"
          accessibilityLabel="삭제"
          onPress={remove}
          className="h-full items-center justify-center bg-danger"
        >
          <Text className="text-body font-semibold text-surface">삭제</Text>
        </Pressable>
      </View>
      <Animated.View
        testID={testID}
        style={{ transform: [{ translateX }] }}
        className="bg-surface"
        accessible
        accessibilityActions={[{ name: 'delete', label: '삭제' }]}
        onAccessibilityAction={(e) => {
          if (e.nativeEvent.actionName === 'delete') {
            onDelete();
          }
        }}
        {...panHandlers}
      >
        {children}
      </Animated.View>
    </View>
  );
}
