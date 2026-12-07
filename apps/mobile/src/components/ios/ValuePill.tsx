import { Text } from 'react-native';

import { Press } from './Press';

import { palette, radius } from '@/theme';

/** 날짜·시간 같은 값을 고르는 회색 알약(#E9E9EB, 모서리 7). */
export function ValuePill({
  text,
  onPress,
  accessibilityLabel,
  disabled,
}: {
  text: string;
  onPress: () => void;
  accessibilityLabel?: string;
  disabled?: boolean;
}) {
  return (
    <Press
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      hitSlop={{ top: 8, bottom: 8 }}
      onPress={onPress}
      style={{
        backgroundColor: palette.pill,
        borderRadius: radius.pill,
        paddingHorizontal: 11,
        paddingVertical: 6,
        opacity: disabled ? 0.4 : 1,
      }}
      pressedStyle={{ opacity: 0.6 }}
    >
      <Text className="text-body text-label" style={{ fontVariant: ['tabular-nums'] }}>
        {text}
      </Text>
    </Press>
  );
}
