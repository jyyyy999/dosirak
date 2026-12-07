import { useState } from 'react';
import { View } from 'react-native';

import { InputRow, ListRow, Section, Toggle } from '@/components/ios';
import { ErrorView, Loading } from '@/components/ui';
import { errorMessage } from '@/features/api';

import type { TodaySettings } from '../api';
import { useSaveTodaySettings, useTodaySettings } from '../queries';
import { parseClock } from '../view';

/**
 * 설정 > 알림 안의 '오늘의 도시락' 줄: 아침·저녁 브리핑 시각(비우면 끔), 반찬별 브리핑 합치기.
 * 그룹(Section) 하나로 그린다. 저장은 맨 아래 파란 "저장" 줄.
 */
export function BriefingSettingsCard({ header = '오늘의 도시락' }: { header?: string }) {
  const settings = useTodaySettings();
  if (settings.isPending || settings.isError) {
    return (
      <Section testID="briefing-settings" header={header}>
        <View className="px-4 py-3">
          {settings.isPending ? (
            <Loading />
          ) : (
            <ErrorView error={settings.error} onRetry={() => void settings.refetch()} />
          )}
        </View>
      </Section>
    );
  }
  return <BriefingForm header={header} initial={settings.data} />;
}

function BriefingForm({ header, initial }: { header: string; initial: TodaySettings }) {
  const save = useSaveTodaySettings();
  const [morning, setMorning] = useState(initial.morning_briefing ?? '');
  const [evening, setEvening] = useState(initial.evening_briefing ?? '');
  const [merge, setMerge] = useState(initial.merge_briefings ?? true);

  const morningValue = parseClock(morning);
  const eveningValue = parseClock(evening);
  const invalid = morningValue === undefined || eveningValue === undefined;
  const saved = save.isSuccess && !save.isPending;

  return (
    <Section
      testID="briefing-settings"
      header={header}
      footer={
        save.isError
          ? errorMessage(save.error)
          : '정한 시각에 하루 한 번, 오늘 할 일을 모아 알려드려요. 비우면 보내지 않아요.'
      }
    >
      <InputRow
        label="아침 브리핑"
        accessibilityLabel="아침 알림"
        value={morning}
        onChangeText={setMorning}
        placeholder="끔"
        keyboardType="numbers-and-punctuation"
        error={morningValue === undefined ? '시각은 08:00처럼 적어 주세요' : null}
      />
      <InputRow
        label="저녁 브리핑"
        accessibilityLabel="저녁 알림"
        value={evening}
        onChangeText={setEvening}
        placeholder="끔"
        keyboardType="numbers-and-punctuation"
        error={eveningValue === undefined ? '시각은 21:00처럼 적어 주세요' : null}
      />
      <ListRow
        title="반찬별 브리핑 합치기"
        subtitle="끄면 반찬마다 보내던 브리핑을 따로 받아요"
        right={
          <Toggle
            accessibilityLabel="반찬별 브리핑 합치기"
            value={merge}
            onValueChange={setMerge}
          />
        }
      />
      <ListRow
        testID="briefing-save"
        title={saved ? '저장했어요' : save.isPending ? '저장 중…' : '저장'}
        tone={saved ? 'muted' : 'accent'}
        disabled={invalid || save.isPending}
        onPress={() => {
          if (invalid) return;
          save.mutate({
            morning_briefing: morningValue,
            evening_briefing: eveningValue,
            merge_briefings: merge,
          });
        }}
      />
    </Section>
  );
}
