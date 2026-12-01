import { useLocalSearchParams, useRouter } from 'expo-router';
import { useMemo, useState } from 'react';
import { Alert, Pressable, Text, View } from 'react-native';

import { CategoryPicker } from '@/components/CategoryPicker';
import {
  Badge,
  Banner,
  BottomBar,
  Button,
  Card,
  Empty,
  Field,
  IconCircle,
  Screen,
} from '@/components/ui';
import { errorMessage } from '@/features/api';
import { removePendingBatch, usePendingBatch, usePendingBatches } from '@/features/pendingStore';
import { currentMonth, useConfirmTransactions, useTransactions } from '@/features/queries';
import type { TransactionCandidate } from '@/features/types';
import { formatDateTime, formatWon, parseWonInput, seoulParts } from '@/lib/format';
import { categoryEmoji, reviewCandidates, type ReviewedCandidate } from '@/lib/ledger';

const STATUS_BADGE = {
  ok: { label: '정상', tone: 'green' },
  duplicate: { label: '중복 의심', tone: 'orange' },
  needs_review: { label: '확인 필요', tone: 'red' },
} as const;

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

function CandidateRow({
  item,
  selected,
  onToggle,
  onChange,
  onPickCategory,
}: {
  item: ReviewedCandidate;
  selected: boolean;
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
  const badge = STATUS_BADGE[item.status];
  return (
    <View testID={`candidate-${item.key}`} className="border-b border-gray-100 py-3">
      <View className="flex-row items-center">
        <Pressable
          accessibilityRole="checkbox"
          accessibilityState={{ checked: selected }}
          accessibilityLabel={`${c.merchant} 저장`}
          onPress={onToggle}
          hitSlop={8}
          className={`mr-3 h-6 w-6 items-center justify-center rounded-full ${selected ? 'bg-blue-500' : 'border-2 border-gray-300'}`}
        >
          {selected ? <Text className="text-xs font-bold text-white">✓</Text> : null}
        </Pressable>
        <Pressable onPress={onPickCategory} accessibilityLabel="카테고리 바꾸기" className="mr-3">
          <IconCircle emoji={categoryEmoji(c.category)} />
        </Pressable>
        <Pressable className="flex-1" onPress={() => setOpen((v) => !v)}>
          <Text className="text-base font-medium text-gray-900" numberOfLines={1}>
            {c.merchant || '(가맹점 없음)'}
          </Text>
          <Text className="mt-0.5 text-sm text-gray-500">
            {formatDateTime(c.occurred_at)} · {c.category ?? '미분류'}
          </Text>
        </Pressable>
        <View className="items-end gap-1">
          <Text className="text-base font-semibold text-gray-900">{formatWon(c.amount)}</Text>
          <Badge label={badge.label} tone={badge.tone} />
        </View>
      </View>
      {c.occurred_at_estimated || c.amount_estimated ? (
        <View className="ml-9 mt-1 flex-row gap-1.5">
          {c.occurred_at_estimated ? <Badge label="시각 추정" tone="orange" /> : null}
          {c.amount_estimated ? <Badge label="금액 추정" tone="orange" /> : null}
        </View>
      ) : null}
      {item.reason ? <Text className="ml-9 mt-1 text-xs text-gray-500">{item.reason}</Text> : null}
      {open ? (
        <View className="ml-9 mt-3 gap-3">
          <Field
            label="가맹점"
            value={c.merchant}
            onChangeText={(merchant) => onChange({ merchant })}
          />
          <Field
            label="일시(한국 시간, 예: 2026-11-15 18:50)"
            testID={`${item.key}-date`}
            keyboardType="numbers-and-punctuation"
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
          <Field
            label="금액(취소는 -)"
            testID={`${item.key}-amount`}
            keyboardType="numbers-and-punctuation"
            value={String(c.amount)}
            onChangeText={(v) =>
              onChange({ amount: parseWonInput(v) ?? 0, amount_estimated: false })
            }
          />
        </View>
      ) : null}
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
      <Screen edges={['bottom']}>
        <Card>
          <Empty title="확인할 거래가 없어요" />
        </Card>
      </Screen>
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

  const dupCount = reviewed.filter((r) => r.status === 'duplicate').length;
  const reviewCount = reviewed.filter((r) => r.status === 'needs_review').length;

  return (
    <Screen
      edges={['bottom']}
      footer={
        <BottomBar>
          <Button label="버리기" variant="secondary" className="flex-1" onPress={discard} />
          <Button
            testID="pending-save"
            label={`${selectedIndexes.length}건 저장`}
            className="flex-[2]"
            disabled={selectedIndexes.length === 0}
            loading={confirm.isPending}
            onPress={save}
          />
        </BottomBar>
      }
    >
      <Text className="px-1 pt-2 text-lg font-bold text-gray-900">
        {reviewed.length}건을 읽었어요
      </Text>
      {batch.savedCount > 0 ? (
        <Banner tone="blue" title={`${batch.savedCount}건은 이미 자동으로 저장했어요`} />
      ) : null}
      {dupCount > 0 || reviewCount > 0 ? (
        <Text className="px-1 text-sm text-gray-500">
          {[
            dupCount ? `중복 의심 ${dupCount}건` : '',
            reviewCount ? `확인 필요 ${reviewCount}건` : '',
          ]
            .filter(Boolean)
            .join(' · ')}{' '}
          — 눌러서 고칠 수 있어요
        </Text>
      ) : null}

      {reviewed.length > 0 ? (
        <Card>
          {reviewed.map((item, i) => (
            <CandidateRow
              key={item.key}
              item={item}
              selected={!isExcluded(i)}
              onToggle={() => setExcluded((x) => ({ ...x, [i]: !isExcluded(i) }))}
              onChange={(p) => patch(i, p)}
              onPickCategory={() => setPicking(i)}
            />
          ))}
        </Card>
      ) : null}

      {batch.failures.length > 0 ? (
        <Card testID="parse-failures">
          <Text className="mb-2 text-base font-bold text-gray-900">
            읽지 못한 문자 {batch.failures.length}건
          </Text>
          {batch.failures.map((f) => (
            <Text key={f.message_index} className="py-1 text-sm text-gray-500">
              {f.message_index}번째 문자: {f.reason}
            </Text>
          ))}
        </Card>
      ) : null}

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
    </Screen>
  );
}
