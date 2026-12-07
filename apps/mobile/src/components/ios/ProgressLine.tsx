import { View } from 'react-native';

import { palette } from '@/theme';

/** 얇은 진행 막대(높이 3). ratio는 0~1. */
export function ProgressLine({ ratio, testID }: { ratio: number; testID?: string }) {
  const pct = Math.round(Math.min(1, Math.max(0, ratio)) * 100);
  return (
    <View
      testID={testID}
      accessibilityRole="progressbar"
      accessibilityValue={{ min: 0, max: 100, now: pct }}
      style={{ height: 3, borderRadius: 1.5, backgroundColor: palette.pill, overflow: 'hidden' }}
    >
      <View style={{ height: 3, width: `${pct}%`, backgroundColor: palette.accentFill }} />
    </View>
  );
}
