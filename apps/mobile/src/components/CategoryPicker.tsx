import { Modal, Pressable, Text, View } from 'react-native';

import { categoryEmoji, DEFAULT_CATEGORIES } from '@/lib/ledger';

import { Chip } from './ui';

/** 아래에서 올라오는 카테고리 선택 시트 */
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
      <Pressable className="flex-1 bg-black/30" onPress={onClose} accessibilityLabel="닫기" />
      <View className="rounded-t-3xl bg-white px-5 pb-10 pt-5">
        <Text className="mb-4 text-lg font-bold text-gray-900">카테고리</Text>
        <View className="flex-row flex-wrap gap-2">
          {categories.map((c) => (
            <Chip
              key={c}
              label={`${categoryEmoji(c)} ${c}`}
              selected={c === current}
              onPress={() => onSelect(c)}
            />
          ))}
        </View>
      </View>
    </Modal>
  );
}
