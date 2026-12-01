/** 스키마로 자동 생성하는 기록 추가·수정 폼. 필드 type별 입력 + 기록 시각 + 오류 표시. */
import { useState } from 'react';
import { Text, View } from 'react-native';

import { Banner, Button, Card } from '@/components/ui';

import {
  buildRecordData,
  changedKeys,
  formatSeoulDateTime,
  makeDraft,
  OCCURRED_AT_KEY,
  parseSeoulDateTime,
  type Draft,
  type FieldErrors,
} from '../form';
import { visibleFields } from '../schema';
import type { CollectionField, CollectionSpec, RecordData } from '../types';
import { FieldInput } from './FieldInput';

const OCCURRED_AT_FIELD: CollectionField = {
  key: OCCURRED_AT_KEY,
  label: '언제',
  type: 'datetime',
  required: true,
  hidden: false,
};

export type RecordFormSubmit = { data: RecordData; occurredAt: string };

/** 폼 필드만(버튼 없음). 후보 미리보기처럼 다른 화면 안에 끼워 쓸 때. */
export function RecordFields({
  spec,
  draft,
  onChange,
  errors,
  idPrefix,
  isEstimated,
}: {
  spec: CollectionSpec;
  draft: Draft;
  onChange: (key: string, value: Draft[string]) => void;
  errors: FieldErrors;
  idPrefix?: string;
  isEstimated?: (key: string) => boolean;
}) {
  return (
    <View className="gap-4">
      {visibleFields(spec).map((field) => (
        <FieldInput
          key={field.key}
          field={field}
          value={draft[field.key]}
          onChange={(value) => onChange(field.key, value)}
          error={errors[field.key]}
          idPrefix={idPrefix}
          estimated={isEstimated?.(field.key)}
        />
      ))}
    </View>
  );
}

/** 폼 오류 중 화면의 어느 필드에도 붙지 않는 것(숨긴 필드 등)을 한 줄로. */
export function strayErrors(spec: CollectionSpec, errors: FieldErrors): string | null {
  const shown = new Set([...visibleFields(spec).map((f) => f.key), OCCURRED_AT_KEY]);
  const rest = Object.entries(errors).filter(([key]) => !shown.has(key));
  return rest.length ? rest.map(([key, reason]) => `${key}: ${reason}`).join('\n') : null;
}

export function RecordForm({
  spec,
  mode,
  initialData,
  initialOccurredAt,
  submitLabel,
  onSubmit,
  submitting,
  disabled,
}: {
  spec: CollectionSpec;
  mode: 'create' | 'update';
  initialData?: RecordData;
  initialOccurredAt?: string;
  submitLabel: string;
  /** 저장하고 서버 검증 오류({필드: 사유})가 있으면 돌려준다. */
  onSubmit: (value: RecordFormSubmit) => Promise<FieldErrors | null>;
  submitting?: boolean;
  disabled?: boolean;
}) {
  const [initialDraft] = useState(() => makeDraft(spec, initialData));
  const [draft, setDraft] = useState<Draft>(initialDraft);
  const [occurredAt, setOccurredAt] = useState(() =>
    formatSeoulDateTime(initialOccurredAt ?? new Date()),
  );
  const [errors, setErrors] = useState<FieldErrors>({});

  const change = (key: string, value: Draft[string]) => {
    setDraft((d) => ({ ...d, [key]: value }));
    setErrors(({ [key]: _removed, ...rest }) => rest);
  };

  const submit = async () => {
    const built = buildRecordData(spec, draft, mode);
    const iso = parseSeoulDateTime(occurredAt);
    const nextErrors: FieldErrors = built.ok ? {} : { ...built.errors };
    if (!iso) nextErrors[OCCURRED_AT_KEY] = '2026-12-01 09:30 형식으로 입력해 주세요';
    if (!built.ok || !iso) {
      setErrors(nextErrors);
      return;
    }
    let data = built.data;
    if (mode === 'update') {
      const changed = new Set(changedKeys(initialDraft, draft));
      data = Object.fromEntries(Object.entries(data).filter(([key]) => changed.has(key)));
    }
    const serverErrors = await onSubmit({ data, occurredAt: iso });
    setErrors(serverErrors ?? {});
  };

  const stray = strayErrors(spec, errors);
  return (
    <View className="gap-3">
      <Card>
        <RecordFields spec={spec} draft={draft} onChange={change} errors={errors} />
        <View className="mt-4">
          <FieldInput
            field={OCCURRED_AT_FIELD}
            value={occurredAt}
            onChange={(value) => {
              setOccurredAt(typeof value === 'string' ? value : '');
              setErrors(({ [OCCURRED_AT_KEY]: _removed, ...rest }) => rest);
            }}
            error={errors[OCCURRED_AT_KEY]}
          />
        </View>
      </Card>
      {stray ? <Banner tone="red" title="저장하지 못했어요" description={stray} /> : null}
      {Object.keys(errors).length > 0 && !stray ? (
        <Text className="px-1 text-sm text-red-500">빨간 칸을 확인해 주세요</Text>
      ) : null}
      <Button
        testID="record-submit"
        label={submitLabel}
        onPress={() => void submit()}
        loading={submitting}
        disabled={disabled}
      />
    </View>
  );
}
