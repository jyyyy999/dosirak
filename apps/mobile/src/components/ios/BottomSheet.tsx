import type { ReactNode } from 'react';
import { Modal, Pressable, ScrollView, View } from 'react-native';

import { palette, radius } from '@/theme';

import { SheetHeader } from './SheetHeader';

/** 시트 좌우 띄움(RULES: 모서리 38, 좌우 8 띄움). */
const SIDE = 8;

/**
 * 아래에서 올라오는 시트: 어두운 막 위에 모서리 38·좌우 8 띄운 바탕(#F2F2F7) + SheetHeader.
 * 막을 누르면 취소와 같다. 내용은 Section으로 채운다.
 */
export function BottomSheet({
  visible,
  title,
  onCancel,
  onConfirm,
  confirmLabel,
  confirmDisabled,
  confirmTestID,
  testID,
  children,
}: {
  visible: boolean;
  title: string;
  onCancel: () => void;
  onConfirm: () => void;
  confirmLabel: string;
  confirmDisabled?: boolean;
  confirmTestID?: string;
  testID?: string;
  children: ReactNode;
}) {
  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onCancel}>
      <Pressable
        accessibilityLabel="닫기"
        style={{ flex: 1, backgroundColor: palette.scrim }}
        onPress={onCancel}
      />
      <View
        testID={testID}
        className="bg-grouped pb-8"
        style={{
          position: 'absolute',
          left: SIDE,
          right: SIDE,
          bottom: SIDE,
          borderRadius: radius.sheet,
          maxHeight: '85%',
        }}
      >
        <SheetHeader
          title={title}
          onCancel={onCancel}
          onConfirm={onConfirm}
          confirmLabel={confirmLabel}
          confirmDisabled={confirmDisabled}
          confirmTestID={confirmTestID}
        />
        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ paddingTop: 8 }}>
          {children}
        </ScrollView>
      </View>
    </Modal>
  );
}
