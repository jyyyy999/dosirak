import IconChevronRight from '@tabler/icons-react-native/IconChevronRight';
import type { ReactNode } from 'react';
import { Pressable, Text, View } from 'react-native';

import { palette, space } from '@/theme';

import { Separator, useRowPosition } from './Section';

/** default: 본문색 · muted: 끝낸 항목(보조색) · accent: 동작 줄(파랑 글자) */
export type RowTone = 'default' | 'muted' | 'accent';

const TITLE_CLASS: Record<RowTone, string> = {
  default: 'text-label',
  muted: 'text-secondary',
  accent: 'text-accent',
};

/**
 * 목록 줄: 왼쪽(체크 원·아이콘) · 본문(제목 + 회색 보조 한 줄) · 오른쪽(값·상태) · ›.
 * 최소 높이 52, 좌우 18. 구분선은 본문 시작 위치부터(왼쪽 요소가 있으면 52).
 * onPress가 있으면 오른쪽에 ›를 붙인다.
 */
export function ListRow({
  title,
  subtitle,
  left,
  right,
  onPress,
  tone = 'default',
  disabled,
  testID,
  accessibilityLabel,
  titleLines = 2,
}: {
  title: string;
  subtitle?: string | null;
  left?: ReactNode;
  right?: ReactNode;
  onPress?: () => void;
  tone?: RowTone;
  disabled?: boolean;
  testID?: string;
  accessibilityLabel?: string;
  titleLines?: number;
}) {
  const { last } = useRowPosition();
  const leading = left ? space.rowLeading : space.rowInset;
  const body = (
    <>
      {left ? (
        <View
          className="items-center justify-center"
          style={{ width: space.rowLeading - space.rowInset, marginLeft: space.rowInset }}
        >
          {left}
        </View>
      ) : null}
      <View
        className="flex-1 flex-row items-center gap-2 py-3"
        style={{ paddingLeft: left ? 0 : space.rowInset, paddingRight: space.rowInset }}
      >
        <View className="flex-1">
          <Text className={`text-body ${TITLE_CLASS[tone]}`} numberOfLines={titleLines}>
            {title}
          </Text>
          {subtitle ? (
            <Text className="mt-0.5 text-sub text-secondary" numberOfLines={1}>
              {subtitle}
            </Text>
          ) : null}
        </View>
        {right}
        {onPress ? (
          <IconChevronRight
            testID={testID ? `${testID}-chevron` : undefined}
            size={18}
            color={palette.tertiary}
            strokeWidth={2.4}
          />
        ) : null}
      </View>
      {last ? null : <Separator left={leading} />}
    </>
  );
  const rowStyle = { minHeight: space.rowMin, flexDirection: 'row' as const };
  if (!onPress) {
    return (
      <View testID={testID} accessibilityLabel={accessibilityLabel} style={rowStyle}>
        {body}
      </View>
    );
  }
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        rowStyle,
        pressed ? { backgroundColor: palette.pressed } : null,
        disabled ? { opacity: 0.4 } : null,
      ]}
    >
      {body}
    </Pressable>
  );
}
