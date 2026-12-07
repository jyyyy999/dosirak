import { useState } from 'react';
import { Pressable, type PressableProps, type StyleProp, type ViewStyle } from 'react-native';

/**
 * Pressable + 눌림 스타일.
 *
 * NativeWind가 감싼 Pressable은 "pressed를 받는 함수" 형태로 준 style을 실기기에서
 * 버린다(Jest에서는 멀쩡해서 테스트로 안 잡힌다). 그래서 style은 항상 고정 값으로 주고,
 * 눌림은 onPressIn/onPressOut으로 직접 추적해 pressedStyle을 덧붙인다.
 */
export function Press({
  style,
  pressedStyle,
  onPressIn,
  onPressOut,
  ...rest
}: Omit<PressableProps, 'style'> & {
  style?: StyleProp<ViewStyle>;
  pressedStyle?: StyleProp<ViewStyle>;
}) {
  const [pressed, setPressed] = useState(false);
  return (
    <Pressable
      {...rest}
      onPressIn={(event) => {
        setPressed(true);
        onPressIn?.(event);
      }}
      onPressOut={(event) => {
        setPressed(false);
        onPressOut?.(event);
      }}
      style={[style, pressed ? pressedStyle : null]}
    />
  );
}
