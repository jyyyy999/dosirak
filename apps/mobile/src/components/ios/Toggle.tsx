import { Switch } from 'react-native';

import { palette } from '@/theme';

/** 켜고 끄기. iOS 기본 스위치(초록). */
export function Toggle({
  value,
  onValueChange,
  accessibilityLabel,
  disabled,
}: {
  value: boolean;
  onValueChange: (value: boolean) => void;
  accessibilityLabel: string;
  disabled?: boolean;
}) {
  return (
    <Switch
      accessibilityLabel={accessibilityLabel}
      value={value}
      onValueChange={onValueChange}
      disabled={disabled}
      trackColor={{ true: palette.toggle }}
      ios_backgroundColor={palette.pill}
    />
  );
}
