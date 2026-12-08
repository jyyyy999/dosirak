import { ScrollView, Text, View } from 'react-native';

import { palette, radius, space } from '@/theme';

import { Press } from './Press';

const ROW = 40;
const VISIBLE = 5;
const pad = (n: number) => String(n).padStart(2, '0');

/** "HH:MM" → [시, 분]. 잘못되면 09:00. */
export function splitClock(value: string): [number, number] {
  const match = /^(\d{2}):(\d{2})$/.exec(value);
  if (!match) return [9, 0];
  return [Math.min(23, Number(match[1])), Math.min(59, Number(match[2]))];
}

export function joinClock(hour: number, minute: number): string {
  return `${pad(hour)}:${pad(minute)}`;
}

function Column({
  label,
  values,
  selected,
  onSelect,
}: {
  label: string;
  values: number[];
  selected: number;
  onSelect: (value: number) => void;
}) {
  const index = Math.max(0, values.indexOf(selected));
  return (
    <ScrollView
      style={{ height: ROW * VISIBLE, flex: 1 }}
      contentOffset={{ x: 0, y: Math.max(0, index - 2) * ROW }}
      showsVerticalScrollIndicator={false}
    >
      {values.map((value) => {
        const on = value === selected;
        return (
          <Press
            key={value}
            accessibilityRole="button"
            accessibilityLabel={`${value}${label}`}
            accessibilityState={{ selected: on }}
            onPress={() => onSelect(value)}
            style={{ height: ROW, alignItems: 'center', justifyContent: 'center' }}
            pressedStyle={{ backgroundColor: palette.pressed }}
          >
            <Text
              className={`text-body ${on ? 'font-semibold text-accent' : 'text-secondary'}`}
              style={{ fontVariant: ['tabular-nums'] }}
            >
              {pad(value)}
            </Text>
          </Press>
        );
      })}
    </ScrollView>
  );
}

/**
 * 시·분 고르기(시 0–23, 분 5분 단위 + 지금 값). 흰 그룹 안에 두 열을 나란히 둔다.
 * 값은 "HH:MM"(Asia/Seoul 벽시계).
 */
export function ClockPicker({
  value,
  onChange,
  minuteStep = 5,
}: {
  value: string;
  onChange: (value: string) => void;
  minuteStep?: number;
}) {
  const [hour, minute] = splitClock(value);
  const steps = Array.from({ length: Math.ceil(60 / minuteStep) }, (_, i) => i * minuteStep);
  const minutes = steps.includes(minute) ? steps : [...steps, minute].sort((a, b) => a - b);
  return (
    <View
      className="flex-row bg-surface"
      style={{ marginHorizontal: space.groupInset, borderRadius: radius.group }}
    >
      <Column
        label="시"
        values={Array.from({ length: 24 }, (_, i) => i)}
        selected={hour}
        onSelect={(h) => onChange(joinClock(h, minute))}
      />
      <Column
        label="분"
        values={minutes}
        selected={minute}
        onSelect={(m) => onChange(joinClock(hour, m))}
      />
    </View>
  );
}
