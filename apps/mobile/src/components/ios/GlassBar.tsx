import { BlurView } from 'expo-blur';
import type { ReactNode } from 'react';
import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';

import { hairline, palette } from '@/theme';

/**
 * 떠 있는 유리 바·버튼 바탕. 흐림(expo-blur) + 반투명 흰색 + 0.5px 흰 테두리 + 옅은 그림자.
 * 그림자는 바깥 View, 흐림·모서리 자르기는 안쪽 View에 둔다(overflow hidden이 그림자를 자르지 않게).
 * 안드로이드는 흐림 없이 반투명 흰색만 보인다.
 */
export function GlassBar({
  children,
  radius,
  style,
  contentStyle,
  testID,
}: {
  children?: ReactNode;
  radius: number;
  style?: StyleProp<ViewStyle>;
  contentStyle?: StyleProp<ViewStyle>;
  testID?: string;
}) {
  return (
    <View testID={testID} style={[styles.shadow, { borderRadius: radius }, style]}>
      <View
        style={[
          StyleSheet.absoluteFill,
          styles.clip,
          { borderRadius: radius, borderWidth: hairline, borderColor: palette.glassBorder },
        ]}
      >
        <BlurView intensity={60} tint="light" style={StyleSheet.absoluteFill} />
        <View style={[StyleSheet.absoluteFill, { backgroundColor: palette.glass }]} />
      </View>
      <View style={[styles.content, contentStyle]}>{children}</View>
    </View>
  );
}

const styles = StyleSheet.create({
  shadow: {
    shadowColor: palette.shadow,
    shadowOpacity: 0.08,
    shadowRadius: 16,
    shadowOffset: { width: 0, height: 6 },
    elevation: 4,
  },
  clip: { overflow: 'hidden' },
  content: { flex: 1 },
});
