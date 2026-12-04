import { Pressable, Text, View } from 'react-native';

import type { TodayItem } from '../api';
import { checkAction, clockOf, reminderClock, sourceLabel, snoozeAction } from '../view';

/** 타임라인 항목 한 줄: 시각 · 체크 · 제목/부제/출처 · 미루기 */
export function TodayItemRow({
  item,
  day,
  onAction,
  onOpen,
  busy,
}: {
  item: TodayItem;
  day: string;
  onAction: (item: TodayItem, action: string) => void;
  onOpen?: (item: TodayItem) => void;
  busy?: boolean;
}) {
  const check = checkAction(item);
  const snooze = snoozeAction(item);
  const source = sourceLabel(item.source);
  const dimmed = item.done || item.past;
  return (
    <View
      testID={`today-item-${item.id}`}
      className={`flex-row items-start gap-3 py-3 ${item.now ? 'rounded-lg bg-blue-50' : ''}`}
      style={dimmed ? { opacity: 0.6 } : undefined}
    >
      <View className="w-14 pt-0.5">
        {item.time ? (
          <Text className={`text-sm font-semibold ${item.now ? 'text-blue-700' : 'text-gray-500'}`}>
            {clockOf(item.time)}
          </Text>
        ) : null}
        {item.end_time ? (
          <Text className="text-xs text-gray-500">~{clockOf(item.end_time)}</Text>
        ) : null}
      </View>
      {check ? (
        <Pressable
          accessibilityRole="checkbox"
          accessibilityLabel={`${item.title} ${check.label}`}
          accessibilityState={{ checked: item.done, disabled: busy }}
          disabled={busy}
          onPress={() => onAction(item, check.id)}
          className={`mt-0.5 h-6 w-6 items-center justify-center rounded-full border-2 ${item.done ? 'border-blue-500 bg-blue-500' : 'border-gray-300'}`}
        >
          {item.done ? <Text className="text-xs font-bold text-white">✓</Text> : null}
        </Pressable>
      ) : (
        <View className="mt-2 h-2 w-6 items-center">
          <View className={`h-2 w-2 rounded-full ${item.now ? 'bg-blue-600' : 'bg-gray-300'}`} />
        </View>
      )}
      <Pressable
        className="flex-1"
        disabled={!onOpen || !item.deeplink}
        onPress={() => onOpen?.(item)}
      >
        <Text
          className={`text-base font-medium ${item.done ? 'text-gray-400 line-through' : 'text-gray-900'}`}
          numberOfLines={2}
        >
          {item.title}
        </Text>
        {item.now ? (
          <Text className="mt-0.5 text-xs font-semibold text-blue-700">진행 중</Text>
        ) : null}
        {item.subtitle ? (
          <Text
            className={`mt-0.5 text-sm ${item.overdue ? 'text-red-500' : 'text-gray-500'}`}
            numberOfLines={2}
          >
            {item.subtitle}
          </Text>
        ) : null}
        {source ? <Text className="mt-1 text-xs text-gray-400">{source}</Text> : null}
        {item.reminders?.map((reminder) => {
          const clock = reminderClock(reminder.time, day);
          return (
            <Text
              key={reminder.id}
              accessibilityLabel={`알림 ${clock}`}
              className="mt-1 text-xs text-gray-500"
            >
              🔔 {clock}
            </Text>
          );
        })}
      </Pressable>
      {snooze ? (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${item.title} ${snooze.label}`}
          disabled={busy}
          onPress={() => onAction(item, snooze.id)}
          className="rounded-lg bg-gray-100 px-2.5 py-1.5"
        >
          <Text className="text-xs font-semibold text-gray-600">{snooze.label}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}
