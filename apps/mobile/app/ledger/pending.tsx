import IconCheck from '@tabler/icons-react-native/IconCheck';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useMemo, useState } from 'react';
import {
  Alert,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
} from 'react-native';

import { CategoryPicker } from '@/components/CategoryPicker';
import { ColorDot, GroupedScroll, ListRow, Section, SheetHeader } from '@/components/ios';
import { errorMessage } from '@/features/api';
import { removePendingBatch, usePendingBatch, usePendingBatches } from '@/features/pendingStore';
import { currentMonth, useConfirmTransactions, useTransactions } from '@/features/queries';
import type { TransactionCandidate } from '@/features/types';
import { formatDateTime, formatWon, parseWonInput, seoulParts } from '@/lib/format';
import { categoryColor, reviewCandidates, type ReviewedCandidate } from '@/lib/ledger';
import { projectionLine } from '@/lib/ledgerPeriod';
import { hairline, palette, radius, space } from '@/theme';

const NUMBER = { fontVariant: ['tabular-nums' as const] };

// 서버가 추정 후보에 붙이는 확인 이유. 사용자가 추정값을 고치면 이 이유는 더 이상 맞지 않는다.
const ESTIMATE_REASONS = new Set([
  '시각을 추정했어요',
  '금액을 추정했어요',
  '시각과 금액을 추정했어요',
]);

const pad = (n: number): string => String(n).padStart(2, '0');

/** 입력칸에 보여줄 한국 시간 "2026-11-15 18:50" */
function formatSeoulInput(iso: string): string {
  const p = seoulParts(iso);
  return `${p.year}-${pad(p.month)}-${pad(p.day)} ${pad(p.hour)}:${pad(p.minute)}`;
}

/** 한국 시간 "2026-11-15 18:50" → UTC ISO. 형식이 틀리거나 없는 날짜면 null. */
function parseSeoulInput(text: string): string | null {
  const m = /^\s*(\d{4})[-./](\d{1,2})[-./](\d{1,2})[ T]+(\d{1,2}):(\d{2})\s*$/.exec(text);
  if (!m) {
    return null;
  }
  const [year, month, day, hour, minute] = m.slice(1).map(Number) as [
    number,
    number,
    number,
    number,
    number,
  ];
  const utc = new Date(Date.UTC(year, month - 1, day, hour - 9, minute));
  const back = seoulParts(utc);
  const valid =
    hour < 24 &&
    minute < 60 &&
    back.year === year &&
    back.month === month &&
    back.day === day &&
    back.hour === hour;
  return valid ? utc.toISOString() : null;
}

/** 펼친 후보 안의 입력 한 줄(이름 + 오른쪽 입력칸). */
function FieldLine({
  label,
  error,
  ...input
}: TextInputProps & { label: string; error?: string | null }) {
  return (
    <View style={styles.fieldLine}>
      <View className="flex-row items-center gap-3">
        <Text className="text-sub text-secondary">{label}</Text>
        <TextInput
          accessibilityLabel={label}
          className="flex-1 py-2 text-right text-body text-label"
          placeholderTextColor={palette.secondary}
          style={NUMBER}
          {...input}
        />
      </View>
      {error ? <Text className="pb-1 text-footnote text-danger">{error}</Text> : null}
    </View>
  );
}

function CandidateRow({
  item,
  selected,
  last,
  onToggle,
  onChange,
  onPickCategory,
}: {
  item: ReviewedCandidate;
  selected: boolean;
  last: boolean;
  onToggle: () => void;
  onChange: (patch: Partial<TransactionCandidate>) => void;
  onPickCategory: () => void;
}) {
  const c = item.candidate;
  const estimated = Boolean(c.occurred_at_estimated || c.amount_estimated);
  // 추정값이 있는 후보는 바로 고칠 수 있게 펼쳐 둔다.
  const [open, setOpen] = useState(estimated);
  const [dateDraft, setDateDraft] = useState<string | null>(null);
  const dateText = dateDraft ?? formatSeoulInput(c.occurred_at);
  const dateError = dateDraft !== null && parseSeoulInput(dateDraft) === null;
  const duplicate = item.status === 'duplicate';
  const tags = [
    item.status === 'needs_review' ? '확인 필요' : null,
    c.occurred_at_estimated ? '시각 추정' : null,
    c.amount_estimated ? '금액 추정' : null,
  ].filter((t): t is string => !!t);
  return (
    <View testID={`candidate-${item.key}`} style={{ minHeight: space.rowMin }}>
      <View className="flex-row items-center" style={{ paddingLeft: space.rowInset }}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${c.merchant || '가맹점 없음'} ${open ? '접기' : '고치기'}`}
          accessibilityState={{ expanded: open }}
          className="flex-1 flex-row items-center gap-2 py-3"
          onPress={() => setOpen((v) => !v)}
        >
          <View className="flex-1">
            <Text
              className={`text-body ${duplicate ? 'text-secondary line-through' : 'text-label'}`}
              numberOfLines={1}
            >
              {c.merchant || '(가맹점 없음)'}
            </Text>
            <Text className="mt-0.5 text-sub text-secondary" numberOfLines={1}>
              {duplicate
                ? '이미 넣은 기록'
                : `${c.category ?? '미분류'} · ${formatDateTime(c.occurred_at)}`}
            </Text>
            {tags.length > 0 ? (
              <View className="mt-0.5 flex-row gap-2">
                {tags.map((tag) => (
                  <Text
                    key={tag}
                    className={`text-footnote ${tag === '확인 필요' ? 'text-danger' : 'text-secondary'}`}
                  >
                    {tag}
                  </Text>
                ))}
              </View>
            ) : null}
          </View>
          <Text
            className={`text-body ${duplicate ? 'text-secondary line-through' : 'text-label'}`}
            style={NUMBER}
          >
            {formatWon(c.amount)}
          </Text>
        </Pressable>
        <Pressable
          accessibilityRole="checkbox"
          accessibilityState={{ checked: selected }}
          accessibilityLabel={`${c.merchant} 저장`}
          onPress={onToggle}
          style={styles.check}
        >
          {selected ? <IconCheck size={20} color={palette.accent} strokeWidth={2.6} /> : null}
        </Pressable>
      </View>
      {item.reason ? (
        <Text
          className="-mt-1 pb-2 text-footnote text-secondary"
          style={{ paddingHorizontal: space.rowInset }}
        >
          {item.reason}
        </Text>
      ) : null}
      {open ? (
        <View
          style={{ paddingLeft: space.rowInset, paddingRight: space.rowInset, paddingBottom: 8 }}
        >
          <FieldLine
            label="가맹점"
            value={c.merchant}
            onChangeText={(merchant) => onChange({ merchant })}
          />
          <FieldLine
            label="일시"
            testID={`${item.key}-date`}
            keyboardType="numbers-and-punctuation"
            placeholder="2026-11-15 18:50"
            value={dateText}
            error={dateError ? '2026-11-15 18:50 형식으로 입력해 주세요' : null}
            onChangeText={(text) => {
              setDateDraft(text);
              const occurredAt = parseSeoulInput(text);
              if (occurredAt) {
                onChange({ occurred_at: occurredAt, occurred_at_estimated: false });
              }
            }}
          />
          <FieldLine
            label="금액(취소는 -)"
            testID={`${item.key}-amount`}
            keyboardType="numbers-and-punctuation"
            value={String(c.amount)}
            onChangeText={(v) =>
              onChange({ amount: parseWonInput(v) ?? 0, amount_estimated: false })
            }
          />
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="카테고리 바꾸기"
            onPress={onPickCategory}
            className="flex-row items-center gap-3 py-2.5"
          >
            <Text className="text-sub text-secondary">분류</Text>
            <View className="flex-1 flex-row items-center justify-end gap-2">
              <ColorDot color={categoryColor(c.category)} />
              <Text className="text-body text-label">{c.category ?? '미분류'}</Text>
              <Text className="text-body text-tertiary">›</Text>
            </View>
          </Pressable>
        </View>
      ) : null}
      {last ? null : <View style={styles.separator} />}
    </View>
  );
}

export default function PendingScreen() {
  const router = useRouter();
  const { runId: rawRunId } = useLocalSearchParams<{ runId?: string }>();
  const batches = usePendingBatches();
  const byParam = usePendingBatch(Number(rawRunId));
  const batch = byParam ?? batches[0];

  const existing = useTransactions(currentMonth());
  const confirm = useConfirmTransactions();
  const [edits, setEdits] = useState<Record<number, TransactionCandidate>>({});
  const [excluded, setExcluded] = useState<Record<number, boolean>>({});
  const [picking, setPicking] = useState<number | null>(null);

  const candidates = useMemo(
    () => (batch?.candidates ?? []).map((c, i) => edits[i] ?? c),
    [batch, edits],
  );
  const reviewed = useMemo(
    () => reviewCandidates(candidates, existing.data ?? []),
    [candidates, existing.data],
  );

  if (!batch) {
    return (
      <View className="flex-1 bg-grouped">
        <SheetHeader
          title="찾은 지출"
          onCancel={() => router.back()}
          onConfirm={() => router.back()}
          confirmLabel="넣기"
          confirmDisabled
        />
        <GroupedScroll>
          <Section>
            <ListRow title="확인할 지출이 없어요" tone="muted" />
          </Section>
        </GroupedScroll>
      </View>
    );
  }

  // 중복 의심은 기본으로 빼고, 사용자가 다시 고를 수 있다.
  const isExcluded = (i: number) => excluded[i] ?? reviewed[i]?.status === 'duplicate';
  const selectedIndexes = reviewed.map((_, i) => i).filter((i) => !isExcluded(i));
  const patch = (i: number, p: Partial<TransactionCandidate>) =>
    setEdits((e) => {
      const next = { ...(e[i] ?? candidates[i]!), ...p };
      // 추정값을 모두 고쳤으면 "추정했어요" 안내는 지운다.
      if (
        !next.occurred_at_estimated &&
        !next.amount_estimated &&
        next.pending_reason &&
        ESTIMATE_REASONS.has(next.pending_reason)
      ) {
        next.pending_reason = null;
      }
      return { ...e, [i]: next };
    });

  const save = () => {
    const chosen = selectedIndexes.map((i) => candidates[i]!).filter(Boolean);
    if (chosen.length === 0) {
      return;
    }
    confirm.mutate(chosen, {
      onSuccess: (res) => {
        removePendingBatch(batch.runId);
        Alert.alert(
          `${res.saved.length}건을 저장했어요`,
          res.skipped_duplicates > 0
            ? `이미 있던 ${res.skipped_duplicates}건은 건너뛰었어요.`
            : undefined,
        );
        router.back();
      },
      onError: (e) => Alert.alert('저장하지 못했어요', errorMessage(e)),
    });
  };

  const discard = () => {
    Alert.alert('이 결과를 버릴까요?', '저장하지 않은 거래는 사라져요.', [
      { text: '취소', style: 'cancel' },
      {
        text: '버리기',
        style: 'destructive',
        onPress: () => {
          removePendingBatch(batch.runId);
          router.back();
        },
      },
    ]);
  };

  const chosen = selectedIndexes.map((i) => candidates[i]!).filter(Boolean);
  const projection = projectionLine(existing.data ?? [], chosen);

  return (
    <View className="flex-1 bg-grouped">
      <SheetHeader
        title={batch.sourceText ? '결제 문자' : '찾은 지출'}
        onCancel={discard}
        onConfirm={save}
        confirmLabel={`${selectedIndexes.length}건 넣기`}
        confirmDisabled={selectedIndexes.length === 0 || confirm.isPending}
        confirmTestID="pending-save"
      />
      <GroupedScroll>
        {batch.sourceText ? (
          <View style={styles.source}>
            <Text testID="pending-source" className="text-sub text-label" selectable>
              {batch.sourceText}
            </Text>
          </View>
        ) : null}

        {reviewed.length > 0 ? (
          <Section
            testID="pending-found"
            header={`찾은 지출 ${reviewed.length}`}
            footer={
              [
                projection,
                batch.savedCount > 0 ? `${batch.savedCount}건은 이미 자동으로 넣었어요` : null,
              ]
                .filter(Boolean)
                .join('\n') || undefined
            }
          >
            {reviewed.map((item, i) => (
              <CandidateRow
                key={item.key}
                item={item}
                selected={!isExcluded(i)}
                last={i === reviewed.length - 1}
                onToggle={() => setExcluded((x) => ({ ...x, [i]: !isExcluded(i) }))}
                onChange={(p) => patch(i, p)}
                onPickCategory={() => setPicking(i)}
              />
            ))}
          </Section>
        ) : batch.savedCount > 0 ? (
          <Section footer={`${batch.savedCount}건은 이미 자동으로 넣었어요`}>
            <ListRow title="더 확인할 지출이 없어요" tone="muted" />
          </Section>
        ) : null}

        {batch.failures.length > 0 ? (
          <Section
            testID="parse-failures"
            header={`읽지 못한 문자 ${batch.failures.length}`}
            footer="금액이나 가게를 찾지 못한 문자는 직접 넣어 주세요."
          >
            {batch.failures.map((f) => (
              <ListRow key={f.message_index} title={`${f.message_index}번째 문자: ${f.reason}`} />
            ))}
          </Section>
        ) : null}
      </GroupedScroll>

      <CategoryPicker
        visible={picking !== null}
        current={picking !== null ? candidates[picking]?.category : null}
        onSelect={(category) => {
          if (picking !== null) {
            patch(picking, { category });
          }
          setPicking(null);
        }}
        onClose={() => setPicking(null)}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  source: {
    marginHorizontal: space.groupInset,
    marginBottom: space.section,
    padding: 16,
    borderRadius: radius.box,
    backgroundColor: palette.field,
  },
  check: {
    width: space.touch + 8,
    minHeight: space.rowMin,
    alignItems: 'center',
    justifyContent: 'center',
  },
  fieldLine: { borderTopWidth: hairline, borderColor: palette.separator },
  separator: {
    position: 'absolute',
    left: space.rowInset,
    right: 0,
    bottom: 0,
    height: hairline,
    backgroundColor: palette.separator,
  },
});
