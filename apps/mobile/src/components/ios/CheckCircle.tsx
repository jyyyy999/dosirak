import IconCheck from '@tabler/icons-react-native/IconCheck';
import { Pressable } from 'react-native';

import { palette, space } from '@/theme';

const SIZE = 24;
const SLOP = (space.touch - SIZE) / 2;

/** 미리알림 체크 원(24pt). 체크되면 파랑 채움 + 흰 ✓. 터치 영역은 44. */
export function CheckCircle({
  checked,
  label,
  onPress,
  disabled,
}: {
  checked: boolean;
  label: string;
  onPress: () => void;
  disabled?: boolean;
}) {
  return (
    <Pressable
      accessibilityRole="checkbox"
      accessibilityLabel={label}
      accessibilityState={{ checked, disabled: !!disabled }}
      disabled={disabled}
      hitSlop={SLOP}
      onPress={onPress}
      style={({ pressed }) => ({
        width: SIZE,
        height: SIZE,
        borderRadius: SIZE / 2,
        alignItems: 'center',
        justifyContent: 'center',
        borderWidth: checked ? 0 : 1.5,
        borderColor: palette.tertiary,
        backgroundColor: checked ? palette.accentFill : 'transparent',
        opacity: disabled ? 0.4 : pressed ? 0.6 : 1,
      })}
    >
      {checked ? <IconCheck size={15} color={palette.surface} strokeWidth={3} /> : null}
    </Pressable>
  );
}
