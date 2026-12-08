import { useQuery, useQueryClient } from '@tanstack/react-query';
import IconCheck from '@tabler/icons-react-native/IconCheck';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert, Text, View } from 'react-native';

import { ApiError, apiFetch, type Schemas } from '@/api/client';
import {
  BottomSheet,
  ClockPicker,
  GroupedScroll,
  ListRow,
  Section,
  Toggle,
  ValuePill,
} from '@/components/ios';
import { ErrorView, Loading } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { listRecords } from '@/features/collections/api';
import { useCollections, useCreateRecord } from '@/features/collections/queries';
import { friendly } from '@/features/lunchbox/slots';
import { useAgent, useUpdateAgent } from '@/features/queries';
import type { AgentConfig, AgentDetail } from '@/features/types';
import { addDays, seoulDateKey, seoulToIso, WEEKDAY_KO } from '@/lib/format';
import {
  WEEKDAYS,
  changeLine,
  doneLabel,
  findRoutine,
  recordDays,
  reminderPreview,
  repeatLabel,
  routineSubtitle,
  streakDays,
  toggleWeekday,
  weekCells,
  withRoutineChange,
  type Routine,
  type WeekCell,
  type Weekday,
} from '@/lib/routine';
import { syncNotifications } from '@/notifications';
import { palette } from '@/theme';

/** 연속 일수를 셀 때 거꾸로 볼 날 수. */
const LOOKBACK_DAYS = 120;
const DOT = 24;

const STATE_LABEL: Record<WeekCell['state'], string> = {
  done: '했어요',
  missed: '안 했어요',
  today: '오늘, 아직 안 했어요',
  future: '아직',
  off: '쉬는 날',
};

/** 이번 주 한 칸: 했으면 파랑 체크 원, 앞으로 올 날은 점선 원, 쉬는 날은 옅은 원. */
function WeekDot({ cell }: { cell: WeekCell }) {
  const done = cell.state === 'done';
  return (
    <View
      testID={`week-${cell.key}`}
      accessible
      accessibilityLabel={`${cell.label} ${STATE_LABEL[cell.state]}`}
      className="items-center gap-1.5"
    >
      <Text
        className={`text-footnote ${cell.state === 'today' ? 'font-semibold text-accent' : 'text-secondary'}`}
      >
        {cell.label}
      </Text>
      <View
        style={{
          width: DOT,
          height: DOT,
          borderRadius: DOT / 2,
          alignItems: 'center',
          justifyContent: 'center',
          backgroundColor: done ? palette.accentFill : 'transparent',
          borderWidth: done ? 0 : 1.5,
          borderStyle: cell.state === 'future' ? 'dashed' : 'solid',
          borderColor: cell.state === 'today' ? palette.accent : palette.tertiary,
          opacity: cell.state === 'off' ? 0.4 : 1,
        }}
      >
        {done ? <IconCheck size={15} color={palette.surface} strokeWidth={3} /> : null}
      </View>
    </View>
  );
}

type Change = { time?: string; weekdays?: Weekday[] | null };
type Picker = { kind: 'time'; time: string } | { kind: 'repeat'; weekdays: Weekday[] };
type Review = { title: string; line: string; config: AgentConfig };

/**
 * 매일 챙길 것(루틴) 상세: 큰 제목(이름) + "매일 아침 · N일째" → 이번 주 7칸 → 오늘 했어요 → 알림.
 * 알림 시간·반복 변경은 수정안(config/validate) → 바뀌는 값 확인 시트 → 새 버전 저장(PUT config).
 * 설정을 바로 덮어쓰지 않는다. 루틴 규칙이 없으면 고급 화면으로 안내한다.
 */
export default function RoutineScreen() {
  const router = useRouter();
  const { id: rawId } = useLocalSearchParams<{ id: string }>();
  const id = Number(rawId);
  const agent = useAgent(id);
  const routine = findRoutine(agent.data?.config);

  if (agent.isPending || agent.isError) {
    return (
      <GroupedScroll>
        <View className="px-5 py-3">
          {agent.isPending ? (
            <Loading />
          ) : (
            <ErrorView error={agent.error} onRetry={() => void agent.refetch()} />
          )}
        </View>
      </GroupedScroll>
    );
  }
  if (!routine || !agent.data.config) {
    return (
      <GroupedScroll>
        <Title title={agent.data.name} subtitle={null} />
        <Section footer="시각과 기록 버튼이 있는 반복 알림이 없어서 고급 화면에서 볼 수 있어요.">
          <ListRow
            title="고급에서 보기"
            tone="accent"
            onPress={() => router.replace(`/agents/${id}`)}
          />
        </Section>
      </GroupedScroll>
    );
  }
  return (
    <RoutineDetail
      agent={agent.data}
      config={agent.data.config}
      routine={routine}
      reload={agent.refetch}
    />
  );
}

function Title({ title, subtitle }: { title: string; subtitle: string | null }) {
  return (
    <View className="px-5 pb-4 pt-1">
      <Text accessibilityRole="header" className="text-large-title font-bold text-label">
        {title}
      </Text>
      {subtitle ? <Text className="mt-0.5 text-sub text-secondary">{subtitle}</Text> : null}
    </View>
  );
}

function RoutineDetail({
  agent,
  config,
  routine,
  reload,
}: {
  agent: AgentDetail;
  config: AgentConfig;
  routine: Routine;
  reload: () => Promise<unknown>;
}) {
  const router = useRouter();
  const qc = useQueryClient();
  const id = agent.id;
  const today = seoulDateKey(new Date());
  const collections = useCollections(id);
  const collection = (collections.data ?? []).find(
    (c) => c.spec.key === routine.action.collection && !c.archived,
  );
  const collectionId = collection?.id ?? 0;
  const records = useQuery({
    queryKey: ['collections', collectionId, 'records', 'days', today],
    enabled: collectionId > 0,
    queryFn: async () => {
      const page = await listRecords(collectionId, {
        from: seoulToIso(addDays(today, -LOOKBACK_DAYS), '00:00'),
        limit: 500,
      });
      return recordDays(page.items);
    },
  });
  const create = useCreateRecord(collectionId);
  const update = useUpdateAgent();

  const [picker, setPicker] = useState<Picker | null>(null);
  const [review, setReview] = useState<Review | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState('');

  const days = records.data ?? [];
  const doneToday = days.includes(today);
  const streak = streakDays(days, today, routine.weekdays);
  const cells = weekCells(days, today, routine.weekdays);

  const recordToday = () =>
    create.mutate(
      { data: routine.action.data },
      { onError: (e) => Alert.alert('기록하지 못했어요', errorMessage(e)) },
    );

  /** 수정안: 바뀐 설정을 서버에서 검사하고, 통과하면 확인 시트를 연다. */
  async function propose(change: Change, title: string, line: string) {
    setBusy(true);
    setFailure('');
    const next = withRoutineChange(config, routine, change);
    try {
      const preview = await apiFetch<Schemas['Preview']>(`/agents/${id}/config/validate`, {
        method: 'POST',
        json: { config: next },
      });
      setPicker(null);
      if (!preview.ok) {
        setFailure(friendly(preview.errors[0]?.message) ?? '설정에 맞지 않는 값이 있어요.');
        return;
      }
      setReview({ title, line, config: next });
    } catch {
      setFailure('변경 내용을 확인하지 못했어요. 다시 해 주세요.');
    } finally {
      setBusy(false);
    }
  }

  /** 확인: 새 버전으로 저장(기준 버전이 다르면 409). 이전 버전은 남아 되돌릴 수 있다. */
  async function save() {
    if (!review) return;
    setBusy(true);
    try {
      await apiFetch(`/agents/${id}/config`, {
        method: 'PUT',
        json: { config: review.config, base_version: agent.current_version ?? 0 },
      });
      setReview(null);
      await qc.invalidateQueries();
      await reload();
      void syncNotifications().catch(() => undefined);
    } catch (e) {
      setReview(null);
      if (e instanceof ApiError && e.status === 409) {
        Alert.alert('다른 곳에서 설정이 바뀌었어요', '최신 설정을 불러온 뒤 다시 바꿔 주세요.', [
          { text: '최신 설정 불러오기', onPress: () => void reload() },
        ]);
      } else setFailure('알림을 저장하지 못했어요. 다시 해 주세요.');
    } finally {
      setBusy(false);
    }
  }

  const confirmPicker = () => {
    if (!picker) return;
    if (picker.kind === 'time') {
      if (picker.time === routine.time) return setPicker(null);
      void propose(
        { time: picker.time },
        '알림 시간 바꾸기',
        changeLine(routine.time, picker.time),
      );
    } else {
      const before = repeatLabel(routine.weekdays);
      const after = repeatLabel(picker.weekdays);
      if (before === after) return setPicker(null);
      void propose({ weekdays: picker.weekdays }, '반복 바꾸기', changeLine(before, after));
    }
  };

  const toggle = (enabled: boolean) =>
    update.mutate(
      { id, body: { enabled } },
      {
        onSuccess: () => void syncNotifications().catch(() => undefined),
        onError: (e) => Alert.alert('바꾸지 못했어요', errorMessage(e)),
      },
    );

  return (
    <GroupedScroll
      refreshing={records.isRefetching}
      onRefresh={() => {
        void reload();
        void records.refetch();
      }}
    >
      <Title title={agent.name} subtitle={routineSubtitle(routine, streak)} />

      <Section testID="routine-week" header="이번 주">
        <View className="flex-row justify-between px-[18px] py-3">
          {cells.map((cell) => (
            <WeekDot key={cell.key} cell={cell} />
          ))}
        </View>
      </Section>

      <Section footer={collection ? undefined : '기록할 냉장고를 찾지 못했어요.'}>
        <ListRow
          testID="routine-done"
          title={doneToday ? '오늘 기록했어요' : doneLabel(routine.action)}
          tone={doneToday ? 'muted' : 'accent'}
          bold={!doneToday}
          disabled={!collection || doneToday || create.isPending}
          onPress={recordToday}
        />
      </Section>

      <Section testID="routine-alert" header="알림" footer={failure || reminderPreview(routine)}>
        <ListRow
          title="알림 받기"
          right={
            <Toggle accessibilityLabel="알림 받기" value={agent.enabled} onValueChange={toggle} />
          }
        />
        <ListRow
          title="시간"
          right={
            <ValuePill
              text={routine.time}
              accessibilityLabel={`알림 시간 ${routine.time}`}
              disabled={busy}
              onPress={() => setPicker({ kind: 'time', time: routine.time })}
            />
          }
        />
        <ListRow
          testID="routine-again"
          title="다시 알림"
          right={
            <Text className="text-body text-secondary">
              {routine.otherSchedules ? `${routine.otherSchedules}개` : '없음'}
            </Text>
          }
          onPress={() => router.push(`/agents/${id}`)}
        />
        <ListRow
          testID="routine-repeat"
          title="반복"
          right={<Text className="text-body text-secondary">{repeatLabel(routine.weekdays)}</Text>}
          disabled={busy}
          onPress={() =>
            setPicker({
              kind: 'repeat',
              weekdays: routine.weekdays?.length ? [...routine.weekdays] : [...WEEKDAYS],
            })
          }
        />
      </Section>

      <Section>
        <ListRow
          testID="routine-advanced"
          title="고급에서 조건 더하기"
          onPress={() => router.push(`/agents/${id}`)}
        />
      </Section>

      <BottomSheet
        testID="routine-picker"
        visible={picker !== null}
        title={picker?.kind === 'repeat' ? '반복' : '알림 시간'}
        confirmLabel="다음"
        confirmTestID="routine-picker-next"
        confirmDisabled={busy || (picker?.kind === 'repeat' && picker.weekdays.length === 0)}
        onCancel={() => setPicker(null)}
        onConfirm={confirmPicker}
      >
        {picker?.kind === 'time' ? (
          <Section>
            <ClockPicker
              value={picker.time}
              onChange={(time) => setPicker({ kind: 'time', time })}
            />
          </Section>
        ) : picker?.kind === 'repeat' ? (
          <Section footer="하나 이상 골라 주세요.">
            {WEEKDAYS.map((day, i) => {
              const on = picker.weekdays.includes(day);
              return (
                <ListRow
                  key={day}
                  title={`${WEEKDAY_KO[i]}요일마다`}
                  accessibilityLabel={`${WEEKDAY_KO[i]}요일 ${on ? '끄기' : '켜기'}`}
                  chevron={false}
                  right={
                    on ? <IconCheck size={20} color={palette.accent} strokeWidth={2.4} /> : null
                  }
                  onPress={() =>
                    setPicker({ kind: 'repeat', weekdays: toggleWeekday(picker.weekdays, day) })
                  }
                />
              );
            })}
          </Section>
        ) : null}
      </BottomSheet>

      <BottomSheet
        testID="routine-review"
        visible={review !== null}
        title={review?.title ?? ''}
        confirmLabel="저장"
        confirmTestID="routine-review-save"
        confirmDisabled={busy}
        onCancel={() => setReview(null)}
        onConfirm={() => void save()}
      >
        <Section footer="새 버전으로 저장해요. 버전 기록에서 되돌릴 수 있어요.">
          <ListRow testID="routine-review-line" title={review?.line ?? ''} />
        </Section>
      </BottomSheet>
    </GroupedScroll>
  );
}
