import { Pressable, Text, View } from 'react-native';

import { CheckCircle, ListRow } from '@/components/ios';

import type { TodayItem } from '../api';
import { isUnsubmitted, todoSubtitle } from '../sections';
import { checkAction, snoozeAction } from '../view';

/** 오늘 할 일 한 줄: 체크 원 · 제목/보조 줄 · 미제출·미루기 · ›(열 곳이 있으면). */
export function TodayTaskRow({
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
  const unsubmitted = isUnsubmitted(item);
  return (
    <ListRow
      testID={`today-item-${item.id}`}
      title={item.title}
      subtitle={todoSubtitle(item, day)}
      tone={item.done || item.past ? 'muted' : 'default'}
      left={
        check ? (
          <CheckCircle
            checked={item.done}
            label={`${item.title} ${check.label}`}
            disabled={busy}
            onPress={() => onAction(item, check.id)}
          />
        ) : (
          // 버튼이 없는 항목도 제목 줄을 맞춘다.
          <View style={{ width: 24 }} />
        )
      }
      right={
        unsubmitted || snooze ? (
          <View className="flex-row items-center gap-3">
            {unsubmitted ? <Text className="text-sub text-danger">미제출</Text> : null}
            {snooze ? (
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={`${item.title} ${snooze.label}`}
                accessibilityState={{ disabled: !!busy }}
                disabled={busy}
                hitSlop={12}
                onPress={() => onAction(item, snooze.id)}
              >
                <Text className="text-sub text-accent">{snooze.label}</Text>
              </Pressable>
            ) : null}
          </View>
        ) : null
      }
      onPress={onOpen && item.deeplink ? () => onOpen(item) : undefined}
    />
  );
}
