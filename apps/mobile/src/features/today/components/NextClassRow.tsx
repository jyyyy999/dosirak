import IconChevronRight from '@tabler/icons-react-native/IconChevronRight';
import { Text, View } from 'react-native';

import { Press } from '@/components/ios';

import { courseColor } from '@/lib/timetable';
import { palette, space } from '@/theme';

import type { TodayItem } from '../api';
import { classSubtitle, untilLabel } from '../sections';
import { clockOf } from '../view';

/** 수업 줄에 필요한 값. 오늘 항목(TodayItem)과 아침 브리핑 첫 일정이 같이 쓴다. */
export type ClassLike = Pick<TodayItem, 'id' | 'title'> & {
  time: string | null;
  subtitle?: string;
  end_time?: string | null;
  now?: boolean;
  deeplink?: string | null;
};

/** 다음 수업 한 줄: 시각(22, 숫자 고정폭) + 남은 시간 · 색 막대 3px · 과목명 + 강의실. */
export function NextClassRow<T extends ClassLike>({
  item,
  now,
  onOpen,
  testID,
}: {
  item: T;
  now: Date;
  onOpen?: (item: T) => void;
  testID?: string;
}) {
  const subtitle = classSubtitle(item);
  const openable = !!(onOpen && item.deeplink);
  return (
    <Press
      testID={testID ?? `today-item-${item.id}`}
      accessibilityRole={openable ? 'button' : undefined}
      disabled={!openable}
      onPress={() => onOpen?.(item)}
      style={{
        minHeight: space.rowMin,
        flexDirection: 'row',
        alignItems: 'stretch',
        paddingHorizontal: space.rowInset,
        paddingVertical: 12,
        gap: 12,
      }}
      pressedStyle={{ backgroundColor: palette.pressed }}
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
    </Press>
  );
}
