import IconChevronRight from '@tabler/icons-react-native/IconChevronRight';
import type { ReactNode } from 'react';
import { Text, View } from 'react-native';

import { Press } from './Press';

import { palette, space } from '@/theme';

import { Separator, useRowPosition } from './Section';

/**
 * default: 본문색 · muted: 끝낸 항목(보조색) · accent: 동작 줄(파랑 글자)
 * danger: 목록 맨 아래 따로 둔 위험 동작 줄(새로 시작·삭제)
 */
export type RowTone = 'default' | 'muted' | 'accent' | 'danger';

const TITLE_CLASS: Record<RowTone, string> = {
  default: 'text-label',
  muted: 'text-secondary',
  accent: 'text-accent',
  danger: 'text-danger',
};

/**
 * 목록 줄: 왼쪽(체크 원·아이콘) · 본문(제목 + 회색 보조 한 줄) · 오른쪽(값·상태) · ›.
 * 최소 높이 52, 좌우 18. 구분선은 글자 시작 위치부터(왼쪽 요소가 있으면 60, 없으면 18).
 * onPress가 있으면 오른쪽에 ›를 붙인다(파란 동작 줄은 빼고).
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
  strike,
  bold,
  subtitleLines = 1,
  chevron,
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
  /** 이미 넣은 기록처럼 취소선 */
  strike?: boolean;
  /** 동작 줄을 굵게 */
  bold?: boolean;
  subtitleLines?: number;
  /** ›를 붙일지. 기본: 누를 수 있고 동작 줄(accent)이 아니면 붙인다. */
  chevron?: boolean;
}) {
  const showChevron = chevron ?? (!!onPress && tone !== 'accent' && tone !== 'danger');
  const { last } = useRowPosition();
  const leading = left ? space.rowLeading : space.rowInset;
  const body = (
    <>
      {left ? (
        <View
          className="items-center justify-center"
          style={{
            width: space.rowIconSize,
            marginLeft: space.rowLeftInset,
            marginRight: space.rowIconGap,
          }}
        >
          {left}
        </View>
      ) : null}
      <View
        testID={testID ? `${testID}-body` : undefined}
        className="flex-1 flex-row items-center gap-2 py-3"
        style={{ paddingLeft: left ? 0 : space.rowInset, paddingRight: space.rowInset }}
      >
        <View className="flex-1">
          <Text
            className={`text-body ${TITLE_CLASS[tone]} ${bold ? 'font-semibold' : ''} ${strike ? 'line-through' : ''}`}
            numberOfLines={titleLines}
          >
            {title}
          </Text>
          {subtitle ? (
            <Text className="mt-0.5 text-sub text-secondary" numberOfLines={subtitleLines}>
              {subtitle}
            </Text>
          ) : null}
        </View>
        {right}
        {showChevron ? (
          <IconChevronRight
            testID={testID ? `${testID}-chevron` : undefined}
            size={18}
            color={palette.tertiary}
            strokeWidth={2.4}
          />
        ) : null}
      </View>
      {last ? null : (
        <Separator testID={testID ? `${testID}-separator` : undefined} left={leading} />
      )}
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
    <Press
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      style={[rowStyle, disabled ? { opacity: 0.4 } : null]}
      pressedStyle={{ backgroundColor: palette.pressed }}
    >
      {body}
    </Press>
  );
}
