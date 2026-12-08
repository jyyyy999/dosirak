import IconMoon from '@tabler/icons-react-native/IconMoon';
import { useState } from 'react';
import { Text } from 'react-native';

import {
  BottomSheet,
  ClockPicker,
  IconTile,
  ListRow,
  Section,
  Toggle,
  ValuePill,
} from '@/components/ios';
import { errorMessage } from '@/features/api';

import { quietLabel } from '../briefing';
import { useQuietHours, useSaveQuietHours } from '../queries';

const DEFAULT = { start: '22:00', end: '07:00' };

type Draft = { on: boolean; start: string; end: string; editing: 'start' | 'end' };

/**
 * 설정 탭 알림 그룹의 "조용한 시간 22:00–07:00 ›" 줄. 누르면 시작·끝 시각을 고르는 시트가 열린다.
 * 이 시간에 울릴 알림은 끝나는 시각으로 미뤄서 보낸다(서버·폰 알림 계획 모두).
 */
export function QuietHoursRow() {
  const quiet = useQuietHours();
  const save = useSaveQuietHours();
  const [draft, setDraft] = useState<Draft | null>(null);

  const open = () => {
    const start = quiet.data?.quiet_start ?? null;
    const end = quiet.data?.quiet_end ?? null;
    save.reset();
    setDraft({
      on: !!(start && end),
      start: start ?? DEFAULT.start,
      end: end ?? DEFAULT.end,
      editing: 'start',
    });
  };
  const sameTime = !!draft?.on && draft.start === draft.end;
  const confirm = () => {
    if (!draft) return;
    save.mutate(
      draft.on
        ? { quiet_start: draft.start, quiet_end: draft.end }
        : { quiet_start: null, quiet_end: null },
      { onSuccess: () => setDraft(null) },
    );
  };

  return (
    <>
      <ListRow
        testID="quiet-hours"
        title="조용한 시간"
        left={<IconTile Icon={IconMoon} color="indigo" />}
        right={
          <Text className="text-body text-secondary" style={{ fontVariant: ['tabular-nums'] }}>
            {quiet.data ? quietLabel(quiet.data) : ''}
          </Text>
        }
        accessibilityLabel={`조용한 시간 ${quiet.data ? quietLabel(quiet.data) : ''}`}
        onPress={quiet.data ? open : undefined}
      />
      <BottomSheet
        testID="quiet-sheet"
        visible={draft !== null}
        title="조용한 시간"
        confirmLabel="저장"
        confirmTestID="quiet-save"
        confirmDisabled={save.isPending || sameTime}
        onCancel={() => setDraft(null)}
        onConfirm={confirm}
      >
        {draft ? (
          <>
            <Section
              footer={
                save.isError
                  ? errorMessage(save.error)
                  : sameTime
                    ? '시작과 끝을 다르게 골라 주세요.'
                    : '이 시간에 울릴 알림은 끝나는 시각에 모아서 보내요.'
              }
            >
              <ListRow
                title="조용한 시간 켜기"
                right={
                  <Toggle
                    accessibilityLabel="조용한 시간 켜기"
                    value={draft.on}
                    onValueChange={(on) => setDraft({ ...draft, on })}
                  />
                }
              />
              {draft.on ? (
                <>
                  <ListRow
                    title="시작"
                    right={
                      <ValuePill
                        text={draft.start}
                        accessibilityLabel={`시작 ${draft.start}`}
                        onPress={() => setDraft({ ...draft, editing: 'start' })}
                      />
                    }
                  />
                  <ListRow
                    title="끝"
                    right={
                      <ValuePill
                        text={draft.end}
                        accessibilityLabel={`끝 ${draft.end}`}
                        onPress={() => setDraft({ ...draft, editing: 'end' })}
                      />
                    }
                  />
                </>
              ) : null}
            </Section>
            {draft.on ? (
              <Section header={draft.editing === 'start' ? '시작 시각' : '끝 시각'}>
                <ClockPicker
                  key={draft.editing}
                  value={draft[draft.editing]}
                  onChange={(value) => setDraft({ ...draft, [draft.editing]: value })}
                />
              </Section>
            ) : null}
          </>
        ) : null}
      </BottomSheet>
    </>
  );
}
