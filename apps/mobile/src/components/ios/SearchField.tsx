import IconSearch from '@tabler/icons-react-native/IconSearch';
import { TextInput, View } from 'react-native';

import { palette, radius, space } from '@/theme';

/** 큰 제목 아래 회색 검색 칸(높이 36, 모서리 10). */
export function SearchField({
  value,
  onChangeText,
  placeholder = '검색',
}: {
  value: string;
  onChangeText: (text: string) => void;
  placeholder?: string;
}) {
  return (
    <View
      style={{
        marginHorizontal: space.groupInset,
        marginBottom: space.section - 8,
        height: 36,
        borderRadius: radius.field,
        backgroundColor: palette.field,
        flexDirection: 'row',
        alignItems: 'center',
        paddingHorizontal: 8,
        gap: 6,
      }}
    >
      <IconSearch size={17} color={palette.secondary} strokeWidth={2} />
      <TextInput
        accessibilityLabel={placeholder}
        className="flex-1 text-body text-label"
        placeholder={placeholder}
        placeholderTextColor={palette.secondary}
        value={value}
        onChangeText={onChangeText}
        autoCorrect={false}
        clearButtonMode="while-editing"
        returnKeyType="search"
      />
    </View>
  );
}
