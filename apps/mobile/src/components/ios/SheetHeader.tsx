import IconCheck from '@tabler/icons-react-native/IconCheck';
import IconX from '@tabler/icons-react-native/IconX';
import { Pressable, Text, View } from 'react-native';

import { palette, space } from '@/theme';

function CircleButton({
  label,
  onPress,
  disabled,
  confirm,
  testID,
}: {
  label: string;
  onPress: () => void;
  disabled?: boolean;
  confirm?: boolean;
  testID?: string;
}) {
  const filled = confirm && !disabled;
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => ({
        width: space.touch,
        height: space.touch,
        borderRadius: space.touch / 2,
        alignItems: 'center',
        justifyContent: 'center',
        backgroundColor: filled ? palette.accentFill : palette.sheetCancel,
        opacity: pressed ? 0.6 : 1,
      })}
    >
      {confirm ? (
        <IconCheck
          size={20}
          color={filled ? palette.surface : palette.tertiary}
          strokeWidth={2.6}
        />
      ) : (
        <IconX size={20} color={palette.secondary} strokeWidth={2.4} />
      )}
    </Pressable>
  );
}

/** 아래에서 올라오는 시트의 위쪽: 왼쪽 회색 원 ×(취소) · 가운데 제목 · 오른쪽 파란 원 ✓. */
export function SheetHeader({
  title,
  onCancel,
  onConfirm,
  confirmLabel,
  confirmDisabled,
  confirmTestID,
}: {
  title: string;
  onCancel: () => void;
  onConfirm: () => void;
  confirmLabel: string;
  confirmDisabled?: boolean;
  confirmTestID?: string;
}) {
  return (
    <View className="flex-row items-center justify-between px-4 pb-2 pt-4">
      <CircleButton label="취소" onPress={onCancel} />
      <Text
        accessibilityRole="header"
        className="mx-3 flex-1 text-center text-body font-semibold text-label"
        numberOfLines={1}
      >
        {title}
      </Text>
      <CircleButton
        testID={confirmTestID}
        label={confirmLabel}
        onPress={onConfirm}
        disabled={confirmDisabled}
        confirm
      />
    </View>
  );
}
