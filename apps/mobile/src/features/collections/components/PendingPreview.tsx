/**
 * 빠른 입력 결과의 확인 대기 후보("이렇게 넣을까요?"). 아래에서 올라오는 시트로 보여준다.
 * 위: × · 종류별 제목 · ✓(추가) → 원문 꼬리말 → 후보별 그룹(값 · 날짜/시간 알약 · 알림 · 반복) → 넣을 곳.
 * 알림("30분 전")·반복 줄은 원문에 그런 말이 있어 값이 온 후보에만 나온다. 누르면 펼쳐서 고른다.
 * 고친 뒤 ✓를 누르면 저장한다. 화면 아래 큰 버튼은 없다.
 */
import IconCheck from '@tabler/icons-react-native/IconCheck';
import { useState } from 'react';
import { Modal, Text, View } from 'react-native';

import {
  CheckCircle,
  GroupedScroll,
  ListRow,
  Section,
  SheetHeader,
  ValuePill,
} from '@/components/ios';
import { errorMessage } from '@/features/api';
import { formatDateKey, seoulDateKey } from '@/lib/format';
import { palette, space } from '@/theme';

import { recordFieldErrors } from '../api';
import { buildRecordData, makeDraft, type Draft, type FieldErrors } from '../form';
import {
  flipMeridiem,
  isEstimatedField,
  isLowConfidence,
  meridiemHint,
  meridiemTime,
  offsetChoices,
  offsetLabel,
  previewTitle,
  REPEAT_CHOICES,
  repeatName,
} from '../pending';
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
  /** 원문에서 읽은 값이 있었는지(있었을 때만 줄을 보여준다) */
  hints: { offset: boolean; repeat: boolean };
  choosing: Choice | null;
};

type Choice = 'offset' | 'repeat';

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
    hints: { offset: candidate.reminder_offset_min != null, repeat: candidate.repeat != null },
    choosing: null,
  }));
}

function Value({ text, testID, empty }: { text: string; testID?: string; empty?: boolean }) {
  return (
    <Text
      testID={testID}
      className={`flex-shrink text-right text-body ${empty ? 'text-tertiary' : 'text-secondary'}`}
      style={{ fontVariant: ['tabular-nums'] }}
    >
      {text}
    </Text>
  );
}

function Picked({ on }: { on: boolean }) {
  return on ? <IconCheck size={20} color={palette.accent} strokeWidth={2.4} /> : null;
}

function Estimated() {
  return <Text className="mr-2 text-footnote text-secondary">추정</Text>;
}

function CandidateSection({
  spec,
  item,
  multiple,
  hint,
  onToggle,
  onEdit,
  onFlipTime,
  onChange,
  onChoose,
  onPick,
}: {
  spec: CollectionSpec;
  item: Item;
  multiple: boolean;
  hint: string | null;
  onToggle: () => void;
  onEdit: () => void;
  onFlipTime: () => void;
  onChange: (key: string, value: Draft[string]) => void;
  onChoose: (choice: Choice) => void;
  onPick: (patch: Pick<RecordCandidate, 'reminder_offset_min' | 'repeat'>) => void;
}) {
  const c = item.candidate;
  // 고친 값이 아니라 처음 추출된 값으로 보여준다(편집 중에는 입력칸이 대신 보인다).
  const rows = describeData(spec, c.data ?? {});
  const prefix = `candidate-${item.id}-`;
  const time = c.occurred_at ? meridiemTime(c.occurred_at) : null;
  const hasErrors = Object.keys(item.errors).length > 0;
  const notes = [
    hint ? { text: hint, danger: false } : null,
    c.pending_reason ? { text: c.pending_reason, danger: false } : null,
    item.message ? { text: item.message, danger: true } : null,
    hasErrors && !item.editing
      ? { text: '고치기를 눌러 빨간 칸을 확인해 주세요', danger: true }
      : null,
  ].filter((n): n is { text: string; danger: boolean } => n !== null);
  return (
    <Section
      testID={`candidate-${item.id}`}
      header={multiple ? `${item.id + 1}번째` : undefined}
      footer={
        notes.length > 0
          ? notes.map((n) => (
              <Text
                key={n.text}
                className={`text-footnote ${n.danger ? 'text-danger' : 'text-secondary'}`}
              >
                {n.text}
              </Text>
            ))
          : undefined
      }
    >
      {multiple ? (
        <ListRow
          title={item.selected ? '넣기' : '넣지 않기'}
          tone={item.selected ? 'default' : 'muted'}
          left={
            <CheckCircle
              checked={item.selected}
              label={`후보 ${item.id + 1} 저장`}
              onPress={onToggle}
            />
          }
          onPress={onToggle}
          chevron={false}
        />
      ) : null}
      {item.editing ? (
        <View style={{ paddingHorizontal: space.rowInset, paddingVertical: 12 }}>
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
        rows.map((row) => (
          <ListRow
            key={row.key}
            title={row.label}
            right={
              <View className="flex-1 flex-row items-center justify-end">
                {isEstimatedField(c, row.key) ? <Estimated /> : null}
                <Value
                  testID={`${prefix}value-${row.key}`}
                  text={row.value ?? '비어 있음'}
                  empty={row.value === null}
                />
              </View>
            }
          />
        ))
      )}
      {c.occurred_at ? (
        <ListRow
          title="날짜"
          right={
            <ValuePill
              text={formatDateKey(seoulDateKey(c.occurred_at))}
              accessibilityLabel={`날짜 ${formatDateKey(seoulDateKey(c.occurred_at))}`}
              onPress={onEdit}
            />
          }
        />
      ) : (
        <ListRow title="날짜" right={<Value text="지금 시각으로 저장" />} />
      )}
      {time ? (
        <ListRow
          title="시간"
          right={
            <ValuePill
              text={time}
              accessibilityLabel={`시간 ${time}, 눌러서 오전·오후 바꾸기`}
              onPress={onFlipTime}
            />
          }
        />
      ) : null}
      {item.hints.offset ? (
        <>
          <ListRow
            testID={`${prefix}offset`}
            title="알림"
            right={
              <Value text={c.reminder_offset_min ? offsetLabel(c.reminder_offset_min) : '없음'} />
            }
            onPress={() => onChoose('offset')}
          />
          {item.choosing === 'offset'
            ? [null, ...offsetChoices(c.reminder_offset_min)].map((minutes) => (
                <ListRow
                  key={minutes ?? 'none'}
                  title={minutes ? offsetLabel(minutes) : '알림 없음'}
                  accessibilityLabel={`알림 ${minutes ? offsetLabel(minutes) : '없음'} 고르기`}
                  chevron={false}
                  right={<Picked on={(c.reminder_offset_min ?? null) === minutes} />}
                  onPress={() => onPick({ reminder_offset_min: minutes })}
                />
              ))
            : null}
        </>
      ) : null}
      {item.hints.repeat ? (
        <>
          <ListRow
            testID={`${prefix}repeat`}
            title="반복"
            right={<Value text={c.repeat ? repeatName(c.repeat) : '안 함'} />}
            onPress={() => onChoose('repeat')}
          />
          {item.choosing === 'repeat'
            ? [null, ...REPEAT_CHOICES].map((choice) => (
                <ListRow
                  key={choice?.value ?? 'none'}
                  title={choice?.label ?? '반복 안 함'}
                  accessibilityLabel={`반복 ${choice?.label ?? '안 함'} 고르기`}
                  chevron={false}
                  right={<Picked on={(c.repeat ?? null) === (choice?.value ?? null)} />}
                  onPress={() => onPick({ repeat: choice?.value ?? null })}
                />
              ))
            : null}
        </>
      ) : null}
      <ListRow
        title={item.editing ? '접기' : '고치기'}
        tone="accent"
        onPress={onEdit}
        chevron={false}
      />
    </Section>
  );
}

export function PendingPreview({
  collectionId,
  collectionName,
  spec,
  candidates,
  sourceText,
  onDone,
}: {
  collectionId: number;
  /** 넣을 곳(냉장고) 이름 */
  collectionName?: string;
  spec: CollectionSpec;
  candidates: RecordCandidate[];
  /** 사용자가 적은 한 줄(음성 입력이면 없음) */
  sourceText?: string | null;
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

  const close = () => onDone(savedCount);
  const multiple = items.length > 1;

  return (
    <Modal visible animationType="slide" presentationStyle="pageSheet" onRequestClose={close}>
      <View testID="pending-preview" className="flex-1 bg-grouped">
        <SheetHeader
          title={previewTitle(spec)}
          onCancel={close}
          onConfirm={save}
          confirmLabel={multiple ? `${selected.length}건 추가` : '추가'}
          confirmDisabled={selected.length === 0 || confirm.isPending}
          confirmTestID="confirm-candidates"
        />
        <GroupedScroll>
          {sourceText ? (
            <Text
              className="pb-3 pt-1 text-footnote text-secondary"
              style={{ paddingHorizontal: space.headerInset }}
            >
              {`“${sourceText}”에서 읽었어요.`}
            </Text>
          ) : null}
          {items.map((item) => (
            <CandidateSection
              key={item.id}
              spec={spec}
              item={item}
              multiple={multiple}
              hint={meridiemHint(sourceText, item.candidate.occurred_at)}
              onToggle={() => update(item.id, (i) => ({ selected: !i.selected }))}
              onEdit={() => update(item.id, (i) => ({ editing: !i.editing }))}
              onFlipTime={() =>
                update(item.id, (i) => ({
                  candidate: i.candidate.occurred_at
                    ? { ...i.candidate, occurred_at: flipMeridiem(i.candidate.occurred_at) }
                    : i.candidate,
                }))
              }
              onChoose={(choice) =>
                update(item.id, (i) => ({ choosing: i.choosing === choice ? null : choice }))
              }
              onPick={(patch) =>
                update(item.id, (i) => ({
                  candidate: { ...i.candidate, ...patch },
                  choosing: null,
                }))
              }
              onChange={(key, value) =>
                update(item.id, (i) => {
                  const { [key]: _removed, ...errors } = i.errors;
                  return { draft: { ...i.draft, [key]: value }, errors };
                })
              }
            />
          ))}
          <Section header="넣을 곳">
            <ListRow title="종류" right={<Value text={collectionName ?? spec.name} />} />
          </Section>
        </GroupedScroll>
      </View>
    </Modal>
  );
}
