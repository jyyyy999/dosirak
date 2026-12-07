import IconChevronRight from '@tabler/icons-react-native/IconChevronRight';
import { Pressable, Text, View } from 'react-native';

import { courseColor } from '@/lib/timetable';
import { palette, space } from '@/theme';

import type { TodayItem } from '../api';
import { classSubtitle, untilLabel } from '../sections';
import { clockOf } from '../view';

/** 다음 수업 한 줄: 시각(22, 숫자 고정폭) + 남은 시간 · 색 막대 3px · 과목명 + 강의실. */
export function NextClassRow({
  item,
  now,
  onOpen,
}: {
  item: TodayItem;
  now: Date;
  onOpen?: (item: TodayItem) => void;
}) {
  const subtitle = classSubtitle(item);
  const openable = !!(onOpen && item.deeplink);
  return (
    <Pressable
      testID={`today-item-${item.id}`}
      accessibilityRole={openable ? 'button' : undefined}
      disabled={!openable}
      onPress={() => onOpen?.(item)}
      style={({ pressed }) => ({
        minHeight: space.rowMin,
        flexDirection: 'row',
        alignItems: 'stretch',
        paddingHorizontal: space.rowInset,
        paddingVertical: 12,
        gap: 12,
        backgroundColor: pressed ? palette.pressed : undefined,
      })}
    >
      <View style={{ minWidth: 64 }}>
        {item.time ? (
          <Text
            className="text-figure font-semibold text-label"
            style={{ fontVariant: ['tabular-nums'] }}
          >
            {clockOf(item.time)}
          </Text>
        ) : null}
        <Text className={`text-footnote ${item.now ? 'text-accent' : 'text-secondary'}`}>
          {item.now ? '진행 중' : item.time ? untilLabel(item.time, now) : ''}
        </Text>
      </View>
      <View style={{ width: 3, borderRadius: 1.5, backgroundColor: courseColor(item.title).fg }} />
      <View className="flex-1 justify-center">
        <Text className="text-body font-semibold text-label" numberOfLines={1}>
          {item.title}
        </Text>
        {subtitle ? (
          <Text className="mt-0.5 text-sub text-secondary" numberOfLines={1}>
            {subtitle}
          </Text>
        ) : null}
      </View>
      {openable ? (
        <View className="justify-center">
          <IconChevronRight size={18} color={palette.tertiary} strokeWidth={2.4} />
        </View>
      ) : null}
    </Pressable>
  );
}
