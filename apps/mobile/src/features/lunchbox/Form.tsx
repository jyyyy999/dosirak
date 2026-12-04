import { Text, View } from 'react-native';
import { Chip } from './FriendlyControls';
import { SlotPicker } from './SlotPicker';
import { type Ingredient, type Schema } from './catalog';
import { makeSlot, resolve, timingWord, type Choice } from './slots';
type Props = {
  meta: Ingredient;
  schema: Schema;
  path: string;
  value: unknown;
  fields: Choice[];
  collections: Choice[];
  onChange: (v: unknown) => void;
};
export function ConfigField(props: Props) {
  const { meta, path, fields, collections, onChange } = props;
  const schema = resolve(props.schema, meta, props.value),
    value = props.value ?? schema.default;
  const key = path.split('.').pop() ?? '';
  const slot = makeSlot(key, path, schema, meta, value);
  if (schema.properties) {
    const obj = (value ?? {}) as Record<string, unknown>;
    return (
      <View className="gap-4">
        {Object.entries(schema.properties)
          .filter(
            ([k]) =>
              !['cron', 'deeplink'].includes(k) && (k !== 'id' || schema.properties?.id?.enum),
          )
          .map(([k, s]) => (
            <ConfigField
              {...props}
              key={k}
              schema={s}
              path={path ? path + '.' + k : k}
              value={obj[k]}
              onChange={(v) => onChange({ ...obj, [k]: v })}
            />
          ))}
      </View>
    );
  }
  if (schema.items && resolve(schema.items, meta).properties) {
    const items: unknown[] = Array.isArray(value) ? value : [];
    return (
      <View className="gap-3 rounded-2xl bg-gray-50 p-4">
        <Text className="text-lg font-bold">{slot.title}</Text>
        {items.map((v, i) => (
          <View key={i} className="gap-2">
            <ConfigField
              {...props}
              path={path + '[]'}
              schema={schema.items!}
              value={v}
              onChange={(next) => onChange(items.map((old, j) => (j === i ? next : old)))}
            />
            <Chip
              label={slot.title + ' ' + (i + 1) + ' ✕'}
              onPress={() => onChange(items.filter((_, j) => j !== i))}
            />
          </View>
        ))}
        <Chip label={'+ ' + slot.title + ' 추가'} onPress={() => onChange([...items, {}])} />
      </View>
    );
  }
  if (
    schema.type === 'object' ||
    (value != null && typeof value === 'object' && !Array.isArray(value))
  )
    return <Text>{slot.title} 설정은 말로 바꾸기에서 고칠 수 있어요.</Text>;
  if (slot.kind === 'collection') slot.options = collections;
  if (slot.kind === 'field') slot.options = fields;
  return (
    <View className="gap-3 rounded-2xl bg-gray-50 p-4">
      <Text className="text-lg font-bold text-gray-900">{slot.title}</Text>
      <Text className="text-base text-gray-600">
        {slot.description ?? slot.title + ' 설정을 골라 주세요.'}
      </Text>
      <SlotPicker
        slot={slot}
        fields={fields}
        value={value}
        onChange={onChange}
        timing={timingWord(path)}
      />
    </View>
  );
}
