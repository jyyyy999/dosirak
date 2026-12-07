import IconMicrophone from '@tabler/icons-react-native/IconMicrophone';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { Press } from './Press';

import { palette, radius, tabBar } from '@/theme';

import { GlassBar } from './GlassBar';

const MIC = 38;

/**
 * 탭 바 위에 떠 있는 입력 알약(높이 50, 모서리 25). 누르면 입력 화면을 연다.
 * 오른쪽 원형 마이크는 말로 적기.
 */
export function InputPill({
  placeholder,
  onPress,
  onMic,
}: {
  placeholder: string;
  onPress: () => void;
  onMic: () => void;
}) {
  return (
    <GlassBar testID="input-pill" radius={radius.input} style={styles.bar}>
      <View style={styles.row}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={placeholder}
          onPress={onPress}
          style={styles.field}
        >
          <Text className="text-body text-secondary" numberOfLines={1}>
            {placeholder}
          </Text>
        </Pressable>
        <Press
          accessibilityRole="button"
          accessibilityLabel="말로 적기"
          hitSlop={3}
          onPress={onMic}
          style={styles.mic}
          pressedStyle={{ opacity: 0.6 }}
        >
          <IconMicrophone size={20} color={palette.surface} strokeWidth={2} />
        </Press>
      </View>
    </GlassBar>
  );
}

const styles = StyleSheet.create({
  bar: { height: tabBar.inputHeight },
  row: { flex: 1, flexDirection: 'row', alignItems: 'center', paddingRight: 6 },
  field: { flex: 1, height: '100%', justifyContent: 'center', paddingLeft: 18 },
  mic: {
    width: MIC,
    height: MIC,
    borderRadius: MIC / 2,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: palette.accentFill,
  },
});
