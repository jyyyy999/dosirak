import IconCheck from '@tabler/icons-react-native/IconCheck';
import { Modal, Pressable, ScrollView, Text, View } from 'react-native';

import { ColorDot, ListRow, Section } from '@/components/ios';
import { categoryColor, DEFAULT_CATEGORIES } from '@/lib/ledger';
import { palette, radius } from '@/theme';

/** 아래에서 올라오는 분류 선택 시트. 고른 분류는 오른쪽 파란 ✓. */
export function CategoryPicker({
  visible,
  current,
  categories = DEFAULT_CATEGORIES,
  onSelect,
  onClose,
}: {
  visible: boolean;
  current?: string | null;
  categories?: readonly string[];
  onSelect: (category: string) => void;
  onClose: () => void;
}) {
  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <Pressable
        style={{ flex: 1, backgroundColor: palette.scrim }}
        onPress={onClose}
        accessibilityLabel="닫기"
      />
      <View
        className="bg-grouped pb-8 pt-5"
        style={{ borderTopLeftRadius: radius.sheet, borderTopRightRadius: radius.sheet }}
      >
        <Text className="mb-3 text-center text-body font-semibold text-label">분류</Text>
        <ScrollView style={{ maxHeight: 420 }}>
          <Section>
            {categories.map((c) => (
              <ListRow
                key={c}
                title={c}
                left={<ColorDot color={categoryColor(c)} />}
                right={
                  c === current ? (
                    <IconCheck size={20} color={palette.accent} strokeWidth={2.4} />
                  ) : null
                }
                chevron={false}
                onPress={() => onSelect(c)}
              />
            ))}
          </Section>
        </ScrollView>
      </View>
    </Modal>
  );
}
