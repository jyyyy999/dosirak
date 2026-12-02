import { useState } from 'react';
import { Text, TextInput, View, Switch } from 'react-native';
import { Action } from './common';
import { chip, form, type Ingredient, type Schema } from './catalog';
type Props = {
  meta: Ingredient;
  schema: Schema;
  path: string;
  value: unknown;
  fields: { key: string; label: string }[];
  onChange: (value: unknown) => void;
};
export function ConfigField(props: Props) {
  const { meta, path, value, fields, onChange } = props;
  const [cursor, setCursor] = useState<{ start: number; end: number }>();
  let schema = props.schema;
  schema = schema.anyOf?.find((s) => s.type !== 'null') ?? schema;
  if (schema.$ref) schema = meta.config_schema.$defs?.[schema.$ref.split('/').pop()!] ?? schema;
  const label = schema.title ?? path;
  if (schema.properties) {
    const obj = (value ?? {}) as Record<string, unknown>;
    return (
      <View>
        {form(schema).map(([key, child]) => (
          <ConfigField
            {...props}
            key={key}
            schema={child}
            path={path ? path + '.' + key : key}
            value={obj[key]}
            onChange={(v) => onChange({ ...obj, [key]: v })}
          />
        ))}
      </View>
    );
  }
  if (schema.type === 'array' && schema.items) {
    const list = Array.isArray(value) ? value : [];
    return (
      <View>
        <Text>{label}</Text>
        {list.map((v, i) => (
          <View key={i}>
            <ConfigField
              {...props}
              path={path + '[]'}
              schema={schema.items!}
              value={v}
              onChange={(next) => onChange(list.map((old, j) => (j === i ? next : old)))}
            />
            <Action label="항목 삭제" onPress={() => onChange(list.filter((_, j) => j !== i))} />
          </View>
        ))}
        <Action
          label="항목 추가"
          onPress={() => onChange([...list, schema.items?.default ?? null])}
        />
      </View>
    );
  }
  const text = String(value ?? schema.default ?? '');
  if (meta.field_refs.includes(path))
    return (
      <View>
        <Text>
          {label} · {text}
        </Text>
        {fields.map((f) => (
          <Action key={f.key} label={f.label} onPress={() => onChange(f.key)} />
        ))}
      </View>
    );
  if (schema.enum)
    return (
      <View>
        <Text>
          {label} · {text}
        </Text>
        {schema.enum.map((v) => (
          <Action key={String(v)} label={String(v)} onPress={() => onChange(v)} />
        ))}
      </View>
    );
  if (schema.type === 'boolean')
    return (
      <View>
        <Text>{label}</Text>
        <Switch value={Boolean(value ?? schema.default)} onValueChange={onChange} />
      </View>
    );
  return (
    <View>
      <Text>{label}</Text>
      <TextInput
        accessibilityLabel={label}
        value={text}
        onSelectionChange={(e) => setCursor(e.nativeEvent.selection)}
        onChangeText={(s) =>
          onChange(
            ['integer', 'number'].includes(schema.type ?? '') &&
              s.trim() &&
              Number.isFinite(Number(s))
              ? Number(s)
              : s,
          )
        }
      />
      {meta.text_templates.includes(path) &&
        fields.map((f) => (
          <Action
            key={f.key}
            label={f.label}
            onPress={() => onChange(chip(text, f.label, cursor?.start, cursor?.end))}
          />
        ))}
    </View>
  );
}
