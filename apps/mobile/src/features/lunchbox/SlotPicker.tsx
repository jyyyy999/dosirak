import { useState } from 'react';
import { Text, TextInput, View } from 'react-native';
import { chip } from './catalog';
import { Chip, TimeWheel } from './FriendlyControls';
import { days, slotLabel, type Slot, type Choice } from './slots';

const wrap = 'flex-row flex-wrap items-center gap-2';
const input = 'min-w-20 rounded-xl border border-gray-300 bg-white px-4 py-3 text-lg';
export function SlotPicker({
  slot,
  value,
  onChange,
  fields = [],
  timing = '',
}: {
  slot: Slot;
  value: unknown;
  onChange: (v: unknown) => void;
  fields?: Choice[];
  /** 시점 목록 칩 숫자 뒤에 붙일 말(예: " 전") */
  timing?: string;
}) {
  const [editingIndex, setEditingIndex] = useState<number | null>(null),
    [cursor, setCursor] = useState<{ start: number; end: number }>();
  const [typedNumber, setTypedNumber] = useState<string | null>(null);
  const list: unknown[] = Array.isArray(value) ? value : [];
  const toggle = (v: unknown) =>
    onChange(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  if (slot.kind === 'weekdays')
    return (
      <View className={wrap}>
        {[
          ['매일', days],
          ['평일', days.slice(0, 5)],
          ['주말', days.slice(5)],
        ].map(([label, items]) => {
          const values = (items as typeof days).map((d) => d.value);
          return (
            <Chip
              key={String(label)}
              label={String(label)}
              selected={values.length === list.length && values.every((v) => list.includes(v))}
              onPress={() => onChange(values)}
            />
          );
        })}
        {days.map((d) => (
          <Chip
            key={d.value}
            label={d.label}
            selected={list.includes(d.value)}
            onPress={() => toggle(d.value)}
          />
        ))}
      </View>
    );
  if (['collection', 'field', 'values'].includes(slot.kind))
    return (
      <View className={wrap}>
        {slot.options?.length ? (
          slot.options.map((o) => (
            <Chip
              key={String(o.value)}
              check={slot.kind === 'values'}
              label={o.label}
              icon={
                slot.kind === 'collection' ? 'record' : slot.kind === 'field' ? 'field' : undefined
              }
              selected={slot.multiple ? list.includes(o.value) : o.value === value}
              onPress={() => (slot.multiple ? toggle(o.value) : onChange(o.value))}
            />
          ))
        ) : (
          <Text>선택할 항목이 없어요. 냉장고에서 기록을 먼저 만들어 주세요.</Text>
        )}
      </View>
    );
  if (slot.multiple || slot.kind === 'times') {
    const child = {
      ...slot,
      multiple: false,
      kind: slot.kind === 'times' ? ('time' as const) : slot.kind,
    };
    const timed = timing !== '' || child.kind === 'duration' || /시점/.test(slot.title);
    return (
      <View className="gap-3">
        <View className={wrap}>
          {list.map((v, i) => (
            <Chip
              key={i}
              selected
              label={slotLabel(child, v) + (typeof v === 'number' ? timing : '') + ' ✕'}
              accessibilityLabel={
                slotLabel(child, v) + (typeof v === 'number' ? timing : '') + ' 지우기'
              }
              onPress={() => {
                setEditingIndex(null);
                onChange(list.filter((_, j) => i !== j));
              }}
            />
          ))}
        </View>
        {editingIndex !== null && editingIndex < list.length ? (
          <>
            <SlotPicker
              slot={child}
              value={list[editingIndex]}
              onChange={(v) => onChange(list.map((entry, i) => (i === editingIndex ? v : entry)))}
              fields={fields}
            />
            <Chip
              label="선택 완료"
              onPress={() => {
                setEditingIndex(null);
              }}
            />
          </>
        ) : (
          <Chip
            label={timed ? '+ 시점 추가' : child.kind === 'time' ? '+ 시간 추가' : '+ 선택 추가'}
            onPress={() => {
              const first =
                child.kind === 'time'
                  ? '09:00'
                  : ['duration', 'number'].includes(child.kind)
                    ? (child.minimum ?? 1)
                    : '';
              onChange([...list, first]);
              setEditingIndex(list.length);
            }}
          />
        )}
      </View>
    );
  }
  if (slot.kind === 'time')
    return <TimeWheel value={String(value ?? '09:00')} onChange={onChange} />;
  if (slot.kind === 'number' || slot.kind === 'duration') {
    const n = Number(value ?? 0),
      step = slot.step ?? 1;
    function adjust(next: number) {
      setTypedNumber(null);
      onChange(
        Math.min(slot.maximum ?? Infinity, Math.max(slot.minimum ?? 0, Number(next.toFixed(4)))),
      );
    }
    return (
      <View className="gap-3">
        {slot.kind === 'duration' && (
          <View className={wrap}>
            {[10, 30, 60, 180].map((v, i) => (
              <Chip
                key={v}
                label={['10분', '30분', '1시간', '3시간'][i]!}
                selected={n === v}
                onPress={() => adjust(v)}
              />
            ))}
          </View>
        )}
        <View className={wrap}>
          <Chip label="줄이기" onPress={() => adjust(n - step)} />
          <TextInput
            accessibilityLabel={slot.title + ' 직접 입력'}
            keyboardType="decimal-pad"
            className={input}
            value={typedNumber ?? (value == null ? '' : String(value))}
            onBlur={() => setTypedNumber(null)}
            onChangeText={(t) => {
              setTypedNumber(t);
              if (!t) onChange(null);
              else if (Number.isFinite(Number(t))) onChange(Number(t));
            }}
          />
          <Text>{slot.unit}</Text>
          <Chip label="늘리기" onPress={() => adjust(n + step)} />
        </View>
      </View>
    );
  }
  const raw = String(value ?? ''),
    template = slot.kind === 'text_template';
  const tokens = [...fields];
  if (template) {
    for (const match of raw.matchAll(/\{([^{}]+)\}/g)) {
      const key = match[1]!;
      if (!tokens.some((f) => f.value === key))
        tokens.push({ value: key, label: '기록 항목 ' + (tokens.length + 1) });
    }
  }
  const shown = template
    ? raw.replace(
        /\{([^{}]+)\}/g,
        (_, k) => '{' + (tokens.find((f) => f.value === k)?.label ?? '기록 항목') + '}',
      )
    : raw;
  const change = (s: string) =>
    onChange(
      template
        ? s.replace(/\{([^{}]+)\}/g, (whole, label) => {
            const f = tokens.find((x) => x.label === label);
            return f ? '{' + f.value + '}' : whole;
          })
        : s,
    );
  return (
    <View className="gap-3">
      <TextInput
        accessibilityLabel={slot.title}
        className={input}
        multiline
        value={shown}
        onSelectionChange={(e) => setCursor(e.nativeEvent.selection)}
        onChangeText={change}
      />
      {template && (
        <View className={wrap}>
          {fields.map((f) => (
            <Chip
              key={String(f.value)}
              label={f.label}
              icon="field"
              onPress={() => change(chip(shown, f.label, cursor?.start, cursor?.end))}
            />
          ))}
        </View>
      )}
    </View>
  );
}
