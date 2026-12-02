/**
 * 필드 type별 입력 컴포넌트. 스키마의 필드 하나를 받아 맞는 입력을 그린다.
 * 값은 문자열·불리언·문자열 목록(form.ts의 DraftValue)으로만 주고받는다.
 */
import { useState, type JSX, type ReactNode } from 'react';
import { Pressable, Text, TextInput, View, type KeyboardTypeOptions } from 'react-native';

import { Chip } from '@/components/ui';
import { addDays, seoulDateKey } from '@/lib/format';

import { formatSeoulDateTime, type DraftValue } from '../form';
import { isMoneyField } from '../schema';
import type { CollectionField } from '../types';

const INPUT_CLASS = 'flex-1 py-3.5 text-base text-gray-900';
const PLACEHOLDER = '#B0B8C1';

type InputProps = {
  field: CollectionField;
  value: DraftValue | undefined;
  onChange: (value: DraftValue) => void;
  error?: string | null;
  /** 같은 화면에 폼이 여러 개일 때(후보 미리보기) testID 앞에 붙인다. */
  idPrefix?: string;
  now?: Date;
};

function Label({ field }: { field: CollectionField }) {
  return (
    <View className="flex-row items-center gap-1.5">
      <Text className="text-sm font-medium text-gray-500">
        {field.label}
        {field.unit && field.type !== 'duration_min' ? ` (${field.unit})` : ''}
      </Text>
      {field.required ? null : <Text className="text-xs text-gray-400">선택</Text>}
    </View>
  );
}

function Box({
  children,
  error,
  suffix,
}: {
  children: ReactNode;
  error?: boolean;
  suffix?: string | null;
}) {
  return (
    <View
      className={`flex-row items-center rounded-2xl bg-gray-100 px-4 ${error ? 'border border-red-400' : ''}`}
    >
      {children}
      {suffix ? <Text className="ml-2 text-base text-gray-500">{suffix}</Text> : null}
    </View>
  );
}

function asText(value: DraftValue | undefined): string {
  return typeof value === 'string' ? value : '';
}

function TextBox({
  testID,
  label,
  value,
  onChange,
  placeholder,
  keyboardType,
  suffix,
  error,
}: {
  testID: string;
  label: string;
  value: string;
  onChange: (text: string) => void;
  placeholder?: string;
  keyboardType?: KeyboardTypeOptions;
  suffix?: string | null;
  error?: boolean;
}) {
  return (
    <Box error={error} suffix={suffix}>
      <TextInput
        testID={testID}
        accessibilityLabel={label}
        className={INPUT_CLASS}
        placeholderTextColor={PLACEHOLDER}
        placeholder={placeholder}
        keyboardType={keyboardType}
        value={value}
        onChangeText={onChange}
      />
    </Box>
  );
}

function NumberInput({ field, value, onChange, error, idPrefix = '' }: InputProps) {
  const money = isMoneyField(field);
  return (
    <TextBox
      testID={`${idPrefix}field-${field.key}`}
      label={field.label}
      value={asText(value)}
      onChange={onChange}
      placeholder={money ? '0' : field.type === 'integer' ? '정수' : '숫자'}
      keyboardType={field.type === 'number' ? 'decimal-pad' : 'number-pad'}
      suffix={field.unit}
      error={Boolean(error)}
    />
  );
}

function DurationInput({ field, value, onChange, error, idPrefix = '' }: InputProps) {
  const [hours = '', minutes = ''] = asText(value).split(':');
  const set = (h: string, m: string) => onChange(h || m ? `${h}:${m}` : '');
  return (
    <View className="flex-row gap-2">
      <View className="flex-1">
        <TextBox
          testID={`${idPrefix}field-${field.key}-hours`}
          label={`${field.label} 시간`}
          value={hours}
          onChange={(h) => set(h.replace(/[^0-9]/g, ''), minutes)}
          placeholder="0"
          keyboardType="number-pad"
          suffix="시간"
          error={Boolean(error)}
        />
      </View>
      <View className="flex-1">
        <TextBox
          testID={`${idPrefix}field-${field.key}-minutes`}
          label={`${field.label} 분`}
          value={minutes}
          onChange={(m) => set(hours, m.replace(/[^0-9]/g, ''))}
          placeholder="0"
          keyboardType="number-pad"
          suffix="분"
          error={Boolean(error)}
        />
      </View>
    </View>
  );
}

function BoolInput({ field, value, onChange, idPrefix = '' }: InputProps) {
  // 한 번 더 누르면 선택을 풀어 "값 없음"으로 돌아간다(필수가 아닐 때).
  const pick = (next: boolean) => onChange(value === next && !field.required ? null : next);
  return (
    <View className="flex-row gap-2" testID={`${idPrefix}field-${field.key}`}>
      <Chip label="예" selected={value === true} onPress={() => pick(true)} />
      <Chip label="아니오" selected={value === false} onPress={() => pick(false)} />
    </View>
  );
}

function SelectInput({ field, value, onChange, idPrefix = '' }: InputProps) {
  return (
    <View className="flex-row flex-wrap gap-2" testID={`${idPrefix}field-${field.key}`}>
      {(field.options ?? []).map((option) => (
        <Chip
          key={option}
          label={option}
          selected={value === option}
          onPress={() => onChange(value === option && !field.required ? null : option)}
        />
      ))}
    </View>
  );
}

function TagsInput({ field, value, onChange, error, idPrefix = '' }: InputProps) {
  const tags = Array.isArray(value) ? value : [];
  const [draft, setDraft] = useState('');
  const toggle = (tag: string) =>
    onChange(tags.includes(tag) ? tags.filter((t) => t !== tag) : [...tags, tag]);

  if (field.options?.length) {
    return (
      <View className="flex-row flex-wrap gap-2" testID={`${idPrefix}field-${field.key}`}>
        {field.options.map((option) => (
          <Chip
            key={option}
            label={option}
            selected={tags.includes(option)}
            onPress={() => toggle(option)}
          />
        ))}
      </View>
    );
  }

  // 자유 태그: 쉼표·엔터로 추가하고, 칩을 누르면 뺀다.
  const commit = (text: string) => {
    const added = text
      .split(',')
      .map((t) => t.trim())
      .filter((t) => t && !tags.includes(t));
    if (added.length) onChange([...tags, ...added]);
    setDraft('');
  };
  return (
    <View className="gap-2">
      {tags.length ? (
        <View className="flex-row flex-wrap gap-2">
          {tags.map((tag) => (
            <Pressable
              key={tag}
              accessibilityLabel={`${tag} 태그 빼기`}
              onPress={() => toggle(tag)}
              className="flex-row items-center rounded-full bg-blue-50 px-3 py-2"
            >
              <Text className="text-sm font-medium text-blue-600">#{tag} ✕</Text>
            </Pressable>
          ))}
        </View>
      ) : null}
      <Box error={Boolean(error)}>
        <TextInput
          testID={`${idPrefix}field-${field.key}`}
          accessibilityLabel={field.label}
          className={INPUT_CLASS}
          placeholderTextColor={PLACEHOLDER}
          placeholder="쉼표로 구분해서 입력"
          value={draft}
          onChangeText={(text) => (text.endsWith(',') ? commit(text) : setDraft(text))}
          onSubmitEditing={() => commit(draft)}
          onBlur={() => draft.trim() && commit(draft)}
          returnKeyType="done"
          submitBehavior="submit"
        />
      </Box>
    </View>
  );
}

function DateInput({ field, value, onChange, error, idPrefix = '', now = new Date() }: InputProps) {
  const today = seoulDateKey(now);
  return (
    <View className="gap-2">
      <TextBox
        testID={`${idPrefix}field-${field.key}`}
        label={field.label}
        value={asText(value)}
        onChange={onChange}
        placeholder="2026-12-01"
        keyboardType="numbers-and-punctuation"
        error={Boolean(error)}
      />
      <View className="flex-row gap-2">
        <Chip label="오늘" selected={value === today} onPress={() => onChange(today)} />
        <Chip
          label="어제"
          selected={value === addDays(today, -1)}
          onPress={() => onChange(addDays(today, -1))}
        />
      </View>
    </View>
  );
}

function DateTimeInput({
  field,
  value,
  onChange,
  error,
  idPrefix = '',
  now = new Date(),
}: InputProps) {
  return (
    <View className="gap-2">
      <TextBox
        testID={`${idPrefix}field-${field.key}`}
        label={field.label}
        value={asText(value)}
        onChange={onChange}
        placeholder="2026-12-01 09:30"
        keyboardType="numbers-and-punctuation"
        error={Boolean(error)}
      />
      <View className="flex-row gap-2">
        <Chip label="지금" onPress={() => onChange(formatSeoulDateTime(now))} />
      </View>
    </View>
  );
}

function PlainTextInput({ field, value, onChange, error, idPrefix = '' }: InputProps) {
  return (
    <TextBox
      testID={`${idPrefix}field-${field.key}`}
      label={field.label}
      value={asText(value)}
      onChange={onChange}
      error={Boolean(error)}
    />
  );
}

const INPUTS: Record<
  Exclude<CollectionField['type'], 'computed'>,
  (props: InputProps) => JSX.Element
> = {
  text: PlainTextInput,
  number: NumberInput,
  integer: NumberInput,
  duration_min: DurationInput,
  bool: BoolInput,
  date: DateInput,
  datetime: DateTimeInput,
  select: SelectInput,
  tags: TagsInput,
};

/** 필드 하나: 라벨 + type별 입력 + 아래 오류 문구. */
export function FieldInput(props: InputProps & { estimated?: boolean }) {
  if (props.field.type === 'computed') return null;
  const Input = INPUTS[props.field.type];
  return (
    <View className="gap-1.5" testID={`${props.idPrefix ?? ''}field-row-${props.field.key}`}>
      <View className="flex-row items-center justify-between">
        <Label field={props.field} />
        {props.estimated ? (
          <View className="rounded-md bg-orange-50 px-2 py-0.5">
            <Text className="text-xs font-semibold text-orange-600">추정</Text>
          </View>
        ) : null}
      </View>
      <Input {...props} />
      {props.error ? (
        <Text
          className="text-xs text-red-500"
          testID={`${props.idPrefix ?? ''}error-${props.field.key}`}
        >
          {props.error}
        </Text>
      ) : null}
    </View>
  );
}
