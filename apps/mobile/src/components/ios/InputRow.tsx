import type { ReactNode } from 'react';
import { Text, TextInput, View, type TextInputProps } from 'react-native';

import { palette, space } from '@/theme';

import { Separator, useRowPosition } from './Section';

/**
 * 그룹 안 입력 줄. 왼쪽 이름(있으면) + 오른쪽 입력칸. 줄 높이 52 이상.
 * 오류는 줄 아래 빨강 꼬리말로 보여준다(빨강은 오류·마감에만).
 */
export function InputRow({
  label,
  error,
  right,
  testID,
  ...input
}: TextInputProps & {
  label?: string;
  error?: string | null;
  right?: ReactNode;
}) {
  const { last } = useRowPosition();
  return (
    <View style={{ minHeight: space.rowMin, justifyContent: 'center' }}>
      <View
        className="flex-row items-center gap-3"
        style={{ paddingHorizontal: space.rowInset, minHeight: space.rowMin }}
      >
        {label ? <Text className="text-body text-label">{label}</Text> : null}
        <TextInput
          testID={testID}
          accessibilityLabel={input.accessibilityLabel ?? label}
          className={`flex-1 py-3 text-body text-label ${label ? 'text-right' : ''}`}
          placeholderTextColor={palette.secondary}
          style={{ fontVariant: ['tabular-nums'] }}
          {...input}
        />
        {right}
      </View>
      {error ? (
        <Text
          accessibilityLiveRegion="polite"
          className="pb-2 text-footnote text-danger"
          style={{ paddingHorizontal: space.rowInset }}
        >
          {error}
        </Text>
      ) : null}
      {last ? null : <Separator left={space.rowInset} />}
    </View>
  );
}
