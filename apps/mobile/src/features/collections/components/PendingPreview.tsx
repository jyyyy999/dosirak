/**
 * 빠른 입력 결과의 확인 대기 후보. 필드별 값과 추정 표시를 보여주고, 고친 뒤 확정하면 저장한다.
 */
import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { Badge, Button, Card, CardTitle } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { formatDateTime } from '@/lib/format';

import { recordFieldErrors } from '../api';
import { buildRecordData, makeDraft, type Draft, type FieldErrors } from '../form';
import { isEstimatedField, isLowConfidence } from '../pending';
import { useConfirmCandidates } from '../queries';
import { describeData } from '../schema';
import type { CollectionSpec, RecordCandidate } from '../types';
import { RecordFields } from './RecordForm';

type Item = {
  id: number;
  candidate: RecordCandidate;
  draft: Draft;
  selected: boolean;
  editing: boolean;
  errors: FieldErrors;
  message: string | null;
};

function toItems(spec: CollectionSpec, candidates: RecordCandidate[]): Item[] {
  return candidates.map((candidate, id) => ({
    id,
    candidate,
    draft: makeDraft(spec, candidate.data),
    selected: true,
    // 확인 이유가 있거나 신뢰도가 낮으면 바로 고칠 수 있게 펼쳐 둔다.
    editing: Boolean(candidate.pending_reason) || isLowConfidence(candidate),
    errors: {},
    message: null,
  }));
}

function CandidateCard({
  spec,
  item,
  onToggle,
  onEdit,
  onChange,
}: {
  spec: CollectionSpec;
  item: Item;
  onToggle: () => void;
  onEdit: () => void;
  onChange: (key: string, value: Draft[string]) => void;
}) {
  const c = item.candidate;
  // 고친 값이 아니라 처음 추출된 값으로 보여준다(편집 중에는 입력칸이 대신 보인다).
  const rows = describeData(spec, c.data ?? {});
  const prefix = `candidate-${item.id}-`;
  return (
    <View testID={`candidate-${item.id}`} className="border-b border-gray-100 py-3">
      <View className="flex-row items-center">
        <Pressable
          accessibilityRole="checkbox"
          accessibilityState={{ checked: item.selected }}
          accessibilityLabel={`후보 ${item.id + 1} 저장`}
          onPress={onToggle}
          hitSlop={8}
          className={`mr-3 h-6 w-6 items-center justify-center rounded-full ${item.selected ? 'bg-blue-500' : 'border-2 border-gray-300'}`}
        >
          {item.selected ? <Text className="text-xs font-bold text-white">✓</Text> : null}
        </Pressable>
        <Text className="flex-1 text-sm text-gray-500">
          {c.occurred_at ? formatDateTime(c.occurred_at) : '지금 시각으로 저장'}
        </Text>
        {isLowConfidence(c) ? <Badge label="추정" tone="orange" /> : null}
        <Pressable onPress={onEdit} hitSlop={8} className="ml-3">
          <Text className="text-sm font-medium text-blue-500">
            {item.editing ? '접기' : '고치기'}
          </Text>
        </Pressable>
      </View>
      {c.pending_reason ? (
        <Text className="ml-9 mt-1 text-xs text-orange-600">{c.pending_reason}</Text>
      ) : null}
      {item.message ? <Text className="ml-9 mt-1 text-xs text-red-500">{item.message}</Text> : null}
      {item.editing ? (
        <View className="ml-9 mt-3">
          <RecordFields
            spec={spec}
            draft={item.draft}
            onChange={onChange}
            errors={item.errors}
            idPrefix={prefix}
            isEstimated={(key) => isEstimatedField(c, key)}
          />
        </View>
      ) : (
        <View className="ml-9 mt-2 gap-1.5 rounded-2xl bg-gray-50 p-3">
          {rows.map((row) => (
            <View key={row.key} className="flex-row items-center justify-between gap-3">
              <Text className="text-sm text-gray-500">{row.label}</Text>
              <View className="flex-1 flex-row items-center justify-end gap-1.5">
                {isEstimatedField(c, row.key) ? <Badge label="추정" tone="orange" /> : null}
                <Text
                  testID={`${prefix}value-${row.key}`}
                  className={`text-right text-sm font-medium ${row.value === null ? 'text-gray-300' : 'text-gray-800'}`}
                >
                  {row.value ?? '비어 있음'}
                </Text>
              </View>
            </View>
          ))}
          {Object.keys(item.errors).length > 0 ? (
            <Text className="text-xs text-red-500">고치기를 눌러 빨간 칸을 확인해 주세요</Text>
          ) : null}
        </View>
      )}
    </View>
  );
}

export function PendingPreview({
  collectionId,
  spec,
  candidates,
  onDone,
}: {
  collectionId: number;
  spec: CollectionSpec;
  candidates: RecordCandidate[];
  /** 모두 저장했거나 사용자가 닫으면 저장한 수와 함께 부른다. */
  onDone: (saved: number) => void;
}) {
  const [items, setItems] = useState(() => toItems(spec, candidates));
  const [savedCount, setSavedCount] = useState(0);
  const confirm = useConfirmCandidates(collectionId);
  const selected = items.filter((i) => i.selected);

  const update = (id: number, patch: (item: Item) => Partial<Item>) =>
    setItems((list) => list.map((i) => (i.id === id ? { ...i, ...patch(i) } : i)));

  const save = () => {
    const ready: { index: number; candidate: RecordCandidate; data: Record<string, unknown> }[] =
      [];
    const invalid = new Map<number, FieldErrors>();
    for (const item of selected) {
      const built = buildRecordData(spec, item.draft, 'create');
      if (built.ok) ready.push({ index: item.id, candidate: item.candidate, data: built.data });
      else invalid.set(item.id, built.errors);
    }
    // 화면에서 먼저 걸린 후보는 펼쳐서 오류를 보여주고, 나머지만 서버로 보낸다.
    const checked = items.map((i) =>
      invalid.has(i.id)
        ? { ...i, errors: invalid.get(i.id) ?? {}, editing: true, message: null }
        : i,
    );
    setItems(checked);
    if (ready.length === 0) return;
    confirm.mutate(ready, {
      onSuccess: (outcomes) => {
        const savedIds = new Set(outcomes.filter((o) => o.ok).map((o) => o.index));
        const failed = new Map(
          outcomes.flatMap((o) => (o.ok ? [] : [[o.index, o.error] as const])),
        );
        const total = savedCount + savedIds.size;
        setSavedCount(total);
        const remaining = checked
          .filter((i) => !savedIds.has(i.id))
          .map((i) => {
            if (!failed.has(i.id)) return i;
            const error = failed.get(i.id);
            const fieldErrors = recordFieldErrors(error);
            return fieldErrors
              ? { ...i, errors: fieldErrors, editing: true, message: null }
              : { ...i, message: errorMessage(error) };
          });
        setItems(remaining);
        if (remaining.length === 0) onDone(total);
      },
    });
  };

  return (
    <Card testID="pending-preview">
      <CardTitle
        title={`확인하고 저장할 기록 ${items.length}건`}
        action={
          <Pressable onPress={() => onDone(savedCount)} hitSlop={8}>
            <Text className="text-sm font-medium text-gray-500">닫기</Text>
          </Pressable>
        }
      />
      {items.map((item) => (
        <CandidateCard
          key={item.id}
          spec={spec}
          item={item}
          onToggle={() => update(item.id, (i) => ({ selected: !i.selected }))}
          onEdit={() => update(item.id, (i) => ({ editing: !i.editing }))}
          onChange={(key, value) =>
            update(item.id, (i) => {
              const { [key]: _removed, ...errors } = i.errors;
              return { draft: { ...i.draft, [key]: value }, errors };
            })
          }
        />
      ))}
      <Button
        testID="confirm-candidates"
        label={selected.length ? `${selected.length}건 저장하기` : '저장할 기록을 골라 주세요'}
        className="mt-4"
        disabled={selected.length === 0}
        loading={confirm.isPending}
        onPress={save}
      />
    </Card>
  );
}
