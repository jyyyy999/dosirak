import { BlurView } from 'expo-blur';
import { StyleSheet, View } from 'react-native';

import { palette, useInsets } from '@/theme';

/**
 * 탭 화면 맨 위(상태 표시줄 영역) 바탕. 스크롤한 내용이 시계·배터리 글자 밑으로 그대로 비치지 않게
 * iOS 큰 제목 화면처럼 흐림 + 배경색을 깐다. 누르기는 아래로 통과시킨다.
 */
export function StatusBarBackdrop() {
  const insets = useInsets();
  if (insets.top <= 0) return null;
  return (
    <View
      testID="status-bar-backdrop"
      pointerEvents="none"
      style={[styles.root, { height: insets.top }]}
    >
      <BlurView intensity={50} tint="light" style={StyleSheet.absoluteFill} />
      <View style={[StyleSheet.absoluteFill, { backgroundColor: palette.statusBackdrop }]} />
    </View>
  );
}

const styles = StyleSheet.create({
  root: { position: 'absolute', top: 0, left: 0, right: 0, overflow: 'hidden' },
});
