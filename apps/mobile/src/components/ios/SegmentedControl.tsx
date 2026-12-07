import { Pressable, Text, View } from 'react-native';

import { palette, space } from '@/theme';

/** iOS 세그먼트(회색 바탕 위 흰 선택 칸). 큰 제목 아래 기간 고르기 등에 쓴다. */
export function SegmentedControl<T extends string>({
  value,
  options,
  onChange,
  testID,
}: {
  value: T;
  options: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
  testID?: string;
}) {
  return (
    <View
      testID={testID}
      accessibilityRole="tablist"
      style={{
        marginHorizontal: space.groupInset,
        flexDirection: 'row',
        backgroundColor: palette.field,
        borderRadius: 9,
        padding: 2,
      }}
    >
      {options.map((o) => {
        const selected = o.value === value;
        return (
          <Pressable
            key={o.value}
            accessibilityRole="tab"
            accessibilityLabel={o.label}
            accessibilityState={{ selected }}
            onPress={() => onChange(o.value)}
            style={{
              flex: 1,
              minHeight: 32,
              alignItems: 'center',
              justifyContent: 'center',
              borderRadius: 7,
              backgroundColor: selected ? palette.surface : 'transparent',
              shadowColor: palette.shadow,
              shadowOpacity: selected ? 0.08 : 0,
              shadowRadius: 4,
              shadowOffset: { width: 0, height: 1 },
            }}
          >
            <Text className={`text-footnote ${selected ? 'font-semibold' : ''} text-label`}>
              {o.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}
